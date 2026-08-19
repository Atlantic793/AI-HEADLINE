"""早报排序：先按热度配额选出，展示按发布时间从新到旧。"""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Dict, List, Set
from zoneinfo import ZoneInfo

from collectors.base import DATA_DIR, Item, looks_zh, parse_num, published_at, recency_bonus
from collectors.focus import OFFICIAL_FEEDS, focus_score, is_lab, is_media, is_noise

MEDIA_FEEDS = {"36氪", "爱范儿", "InfoQ 中文", "少数派", "IT之家", "钛媒体", "TechCrunch AI", "The Verge AI"}

STREAK_PATH = os.path.join(DATA_DIR, "github_streak.json")


def heat_of(item: Item, tz: str = "Asia/Shanghai") -> int:
    focus = focus_score(item) * 25
    if is_noise(item):
        focus -= 80
    recency = recency_bonus(item, tz)
    if item.meta.get("priority"):
        recency += 60
    if item.source == "github":
        return int(item.meta.get("stars_today_n") or parse_num(str(item.meta.get("stars_today", "")))) + focus + recency
    if item.source == "hackernews":
        return int(item.meta.get("points") or 0) + focus + recency
    if item.source == "huggingface":
        return min(int(item.meta.get("likes") or 0), 400) + focus + recency
    if item.source == "rss":
        heat = 95 if looks_zh(item.title) or item.meta.get("zh") else 60
        feed = str(item.meta.get("feed") or "")
        if item.meta.get("official") or feed in OFFICIAL_FEEDS:
            heat += 40
        if feed in MEDIA_FEEDS and focus_score(item) == 0:
            heat -= 40
        return heat + focus + recency
    if item.source == "arxiv":
        return 20 + focus + recency
    return max(focus, 0) + recency


def headline_score(item: Item, tz: str = "Asia/Shanghai") -> int:
    """头条选对开发者变化最大的：新模型、新工具、新插件。"""
    if is_noise(item):
        return 0
    score = heat_of(item, tz) + focus_score(item) * 40
    if item.source == "arxiv":
        return int(score * 0.3)
    return score


def _load_streak() -> Dict[str, List[str]]:
    if not os.path.exists(STREAK_PATH):
        return {}
    try:
        with open(STREAK_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def perennial_repos(today: str, days: int = 3) -> Set[str]:
    """最近连续 days 天都出现过的 GitHub 仓库名。"""
    streak = _load_streak()
    out: Set[str] = set()
    for repo, dates in streak.items():
        if not isinstance(dates, list):
            continue
        recent = sorted({str(d) for d in dates if str(d) < today})[-days:]
        if len(recent) >= days:
            out.add(str(repo).lower())
    return out


def record_github_seen(items: List[Item], today: str, keep_days: int = 14) -> None:
    streak = _load_streak()
    for it in items:
        if it.source != "github":
            continue
        repo = str(it.meta.get("repo") or it.title).strip()
        if not repo:
            continue
        dates = [str(d) for d in streak.get(repo, [])]
        if today not in dates:
            dates.append(today)
        streak[repo] = sorted(set(dates))[-keep_days:]
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(STREAK_PATH, "w", encoding="utf-8") as f:
        json.dump(streak, f, ensure_ascii=False, indent=2)


def select_briefing(
    items: List[Item],
    today: str,
    max_items: int = 10,
    max_github: int = 3,
    max_labs: int = 3,
    max_media: int = 2,
    tz: str = "Asia/Shanghai",
) -> List[Item]:
    if not items or max_items <= 0:
        return []
    blocked = perennial_repos(today)
    scored: List[Item] = []
    for it in items:
        if is_noise(it) and it.source != "github":
            continue
        heat = heat_of(it, tz)
        repo = str(it.meta.get("repo") or it.title).strip().lower()
        demoted = it.source == "github" and repo in blocked
        if demoted:
            heat = int(heat * 0.2)
        it.meta["heat"] = heat
        it.meta["demoted"] = demoted
        scored.append(it)
    if not scored:
        return []

    labs = [it for it in scored if is_lab(it)]
    githubs = [it for it in scored if it.source == "github"]
    media = [it for it in scored if is_media(it)]
    others = [it for it in scored if it not in labs and it not in githubs and it not in media]
    labs.sort(key=lambda x: int(x.meta.get("heat") or 0), reverse=True)
    githubs.sort(key=lambda x: int(x.meta.get("heat") or 0), reverse=True)
    media.sort(key=lambda x: int(x.meta.get("heat") or 0), reverse=True)
    others.sort(key=lambda x: int(x.meta.get("heat") or 0), reverse=True)
    labs = _round_robin(labs, lambda x: str(x.meta.get("feed") or x.source))
    media = _round_robin(media, lambda x: str(x.meta.get("feed") or x.source))

    headline = max(scored, key=lambda x: headline_score(x, tz))
    picked: List[Item] = []
    used = set()
    max_news = max(0, max_items - max_github)

    def add(it: Item) -> None:
        if it.uid in used or len(picked) >= max_items:
            return
        if it.source == "github":
            if github_count() >= max_github:
                return
        elif news_count() >= max_news:
            return
        if is_lab(it) and labs_count() >= max_labs:
            return
        if is_media(it) and media_count() >= max_media:
            return
        used.add(it.uid)
        picked.append(it)

    def github_count() -> int:
        return sum(1 for x in picked if x.source == "github")

    def news_count() -> int:
        return sum(1 for x in picked if x.source != "github")

    def labs_count() -> int:
        return sum(1 for x in picked if is_lab(x))

    def media_count() -> int:
        return sum(1 for x in picked if is_media(x))

    add(headline)
    for it in labs:
        add(it)
    for it in githubs:
        add(it)
    for it in media:
        add(it)
    for it in others + labs + githubs + media:
        add(it)

    picked.sort(key=lambda x: published_at(x, tz) or datetime.min.replace(tzinfo=ZoneInfo(tz)), reverse=True)
    for i, it in enumerate(picked, 1):
        it.meta["number"] = i
        it.meta["is_headline"] = it.uid == headline.uid
    return picked


def _round_robin(items: List[Item], key_fn) -> List[Item]:
    buckets: Dict[str, List[Item]] = {}
    order: List[str] = []
    for it in items:
        k = key_fn(it)
        if k not in buckets:
            order.append(k)
            buckets[k] = []
        buckets[k].append(it)
    out: List[Item] = []
    while any(buckets.values()):
        for k in order:
            if buckets[k]:
                out.append(buckets[k].pop(0))
    return out
