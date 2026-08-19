"""GitHub 插件社区：只收时间窗里新出现、且已经有点星的仓库。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

from .base import Item, dedup_items, get_session, looks_zh

SEARCH_URL = "https://api.github.com/search/repositories"


def collect(
    topics: List[Dict[str, Any]],
    tz: str = "Asia/Shanghai",
    lookback_hours: int = 48,
    limit: int = 6,
) -> List[Item]:
    sess = get_session()
    since = (datetime.now(ZoneInfo(tz)) - timedelta(hours=lookback_hours)).strftime("%Y-%m-%d")
    items: List[Item] = []
    for conf in topics or []:
        topic = str(conf.get("topic") or "").strip()
        if not topic:
            continue
        items.extend(_search_topic(sess, conf, since))
    items = dedup_items(items)
    items.sort(key=lambda x: int(x.meta.get("stars") or 0), reverse=True)
    print(f"[community] {len(items)} 条")
    return items[:limit]


def _search_topic(sess, conf: Dict[str, Any], since: str) -> List[Item]:
    topic = str(conf.get("topic") or "").strip()
    name = str(conf.get("name") or topic)
    min_stars = int(conf.get("min_stars") or 15)
    try:
        resp = sess.get(
            SEARCH_URL,
            params={
                "q": f"topic:{topic} created:>{since}",
                "sort": "stars",
                "order": "desc",
                "per_page": 8,
            },
            headers={"Accept": "application/vnd.github+json"},
            timeout=15,
        )
        resp.raise_for_status()
        rows = resp.json().get("items") or []
    except Exception as exc:
        print(f"[community] {name} 失败: {exc}")
        return []
    out: List[Item] = []
    for repo in rows:
        if not isinstance(repo, dict):
            continue
        full = str(repo.get("full_name") or "")
        repo_name = str(repo.get("name") or "")
        if not full or repo_name.lower().startswith("awesome-"):
            continue
        stars = int(repo.get("stargazers_count") or 0)
        if stars < min_stars:
            continue
        created = repo.get("created_at") or ""
        desc = (repo.get("description") or "").strip()
        out.append(
            Item(
                title=f"{name} 新插件 {full}",
                url=repo.get("html_url") or "",
                source="rss",
                category="实验室",
                summary=desc or f"{name} 社区新仓库 {full}",
                meta={
                    "feed": name,
                    "official": False,
                    "kind": "plugin_community",
                    "event": "new_repo",
                    "priority": bool(conf.get("priority")),
                    "zh": looks_zh(name),
                    "published": created,
                    "stars": stars,
                    "topic": topic,
                },
                date=str(created)[:10],
            )
        )
    print(f"[community] {name} {len(out)} 条")
    return out
