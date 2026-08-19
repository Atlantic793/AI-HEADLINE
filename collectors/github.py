"""GitHub Trending（每日）采集器，附带 Search API 兜底。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import List
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from .base import Item, get_session, is_ai_related, normalize_space, parse_num
from .focus import focus_score

TRENDING_URL = "https://github.com/trending?since=daily"
SEARCH_URL = "https://api.github.com/search/repositories"
MIN_STARS_TODAY = 400


def collect(limit: int, tz: str = "Asia/Shanghai") -> List[Item]:
    items = _collect_trending()
    if not items:
        items = _collect_search_fallback(limit, tz)
    # AI 相关优先，其次按「今日新增 star」排序
    items.sort(
        key=lambda x: (focus_score(x), is_ai_related(x), int(x.meta.get("stars_today_n") or 0)),
        reverse=True,
    )
    picked: List[Item] = []
    for x in items:
        event = str(x.meta.get("event") or "")
        if event == "new_repo":
            picked.append(x)
        elif (focus_score(x) > 0 or is_ai_related(x)) and int(x.meta.get("stars_today_n") or 0) >= MIN_STARS_TODAY:
            picked.append(x)
        if len(picked) >= limit:
            break
    return picked


def _collect_trending() -> List[Item]:
    sess = get_session()
    resp = sess.get(TRENDING_URL, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    items: List[Item] = []
    for article in soup.select("article.Box-row"):
        h2 = article.select_one("h2 a")
        if not h2:
            continue
        href = h2.get("href", "").strip()
        name = normalize_space(h2.get_text())
        if not href or not name:
            continue
        url = "https://github.com" + href.split("?")[0]

        desc_el = article.select_one("p")
        description = normalize_space(desc_el.get_text()) if desc_el else ""

        lang_el = article.select_one("[itemprop='programmingLanguage']")
        language = normalize_space(lang_el.get_text()) if lang_el else ""

        stars_today_raw = ""
        star_el = article.select_one("span.d-inline-block.float-sm-right")
        if star_el:
            stars_today_raw = normalize_space(star_el.get_text())
        stars_today_n = parse_num(stars_today_raw)

        stars_total = ""
        muted_links = article.select("a.Link--muted")
        for link in muted_links:
            txt = normalize_space(link.get_text())
            if txt and any(ch.isdigit() for ch in txt):
                stars_total = txt
                break

        items.append(
            Item(
                title=name,
                url=url,
                source="github",
                category="开源仓库",
                summary=description,
                meta={
                    "repo": name,
                    "language": language,
                    "stars_today": stars_today_n,
                    "stars_today_n": stars_today_n,
                    "stars_total": parse_num(stars_total) or stars_total,
                    "published_kind": "trending",
                    "event": "trending",
                },
            )
        )
    return items


def _collect_search_fallback(limit: int, tz: str) -> List[Item]:
    """Trending 抓取失败时，用 GitHub Search API 按最近创建时间兜底。"""
    sess = get_session()
    since = (datetime.now(ZoneInfo(tz)) - timedelta(days=2)).strftime("%Y-%m-%d")
    query = f"(mcp OR cursor OR claude OR llm OR vllm OR dsh-plugin OR trae OR workbuddy OR grok OR harness) created:>{since}"
    params = {"q": query, "sort": "stars", "order": "desc", "per_page": limit}
    resp = sess.get(SEARCH_URL, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    items: List[Item] = []
    for repo in data.get("items", []):
        items.append(
            Item(
                title=repo.get("full_name", ""),
                url=repo.get("html_url", ""),
                source="github",
                category="开源仓库",
                summary=(repo.get("description") or ""),
                meta={
                    "repo": repo.get("full_name", ""),
                    "language": repo.get("language") or "",
                    "stars_today": 0,
                    "stars_today_n": 0,
                    "stars_total": repo.get("stargazers_count", 0) or 0,
                    "published": repo.get("created_at") or "",
                    "event": "new_repo",
                },
                date=(repo.get("created_at") or "")[:10],
            )
        )
    return items
