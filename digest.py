"""早报文案：一条微信消息 + 雷达笔记。"""
from __future__ import annotations

from typing import List

from collectors.base import Item, strip_html, format_published


def display_title(item: Item) -> str:
    return (item.title_zh or "").strip() or item.title


def render_wechat(items: List[Item], date: str) -> str:
    lines = [f"AI 早报 {date}", ""]
    for it in items:
        n = int(it.meta.get("number") or 0)
        prefix = "【头条】" if it.meta.get("is_headline") else ""
        lines.append(f"{prefix}{n}. {display_title(it)}")
        lines.append(f"时间：{format_published(it)}")
        blurb = strip_html(it.blurb or it.summary or "")
        if blurb:
            lines.append(blurb[:240])
        if it.url:
            lines.append(it.url)
        lines.append("")
    lines.append("回：深挖 编号 / 弃 编号 / 留 编号")
    lines.append("没回的编号默认留在雷达里，不深挖。")
    return "\n".join(lines).strip() + "\n"


def render_radar(items: List[Item], date: str, empty_sources: List[str]) -> str:
    lines = [
        f"# AI 早报 · {date}",
        "",
        "微信里回 `深挖 编号` / `弃 编号` / `留 编号`。没回的编号视为留。",
        "",
    ]
    for it in items:
        n = int(it.meta.get("number") or 0)
        mark = "头条 · " if it.meta.get("is_headline") else ""
        lines.append(f"## {n}. {mark}{display_title(it)}")
        lines.append("")
        lines.append(f"发布时间：{format_published(it)}")
        lines.append("")
        if it.title_zh and it.title_zh.strip() != it.title:
            lines.append(f"原文：{it.title}")
            lines.append("")
        blurb = strip_html(it.blurb or it.summary or "")
        if blurb:
            lines.append(blurb[:400])
            lines.append("")
        if it.url:
            lines.append(it.url)
            lines.append("")
        meta = _meta_line(it)
        if meta:
            lines.append(f"*{meta}*")
            lines.append("")
    lines.append("---")
    if empty_sources:
        lines.append("今天没采到：" + "、".join(empty_sources))
    else:
        lines.append("五路都有内容。")
    lines.append("")
    return "\n".join(lines)


def _meta_line(it: Item) -> str:
    m = it.meta
    if it.source == "github":
        parts = ["GitHub"]
        today = m.get("stars_today_n") or m.get("stars_today")
        if today:
            parts.append(f"今日+{today}")
        lang = m.get("language") or ""
        if lang:
            parts.append(str(lang))
        return " · ".join(parts)
    if it.source == "hackernews":
        return f"Hacker News · {m.get('points', 0)} 分"
    if it.source == "arxiv":
        return f"arXiv · {m.get('categories', '')}"
    if it.source == "huggingface":
        return f"HuggingFace · {m.get('likes', 0)} likes"
    if it.source == "rss":
        kind = "实验室" if it.category == "实验室" else "资讯"
        return f"{kind} · {m.get('feed', '')}"
    return it.source
