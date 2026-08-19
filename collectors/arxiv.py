"""arXiv 采集器：cs.AI / cs.CL / cs.LG / cs.CV 当日新提交论文。"""
from __future__ import annotations

from datetime import datetime
from typing import List
from zoneinfo import ZoneInfo

import feedparser

from .base import Item, get_session, hours_ago, normalize_space

ARXIV_URL = "http://export.arxiv.org/api/query"
CATEGORIES = ["cs.AI", "cs.CL", "cs.LG", "cs.CV"]


def collect(limit: int, tz: str = "Asia/Shanghai", lookback_hours: int = 48) -> List[Item]:
    sess = get_session()
    params = {
        "search_query": " OR ".join(f"cat:{c}" for c in CATEGORIES),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": "60",
    }
    resp = sess.get(ARXIV_URL, params=params, timeout=30)
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)

    cutoff = hours_ago(tz, lookback_hours)
    items: List[Item] = []
    for entry in feed.entries:
        pub = entry.get("published_parsed")
        if not pub:
            continue
        pub_dt = datetime(*pub[:6], tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(tz))
        if pub_dt < cutoff:
            continue
        title = normalize_space(entry.get("title", ""))
        link = entry.get("link", "")
        if not title or not link:
            continue
        summary = normalize_space(entry.get("summary", ""))[:400]
        authors = ", ".join(a.get("name", "") for a in entry.get("authors", [])[:3])
        cats = ", ".join(t.get("term", "") for t in entry.get("tags", []))
        items.append(
            Item(
                title=title,
                url=link,
                source="arxiv",
                category="论文",
                summary=summary,
                meta={
                    "authors": authors,
                    "categories": cats,
                    "published": entry.get("published", ""),
                },
                date=pub_dt.date().isoformat(),
            )
        )
    return items[:limit]
