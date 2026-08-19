"""Hacker News 采集器：Algolia 近 48h，按 AI 相关性过滤。"""
from __future__ import annotations

import time
from typing import List, Optional

from .base import Item, dedup_items, get_session, is_ai_related
from .focus import focus_score

ALGOLIA_URL = "https://hn.algolia.com/api/v1/search_by_date"
QUERIES = (
    "LLM",
    "MCP",
    "Claude Code",
    "Cursor",
    "Anysphere",
    "Cursor Origin",
    "DeepSeek Harness",
    "dsh-plugin",
    "Grok",
    "Trae",
    "WorkBuddy",
)


def collect(limit: int, lookback_hours: int = 48) -> List[Item]:
    sess = get_session()
    since = int(time.time()) - lookback_hours * 3600
    items: List[Item] = []
    try:
        for query in QUERIES:
            resp = sess.get(
                ALGOLIA_URL,
                params={
                    "query": query,
                    "tags": "story",
                    "hitsPerPage": 25,
                    "numericFilters": f"created_at_i>{since}",
                },
                timeout=20,
            )
            resp.raise_for_status()
            for hit in resp.json().get("hits", []):
                item = _from_algolia(hit)
                if item is not None and (is_ai_related(item) or focus_score(item) > 0):
                    items.append(item)
    except Exception as exc:
        print(f"[hackernews] 采集失败: {exc}")
        return []

    items = dedup_items(items)
    items.sort(key=lambda x: (focus_score(x), int(x.meta.get("points", 0))), reverse=True)
    return items[:limit]


def _from_algolia(hit: dict) -> Optional[Item]:
    title = hit.get("title") or hit.get("story_title")
    url = hit.get("url") or hit.get("story_url")
    object_id = hit.get("objectID") or hit.get("story_id")
    if not title:
        return None
    if not url:
        url = f"https://news.ycombinator.com/item?id={object_id}"
    return Item(
        title=title,
        url=url,
        source="hackernews",
        category="新闻资讯",
        summary=title,
        meta={
            "points": hit.get("points", 0) or 0,
            "comments": hit.get("num_comments", 0) or 0,
            "by": hit.get("author", ""),
            "published": hit.get("created_at") or "",
        },
        date=(hit.get("created_at") or "")[:10],
    )
