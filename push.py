"""推送：Wechatian 发件箱。"""
from __future__ import annotations

from typing import Any, Dict

from wechatian import write_outbox


def push_markdown(title: str, content: str, push_cfg: Dict[str, Any], cfg: Dict[str, Any] | None = None) -> Dict[str, Any]:
    channel = (push_cfg.get("channel") or "none").strip().lower()
    max_chars = int(push_cfg.get("max_chars", 1800) or 1800)
    if len(content) > max_chars:
        content = content[:max_chars] + "\n\n…（已截断）"

    if channel == "wechatian":
        if cfg is None:
            return {"ok": False, "error": "wechatian 需要完整 config"}
        filename = (push_cfg.get("outbox_filename") or "briefing.md").strip() or "briefing.md"
        result = write_outbox(cfg, filename, content)
        return {"ok": True, "path": result["path"]}

    return {"ok": True, "skipped": True, "error": "channel=none，未推送"}
