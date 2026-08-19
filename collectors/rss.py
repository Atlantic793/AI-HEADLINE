"""RSS 采集器：最近 48 小时；没有日期的源按 feed 靠前条目收下。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import feedparser

from .base import Item, dedup_items, get_session, hours_ago, is_ai_text, looks_zh, strip_html

UNDATED_PER_FEED = 6


def collect(
    feeds: List[Dict[str, Any]],
    limit: int,
    tz: str = "Asia/Shanghai",
    lookback_hours: int = 48,
) -> List[Item]:
    sess = get_session()
    items: List[Item] = []

    for feed_conf in feeds:
        name = feed_conf.get("name", "资讯")
        url = feed_conf.get("url", "")
        if not url:
            continue
        filter_mode = str(feed_conf.get("filter") or "").strip().lower()
        feed_max = int(feed_conf.get("max") or 5)
        official = bool(feed_conf.get("official"))
        # 官方 changelog 常标 00:00 UTC，48h 会在第三天早报前漏掉
        feed_hours = max(lookback_hours, 72) if official else lookback_hours
        cutoff = hours_ago(tz, feed_hours)
        try:
            headers = dict(sess.headers)
            headers["Accept"] = "application/rss+xml, application/xml, text/xml, */*"
            resp = sess.get(url, timeout=25, headers=headers)
        except Exception as exc:
            print(f"[rss] {name} 采集失败: {exc}")
            continue
        ctype = (resp.headers.get("content-type") or "").lower()
        if resp.status_code == 403:
            print(f"[rss] {name} 被站点拦截（403），跳过")
            continue
        if "html" in ctype and "xml" not in ctype and b"<rss" not in resp.content[:800].lower() and b"<feed" not in resp.content[:800].lower():
            print(f"[rss] {name} 返回的是网页不是 RSS，跳过")
            continue
        parsed = feedparser.parse(resp.content)
        got = 0
        undated = 0
        for entry in parsed.entries[:40]:
            published = _entry_datetime(entry, tz)
            if published is None:
                if undated >= UNDATED_PER_FEED:
                    continue
                published = cutoff
                undated += 1
            elif published < cutoff:
                continue
            title = strip_html(entry.get("title", ""))
            link = entry.get("link", "")
            if not title or not link:
                continue
            if filter_mode in ("ai_title", "ai") and not is_ai_text(title):
                continue
            summary = _entry_summary(entry)
            items.append(
                Item(
                    title=title,
                    url=link,
                    source="rss",
                    category="新闻资讯",
                    summary=summary,
                    meta={
                        "feed": name,
                        "published": published.isoformat(),
                        "zh": looks_zh(title),
                        "official": official,
                    },
                    date=published.date().isoformat(),
                )
            )
            got += 1
            if got >= feed_max:
                break
        print(f"[rss] {name} {got} 条")

    items = dedup_items(items)
    items.sort(key=lambda x: x.meta.get("published") or "", reverse=True)
    items.sort(key=lambda x: (0 if x.meta.get("official") else 1, 0 if x.meta.get("zh") else 1))
    return items[:limit]


def _entry_summary(entry) -> str:
    chunks: List[str] = []
    content = entry.get("content")
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict):
                chunks.append(block.get("value") or "")
    for key in ("content_encoded", "summary", "description"):
        val = entry.get(key)
        if val:
            chunks.append(val)
    text = strip_html(" ".join(chunks))
    if len(text) < 20 or text.startswith("点击查看"):
        return ""
    return text[:800]


def _entry_datetime(entry, tz: str) -> Optional[datetime]:
    for key in ("published_parsed", "updated_parsed"):
        struct = entry.get(key)
        if not struct:
            continue
        try:
            return datetime(*struct[:6], tzinfo=timezone.utc).astimezone(ZoneInfo(tz))
        except Exception:
            continue
    return None
