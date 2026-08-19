"""开发者雷达：模型 / 工具 / 插件社区，压掉财报和品牌稿。"""
from __future__ import annotations

from typing import Iterable, List, Optional, Tuple

from .base import Item, strip_html

# 普通关注：命中 +1。Cursor / DeepSeek Harness 加倍。
FOCUS_KEYWORDS: List[Tuple[str, int]] = [
    ("deepseek-harness", 6),
    ("deepseek harness", 6),
    ("dsh-plugin", 5),
    ("dsh plugin", 5),
    ("cursor origin", 4),
    ("origin.cursor", 4),
    ("cursor", 4),
    ("anysphere", 3),
    ("grok-build", 3),
    ("grok", 3),
    ("spacexai", 3),
    ("trae", 3),
    ("workbuddy", 3),
    ("codebuddy", 2),
    ("mcp", 2),
    ("claude code", 2),
    ("claude-code", 2),
    ("plugin", 1),
    ("plugins", 1),
    ("skill", 1),
    ("skills", 1),
    ("harness", 2),
    ("cli", 1),
    ("vscode", 1),
    ("continue", 1),
    ("cline", 1),
    ("aider", 1),
    ("copilot", 1),
    ("codex", 1),
    ("openrouter", 1),
    ("ollama", 1),
    ("vllm", 1),
    ("sglang", 1),
    ("comfyui", 1),
    ("openwebui", 1),
    ("openhands", 1),
    ("gguf", 1),
    ("mlx", 1),
    ("lora", 1),
    ("weights", 1),
    ("open-weight", 1),
    ("open weight", 1),
    ("插件", 2),
    ("技能", 1),
    ("开源权重", 1),
    ("编程代理", 2),
    ("agent skill", 1),
    ("deepseek", 3),
    ("kimi", 1),
    ("qwen", 1),
    ("glm", 1),
    ("claude", 1),
    ("gemini", 1),
    ("gpt", 1),
    ("llm", 1),
    ("huggingface", 1),
    ("anthropic", 1),
    ("code hosting", 2),
    ("cordis", 2),
    ("xai-org", 2),
]

OFFICIAL_FEEDS = {
    "DeepMind",
    "OpenAI",
    "Google AI",
    "Hugging Face Blog",
    "千问博客",
    "DeepSeek",
    "Kimi",
    "千问",
    "智谱",
    "MiniMax",
    "Cursor Changelog",
    "DeepSeek Harness",
    "DeepSeek Harness 插件",
    "Cursor 插件",
    "Grok Build",
    "Grok 插件市场",
    "Trae",
    "WorkBuddy",
}

NOISE_KEYWORDS: List[str] = [
    "财报", "净利润", "营收", "足球", "球迷", "联赛", "电影", "票房",
    "robotaxi", "智驾", "自动驾驶", "泳池",
    "上市", "市值", "开盘", "科创板", "股价",
]

_FOCUS: List[Tuple[str, int]] = [(k.lower(), w) for k, w in FOCUS_KEYWORDS]
_NOISE: List[str] = [k.lower() for k in NOISE_KEYWORDS]


def set_focus(focus: Optional[Iterable[str]] = None, noise: Optional[Iterable[str]] = None) -> None:
    global _FOCUS, _NOISE
    if focus:
        extra = [(str(k).lower(), 1) for k in focus if str(k).strip()]
        _FOCUS = list(_FOCUS) + extra
    if noise:
        _NOISE = [str(k).lower() for k in noise if str(k).strip()]


def _blob(item: Item) -> str:
    return strip_html(f"{item.title} {item.summary} {item.meta.get('feed', '')}").lower()


def focus_score(item: Item) -> int:
    text = _blob(item)
    score = sum(w for k, w in _FOCUS if k in text)
    if item.meta.get("priority"):
        score += 4
    return score


def is_noise(item: Item) -> bool:
    text = _blob(item)
    return any(k in text for k in _NOISE)


def is_lab(item: Item) -> bool:
    return (item.meta.get("kind") or "") in ("github_org", "hf_org", "plugin_community")


def is_official(item: Item) -> bool:
    if item.meta.get("official"):
        return True
    return str(item.meta.get("feed") or "") in OFFICIAL_FEEDS


def is_media(item: Item) -> bool:
    if is_lab(item) or is_official(item):
        return False
    if item.source == "hackernews":
        return True
    if item.source != "rss":
        return False
    return True
