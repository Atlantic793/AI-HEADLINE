"""Obsidian 库路径：雷达、深挖、Wechatian 发件箱。"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List

from collectors.base import DATA_DIR, Item


def vault_root(cfg: Dict[str, Any]) -> str:
    return str((cfg.get("obsidian") or {}).get("vault_path") or "").strip()


def radar_dir(cfg: Dict[str, Any]) -> str:
    rel = (cfg.get("obsidian") or {}).get("radar_dir") or "AI-HEADLINE/雷达"
    return os.path.join(vault_root(cfg), rel.replace("/", os.sep))


def deepen_dir(cfg: Dict[str, Any]) -> str:
    rel = (cfg.get("obsidian") or {}).get("deepen_dir") or "AI-HEADLINE/深挖"
    return os.path.join(vault_root(cfg), rel.replace("/", os.sep))


def wechatian_inbox(cfg: Dict[str, Any]) -> str:
    rel = (cfg.get("wechatian") or {}).get("inbox_dir") or "Wechatian"
    return os.path.join(vault_root(cfg), rel.replace("/", os.sep))


def wechatian_outbox(cfg: Dict[str, Any]) -> str:
    rel = (cfg.get("wechatian") or {}).get("outbox_dir") or "Wechatian/outbox"
    return os.path.join(vault_root(cfg), rel.replace("/", os.sep))


def ensure_vault_dirs(cfg: Dict[str, Any]) -> None:
    root = vault_root(cfg)
    if not root:
        raise RuntimeError("config.yaml 里 obsidian.vault_path 为空")
    os.makedirs(radar_dir(cfg), exist_ok=True)
    os.makedirs(deepen_dir(cfg), exist_ok=True)
    os.makedirs(wechatian_outbox(cfg), exist_ok=True)


def radar_json_path(date: str) -> str:
    os.makedirs(os.path.join(DATA_DIR, "radar"), exist_ok=True)
    return os.path.join(DATA_DIR, "radar", f"{date}.json")


def save_radar_state(date: str, items: List[Item], empty_sources: List[str]) -> str:
    payload = {
        "date": date,
        "empty_sources": empty_sources,
        "items": [it.to_dict() for it in items],
    }
    path = radar_json_path(date)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


def load_radar_state(date: str) -> Dict[str, Any] | None:
    path = radar_json_path(date)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def item_from_number(state: Dict[str, Any], number: int) -> Item | None:
    for raw in state.get("items") or []:
        meta = raw.get("meta") or {}
        if int(meta.get("number") or 0) == number:
            return Item.from_dict(raw)
    return None


def write_radar_note(cfg: Dict[str, Any], date: str, body: str) -> str:
    ensure_vault_dirs(cfg)
    path = os.path.join(radar_dir(cfg), f"{date}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
        if not body.endswith("\n"):
            f.write("\n")
    return path


def deepen_filename(item: Item) -> str:
    num = int(item.meta.get("number") or 0)
    slug = re.sub(r"[^\w\-]+", "-", (item.title or item.uid)[:40], flags=re.U).strip("-")
    if not slug:
        slug = item.uid[:8]
    return f"{num:02d}-{item.source}-{slug}.md"


def write_deepen_note(cfg: Dict[str, Any], item: Item, sections: Dict[str, str], extra: str = "") -> str:
    ensure_vault_dirs(cfg)
    path = os.path.join(deepen_dir(cfg), deepen_filename(item))
    lines = [
        f"# {(item.title_zh or item.title).strip()}",
        "",
        f"- 来源：{item.source}",
        f"- 早报编号：{item.meta.get('number', '')}",
        f"- 原链：{item.url}",
        "",
        "## 关于什么",
        "",
        sections.get("about") or "（待补）",
        "",
        "## 是干什么的",
        "",
        sections.get("does") or "（待补）",
        "",
        "## 可以用来干什么",
        "",
        sections.get("use") or "（待补）",
        "",
        "## 链接",
        "",
        item.url,
    ]
    extra_links = [u for u in (sections.get("links") or "").split() if u.startswith("http")]
    for url in extra_links:
        if url != item.url:
            lines.append(url)
    if extra.strip():
        lines += ["", "## 你的要求", "", extra.strip()]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).strip() + "\n")
    return path
