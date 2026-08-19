"""实验室：只收新仓库 / 新模型，或比较像样的版本发布。小 push、修 bug 不进早报。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .base import Item, dedup_items, get_session, hours_ago, looks_zh, parse_datetime

GITHUB_REPOS = "https://api.github.com/orgs/{org}/repos"
GITHUB_RELEASES = "https://api.github.com/repos/{owner}/{repo}/releases"
HF_MODELS = "https://huggingface.co/api/models"
PER_ORG = 2
MIN_STARS = 100
SKIP_REPOS = {"feedback", "dotfiles"}
_TAG_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


def collect(
    github_orgs: List[Dict[str, Any]],
    hf_orgs: List[Dict[str, Any]],
    tz: str = "Asia/Shanghai",
    lookback_hours: int = 48,
    watch_repos: Optional[List[Dict[str, Any]]] = None,
) -> List[Item]:
    sess = get_session()
    cutoff = hours_ago(tz, lookback_hours)
    items: List[Item] = []
    for conf in watch_repos or []:
        item = _watch_repo(sess, conf, cutoff, tz)
        if item is not None:
            items.append(item)
    org_ok = True
    for conf in github_orgs or []:
        if not org_ok:
            break
        batch = _github_org(sess, conf, cutoff, tz)
        if batch is None:
            org_ok = False
            print("[labs] GitHub API 额度用尽，其余组织跳过")
            break
        items.extend(batch)
    hf_fails = 0
    for conf in hf_orgs or []:
        batch, ok = _hf_org(sess, conf, cutoff, tz)
        if not ok:
            hf_fails += 1
            if hf_fails >= 2:
                print("[labs] HuggingFace 连续超时，其余组织跳过")
                break
            continue
        hf_fails = 0
        items.extend(batch)
    items = dedup_items(items)
    print(f"[labs] {len(items)} 条")
    return items


def _github_org(sess, conf: Dict[str, Any], cutoff: datetime, tz: str) -> Optional[List[Item]]:
    org = str(conf.get("org") or "").strip()
    name = str(conf.get("name") or org)
    if not org:
        return []
    rows = _list_repos(sess, org, name, "created")
    if rows is None:
        return None
    out: List[Item] = []
    seen = set()
    for repo in rows:
        item = _new_repo_item(name, org, repo, cutoff, tz)
        if item is None:
            continue
        out.append(item)
        seen.add(str(repo.get("name") or ""))
        if len(out) >= PER_ORG:
            return out

    pushed_rows = _list_repos(sess, org, name, "pushed")
    if pushed_rows is None:
        return out
    release_checks = 0
    for repo in pushed_rows:
        if len(out) >= PER_ORG or release_checks >= 2:
            break
        repo_name = str(repo.get("name") or "")
        if repo_name in seen:
            continue
        if not _repo_eligible(repo):
            continue
        pushed = parse_datetime(repo.get("pushed_at"), tz)
        if pushed is None or pushed < cutoff:
            continue
        release_checks += 1
        item = _notable_release_item(sess, name, org, repo, cutoff, tz)
        if item is not None:
            out.append(item)
            seen.add(repo_name)
    return out


def _list_repos(sess, org: str, name: str, sort: str) -> List[dict]:
    try:
        resp = sess.get(
            GITHUB_REPOS.format(org=org),
            params={"sort": sort, "direction": "desc", "per_page": 8, "type": "public"},
            headers={"Accept": "application/vnd.github+json"},
            timeout=12,
        )
        if resp.status_code == 404:
            print(f"[labs] GitHub 组织 {org} 不存在，跳过")
            return []
        resp.raise_for_status()
        rows = resp.json()
    except Exception as exc:
        print(f"[labs] GitHub {name} 失败: {exc}")
        if "403" in str(exc) or "rate limit" in str(exc).lower():
            return None
        return []
    return rows if isinstance(rows, list) else []


def _repo_eligible(repo: dict) -> bool:
    if not isinstance(repo, dict):
        return False
    if repo.get("fork") or repo.get("archived"):
        return False
    repo_name = str(repo.get("name") or "")
    low = repo_name.lower()
    if not repo_name or repo_name.startswith("."):
        return False
    if low in SKIP_REPOS or low.startswith("awesome-"):
        return False
    if int(repo.get("stargazers_count") or 0) < MIN_STARS:
        return False
    return True


def _new_repo_item(name: str, org: str, repo: dict, cutoff: datetime, tz: str) -> Optional[Item]:
    if not _repo_eligible(repo):
        return None
    created = parse_datetime(repo.get("created_at"), tz)
    if created is None or created < cutoff:
        return None
    repo_name = str(repo.get("name") or "")
    desc = (repo.get("description") or "").strip()
    return Item(
        title=f"{name} 新开源了 {repo_name}",
        url=repo.get("html_url") or "",
        source="rss",
        category="实验室",
        summary=desc or f"{name} 新开源了仓库 {org}/{repo_name}",
        meta={
            "feed": name,
            "official": True,
            "kind": "github_org",
            "event": "new_repo",
            "zh": looks_zh(name),
            "published": created.isoformat(),
            "stars": repo.get("stargazers_count") or 0,
        },
        date=created.date().isoformat(),
    )


def _notable_release_item(sess, name: str, org: str, repo: dict, cutoff: datetime, tz: str) -> Optional[Item]:
    repo_name = str(repo.get("name") or "")
    try:
        resp = sess.get(
            GITHUB_RELEASES.format(owner=org, repo=repo_name),
            params={"per_page": 1},
            headers={"Accept": "application/vnd.github+json"},
            timeout=12,
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        rows = resp.json()
    except Exception:
        return None
    if not isinstance(rows, list) or not rows:
        return None
    rel = rows[0] if isinstance(rows[0], dict) else None
    if not rel:
        return None
    published = parse_datetime(rel.get("published_at") or rel.get("created_at"), tz)
    if published is None or published < cutoff:
        return None
    tag = str(rel.get("tag_name") or rel.get("name") or "").strip()
    if rel.get("prerelease") or not _is_notable_tag(tag):
        return None
    body = (rel.get("body") or "")[:400].strip()
    desc = (repo.get("description") or "").strip()
    summary = f"{name} 发布了 {repo_name} {tag}"
    if desc:
        summary += f"。{desc}"
    if body:
        summary += f" {body}"
    url = rel.get("html_url") or repo.get("html_url") or ""
    return Item(
        title=f"{name} 发布了 {repo_name} {tag}",
        url=url,
        source="rss",
        category="实验室",
        summary=summary,
        meta={
            "feed": name,
            "official": True,
            "kind": "github_org",
            "event": "new_release",
            "zh": looks_zh(name),
            "published": published.isoformat(),
            "stars": repo.get("stargazers_count") or 0,
            "tag": tag,
        },
        date=published.date().isoformat(),
    )


def _is_notable_tag(tag: str) -> bool:
    """补丁号非 0 视为修 bug / 小版本，不进早报。1.4.0、2.0.0、0.38.0 才收。"""
    m = _TAG_RE.search(tag or "")
    if not m:
        return True
    patch = int(m.group(3) or 0)
    return patch == 0


def _hf_org(sess, conf: Dict[str, Any], cutoff: datetime, tz: str) -> Tuple[List[Item], bool]:
    org = str(conf.get("org") or "").strip()
    name = str(conf.get("name") or org)
    if not org:
        return [], True
    try:
        resp = sess.get(
            HF_MODELS,
            params={"author": org, "sort": "createdAt", "direction": "-1", "limit": 8},
            timeout=12,
        )
        resp.raise_for_status()
        rows = resp.json()
    except Exception as exc:
        print(f"[labs] HuggingFace {name} 失败: {exc}")
        return [], False
    if not isinstance(rows, list):
        return [], True
    out: List[Item] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        rid = str(row.get("id") or "")
        if not rid:
            continue
        created = parse_datetime(row.get("createdAt") or row.get("created_at"), tz)
        if created is None or created < cutoff:
            continue
        task = row.get("pipeline_tag") or ""
        summary = f"{name} 在 HuggingFace 新发布了模型 {rid}"
        if task:
            summary += f"，任务 {task}"
        out.append(
            Item(
                title=f"{name} 新模型 {rid.split('/')[-1]}",
                url=f"https://huggingface.co/{rid}",
                source="rss",
                category="实验室",
                summary=summary,
                meta={
                    "feed": name,
                    "official": True,
                    "kind": "hf_org",
                    "event": "new_model",
                    "zh": looks_zh(name),
                    "published": created.isoformat(),
                    "likes": row.get("likes") or 0,
                    "pipeline_tag": task,
                },
                date=created.date().isoformat(),
            )
        )
        if len(out) >= PER_ORG:
            break
    return out, True


def _watch_repo(sess, conf: Dict[str, Any], cutoff: datetime, tz: str) -> Optional[Item]:
    """重点工具：7 天内新建仓，或窗口内像样的版本发布。"""
    repo = str(conf.get("repo") or "").strip().strip("/")
    name = str(conf.get("name") or repo)
    if not repo or "/" not in repo:
        return None
    try:
        resp = sess.get(
            f"https://api.github.com/repos/{repo}",
            headers={"Accept": "application/vnd.github+json"},
            timeout=12,
        )
        if resp.status_code == 404:
            print(f"[labs] 关注仓库 {repo} 不存在，跳过")
            return None
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"[labs] 关注仓库 {repo} 失败: {exc}")
        return None
    if not isinstance(data, dict):
        return None
    created = parse_datetime(data.get("created_at"), tz)
    week_ago = datetime.now(ZoneInfo(tz)) - timedelta(days=7)
    repo_name = str(data.get("name") or repo.split("/")[-1])
    desc = (data.get("description") or "").strip()
    url = data.get("html_url") or f"https://github.com/{repo}"
    if created is not None and created >= week_ago:
        return Item(
            title=f"{name} 新开源了 {repo_name}",
            url=url,
            source="rss",
            category="实验室",
            summary=desc or f"{name} 新开源了 {repo}",
            meta={
                "feed": name,
                "official": True,
                "kind": "github_org",
                "event": "new_repo",
                "priority": True,
                "zh": looks_zh(name),
                "published": created.isoformat(),
                "stars": data.get("stargazers_count") or 0,
            },
            date=created.date().isoformat(),
        )
    owner = repo.split("/", 1)[0]
    fake = {
        "name": repo_name,
        "html_url": url,
        "description": desc,
        "stargazers_count": data.get("stargazers_count") or 0,
        "fork": False,
        "archived": False,
    }
    item = _notable_release_item(sess, name, owner, fake, cutoff, tz)
    if item is not None:
        item.meta["priority"] = True
        item.meta["official"] = True
    return item
