"""Wechatian 文件通道：往 outbox 丢 markdown，从当日对话笔记读回复。"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Tuple

from vault import wechatian_inbox, wechatian_outbox

DEEPEN_RE = re.compile(
    r"(?:深挖\s*(\d+)|(\d+)\s*深挖)(?:\s*[:：,\s]+(.+))?",
    re.I,
)
SKIP_RE = re.compile(r"弃\s*([0-9、,，\s和与]+)")
KEEP_RE = re.compile(r"留\s*([0-9、,，\s和与]+)")
NUM_RE = re.compile(r"\d+")
# Wechatian 当日笔记： **09:42** · 接收 / 发送
_BLOCK_RE = re.compile(
    r"\*\*(?P<time>\d{1,2}:\d{2})\*\*\s*·\s*(?P<dir>接收|发送)\s*\n+(?P<body>.*?)(?=\n\*\*\d{1,2}:\d{2}\*\*\s*·|\Z)",
    re.S,
)


def write_outbox(cfg: Dict[str, Any], filename: str, content: str) -> Dict[str, Any]:
    outbox = wechatian_outbox(cfg)
    os.makedirs(outbox, exist_ok=True)
    path = os.path.join(outbox, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content.strip() + "\n")
    return {"ok": True, "path": path}


def conversation_path(cfg: Dict[str, Any], date: str) -> str:
    return os.path.join(wechatian_inbox(cfg), f"{date}.md")


def _parse_numbers(blob: str) -> List[int]:
    nums = []
    for m in NUM_RE.findall(blob or ""):
        n = int(m)
        if 1 <= n <= 20 and n not in nums:
            nums.append(n)
    return nums


def parse_commands(text: str) -> List[Tuple[str, int, str]]:
    """从对话笔记里抽出 (deepen|skip|keep, number, extra)。"""
    if not text:
        return []
    found: List[Tuple[str, int, str]] = []
    seen = set()

    def add(kind: str, number: int, extra: str = "") -> None:
        key = (kind, number, extra.strip())
        if key in seen:
            return
        seen.add(key)
        found.append((kind, number, extra.strip()))

    for m in DEEPEN_RE.finditer(text):
        number = int(m.group(1) or m.group(2))
        extra = (m.group(3) or "").strip()
        add("deepen", number, extra)
    for m in SKIP_RE.finditer(text):
        for n in _parse_numbers(m.group(1)):
            add("skip", n)
    for m in KEEP_RE.finditer(text):
        for n in _parse_numbers(m.group(1)):
            add("keep", n)
    return found


def incoming_text(cfg: Dict[str, Any], date: str) -> str:
    """只拼「接收」块。发件箱发出去的早报里也有「深挖 3」字样，不能算指令。"""
    path = conversation_path(cfg, date)
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()
    chunks: List[str] = []
    for m in _BLOCK_RE.finditer(raw):
        if m.group("dir") != "接收":
            continue
        lines = []
        for line in m.group("body").splitlines():
            s = line.strip()
            if s.startswith(">"):
                s = s[1:].strip()
            if s:
                lines.append(s)
        if lines:
            chunks.append("\n".join(lines))
    return "\n".join(chunks)


def read_commands(cfg: Dict[str, Any], date: str) -> List[Tuple[str, int, str]]:
    return parse_commands(incoming_text(cfg, date))
