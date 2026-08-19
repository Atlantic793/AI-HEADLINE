"""DeepSeek：早报短讯 + 深挖三块。api_key 为空则跳过，不报成成功解读。"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

import requests

from collectors.base import Item, looks_zh, strip_html

_JSON_ARRAY_RE = re.compile(r"\[.*\]", re.S)
_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.S)
_ZH_LEAD_RE = re.compile(r"[\u4e00-\u9fff][^A-Za-z]{8,80}")


def has_api_key(llm_cfg: Dict[str, Any]) -> bool:
    return bool((llm_cfg.get("api_key") or "").strip())


def interpret_items(items: List[Item], llm_cfg: Dict[str, Any]) -> List[Item]:
    """中文标题 + 两三句导语。没有 key 时：中文稿用原文，英文稿只做来源包装。"""
    if not items:
        return items
    if not has_api_key(llm_cfg):
        print("[interpret] llm.api_key 为空，英文条目无法译成中文。请填写 DeepSeek Key。")
        for it in items:
            it.title_zh = _fallback_title_zh(it)
            it.blurb = _fallback_blurb(it)
        return items

    payload = [
        {
            "id": it.uid,
            "title": it.title,
            "excerpt": (it.summary or "")[:700],
            "source": it.source,
            "feed": it.meta.get("feed") or "",
            "event": it.meta.get("event") or "",
        }
        for it in items
    ]
    prompt = (
        "你在给会用 Cursor / Claude Code / 开源模型的中文开发者写手机早报。\n"
        "下面是 JSON 数组（id/title/excerpt/source/feed/event）。每条必须全部用中文。\n"
        "侧重点：大模型、AI 编程工具、插件/MCP/技能社区。不要写成公司财报或品牌稿。\n"
        "1) title_zh：10～24 字。\n"
        "   - event=new_repo 或标题含「新开源」：写成「某某开源了某工具」。\n"
        "   - event=new_release：写成「某某发布了某工具 版本号」，这是像样的版本，不是小补丁。\n"
        "   - event=trending：写成「开源热榜：仓库名」，禁止「发布」「推出」「开源了」。\n"
        "   - event=new_model：写成「谁发了什么模型」。\n"
        "   - 标题含「更新了」：禁止用「发布」「推出」。\n"
        "2) blurb：两到三句，110～180 字。先说这是什么（模型/CLI/插件/MCP），"
        "再说开发者能拿来干什么。必须用 excerpt 里的事实，不要「值得关注」「赋能」。\n"
        "   热榜只说今天为什么火，不要写成产品首发。小 push、修 bug 不要写成重大更新。\n\n"
        f"{json.dumps(payload, ensure_ascii=False)}\n\n"
        '只返回 JSON 数组：[{"id":"...","title_zh":"...","blurb":"..."}]'
    )
    try:
        rows = _parse_rows(_chat(llm_cfg, prompt))
    except Exception as exc:
        print(f"[interpret] 短讯失败: {exc}")
        rows = {}
    for it in items:
        row = rows.get(it.uid) or {}
        it.title_zh = (row.get("title_zh") or "").strip() or _fallback_title_zh(it)
        it.blurb = (row.get("blurb") or "").strip() or _fallback_blurb(it)
    return items


def deepen_item(item: Item, extra: str, llm_cfg: Dict[str, Any]) -> Dict[str, str]:
    """深挖三块。没有 key 时只填能从原文拿到的，其余留待补。"""
    empty = {
        "about": _fallback_blurb(item) or "（待填写 DeepSeek API Key 后再生成）",
        "does": "（待填写 DeepSeek API Key 后再生成）",
        "use": "（待填写 DeepSeek API Key 后再生成）",
        "links": item.url,
    }
    if not has_api_key(llm_cfg):
        print("[deepen] llm.api_key 为空，深挖笔记先写占位")
        return empty

    prompt = (
        "根据这条 AI 热点写一页中文说明，给会看 Obsidian 的开发者。\n"
        "三块都要具体，不要空话。\n"
        f"标题：{item.title}\n来源：{item.source}\n链接：{item.url}\n"
        f"正文摘录：{(item.summary or '')[:900]}\n"
        f"用户额外要求：{extra or '无'}\n\n"
        "只返回 JSON 对象："
        '{"about":"关于什么","does":"是干什么的","use":"可以用来干什么","links":"空格分隔的链接"}'
    )
    try:
        obj = _parse_object(_chat(llm_cfg, prompt))
    except Exception as exc:
        print(f"[deepen] 失败: {exc}")
        return empty
    links = obj.get("links") or item.url
    if item.url not in links:
        links = item.url + " " + links
    return {
        "about": obj.get("about") or empty["about"],
        "does": obj.get("does") or empty["does"],
        "use": obj.get("use") or empty["use"],
        "links": links,
    }


def _fallback_title_zh(item: Item) -> str:
    if looks_zh(item.title):
        return item.title.strip()
    if item.source == "github":
        name = str(item.meta.get("repo") or item.title).split("/")[-1]
        return f"开源热榜：{name}"
    if item.source == "huggingface":
        name = (item.title or "").split("/")[-1]
        return f"热门模型：{name}"
    lead = _chinese_lead(item.summary or "")
    if lead:
        return _clip(lead, 24)
    return ""


def _fallback_blurb(item: Item) -> str:
    text = strip_html(item.summary or item.title or "")
    text = _drop_promo(text)
    if item.source == "github" and looks_zh(text):
        parts = re.split(r"(?<=[。；])\s*(?=[A-Za-z])", text, maxsplit=1)
        text = parts[0]
    return _clip(text, 220)


_PROMO_MARKERS = ("点击下载", "白皮书", "扫码关注", "点击查看原文")


def _drop_promo(text: str) -> str:
    if not text:
        return ""
    parts = re.split(r"(?<=[。！？!?.])", text)
    keep = [p for p in parts if p.strip() and not any(m in p for m in _PROMO_MARKERS)]
    return strip_html("".join(keep)) or text


def _chinese_lead(text: str) -> str:
    m = _ZH_LEAD_RE.search(strip_html(text))
    return m.group(0).strip() if m else ""


def _clip(text: str, n: int) -> str:
    text = strip_html(text)
    if len(text) <= n:
        return text
    cut = text[:n]
    for sep in ("。", "！", "？", "；", ". ", "! ", "? "):
        i = cut.rfind(sep)
        if i >= int(n * 0.5):
            return cut[: i + len(sep)].strip()
    return cut.rstrip() + "…"


def _chat(cfg: Dict[str, Any], prompt: str) -> str:
    base = (cfg.get("base_url") or "https://api.deepseek.com").rstrip("/")
    url = base + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {cfg.get('api_key')}",
        "Content-Type": "application/json",
    }
    body = {
        "model": cfg.get("model") or "deepseek-v4-flash",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": float(cfg.get("temperature", 0.3)),
        "thinking": {"type": "disabled"},
    }
    timeout = int(cfg.get("timeout", 90))
    resp = requests.post(url, json=body, headers=headers, timeout=timeout)
    if resp.status_code == 400 and "thinking" in body:
        body.pop("thinking", None)
        resp = requests.post(url, json=body, headers=headers, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    return (msg.get("content") or msg.get("reasoning_content") or "").strip()


def _parse_rows(text: str) -> Dict[str, Dict[str, str]]:
    m = _JSON_ARRAY_RE.search(text)
    if not m:
        return {}
    try:
        arr = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}
    out: Dict[str, Dict[str, str]] = {}
    for obj in arr:
        if isinstance(obj, dict) and obj.get("id"):
            out[str(obj["id"])] = {
                "title_zh": str(obj.get("title_zh") or "").strip(),
                "blurb": str(obj.get("blurb") or obj.get("解读") or "").strip(),
            }
    return out


def _parse_object(text: str) -> Dict[str, str]:
    m = _JSON_OBJECT_RE.search(text)
    if not m:
        return {}
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}
    if not isinstance(obj, dict):
        return {}
    return {str(k): str(v).strip() if v is not None else "" for k, v in obj.items()}
