"""给资讯条目补正文摘录。RSS 往往只有标题或「点击查看原文」。"""
from __future__ import annotations

from typing import List
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .base import Item, get_session, looks_zh, normalize_space, strip_html

_SKIP_HOSTS = {
    "github.com",
    "arxiv.org",
    "export.arxiv.org",
    "huggingface.co",
    "news.ycombinator.com",
}

_SKIP_PREFIXES = (
    "cookie",
    "subscribe",
    "sign up",
    "log in",
    "advertisement",
    "相关阅读",
    "点击查看",
    "点击下载",
    "版权所有",
    "关注我们",
    "扫码",
)


def enrich_items(items: List[Item]) -> List[Item]:
    sess = get_session()
    for it in items:
        if it.source not in ("rss", "hackernews"):
            continue
        host = (urlparse(it.url).hostname or "").lower()
        if host in _SKIP_HOSTS or any(host.endswith("." + h) for h in _SKIP_HOSTS):
            continue
        existing = strip_html(it.summary or "")
        has_body = looks_zh(existing) and len(existing) >= 100
        has_en_body = (not looks_zh(existing)) and len(existing) >= 240
        if has_body or has_en_body:
            it.summary = _drop_promo(existing) or existing
            continue
        excerpt = fetch_excerpt(it.url, sess)
        chosen = excerpt if excerpt and len(excerpt) > len(existing) else existing
        it.summary = _drop_promo(chosen) or chosen
        if excerpt and excerpt == chosen:
            it.meta["excerpted"] = True
    return items


def fetch_excerpt(url: str, sess=None) -> str:
    if not url:
        return ""
    sess = sess or get_session()
    try:
        resp = sess.get(url, timeout=12)
        if resp.status_code >= 400 or not resp.content:
            return ""
        html = resp.content[:400_000].decode(resp.encoding or "utf-8", errors="ignore")
    except Exception:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "form"]):
        tag.decompose()

    og = soup.find("meta", attrs={"property": "og:description"})
    og_text = strip_html((og or {}).get("content") if og else "")
    parts: List[str] = []
    if og_text and len(og_text) >= 40 and not _is_boilerplate(og_text):
        _add_unique(parts, og_text)

    root = soup.select_one("article") or soup.select_one("[itemprop='articleBody']") or soup
    for p in root.select("p"):
        text = strip_html(p.get_text(" ", strip=True))
        if len(text) < 40 or _is_boilerplate(text):
            continue
        _add_unique(parts, text)
        if sum(len(x) for x in parts) >= 700:
            break
    return normalize_space(" ".join(parts))[:700]


def _add_unique(parts: List[str], text: str) -> None:
    for i, old in enumerate(parts):
        if text in old:
            return
        if old in text:
            parts[i] = text
            return
    parts.append(text)


def _is_boilerplate(text: str) -> bool:
    low = text.strip().lower()
    return any(low.startswith(p) or p in low[:24] for p in _SKIP_PREFIXES)


_PROMO_MARKERS = ("点击下载", "白皮书", "扫码关注", "点击查看原文", "订阅我们")


def _drop_promo(text: str) -> str:
    if not text:
        return ""
    parts = re.split(r"(?<=[。！？!?.])", text)
    keep = [p for p in parts if p.strip() and not any(m in p for m in _PROMO_MARKERS)]
    return normalize_space("".join(keep))
