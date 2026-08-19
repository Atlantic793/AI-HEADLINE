"""数据模型、去重存储与通用工具。"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import requests

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT_DIR, "data")
SKIPPED_PATH = os.path.join(DATA_DIR, "skipped.json")
LAST_PUSH_PATH = os.path.join(DATA_DIR, "last_push.json")

_HTML_TAG_RE = re.compile(r"<[^>]+>")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# 默认 AI 相关性关键词（config 里可覆盖）
AI_KEYWORDS: List[str] = [
    "ai", "llm", "gpt", "agent", "machine learning", "deep learning", "neural",
    "transformer", "diffusion", "rag", "nlp", "computer vision", "generative",
    "chatbot", "openai", "claude", "gemini", "llama", "langchain", "pytorch",
    "tensorflow", "vllm", "fine-tuning", "inference", "embedding", "multimodal",
    "stable diffusion", "vision", "genai", "agi",
    "大模型", "人工智能", "深度学习", "机器学习", "多模态", "生成式", "智能体", "aigc",
    "机器人", "智驾", "自动驾驶", "英伟达", "豆包", "deepseek", "通义", "智谱",
    "具身", "robotaxi", "openai", "chatgpt",
]


def set_keywords(keywords: Optional[List[str]]) -> None:
    """用配置里的关键词覆盖默认值。"""
    global AI_KEYWORDS
    if keywords:
        AI_KEYWORDS = [str(k).lower() for k in keywords]


def get_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def now_tz(tz_name: str) -> datetime:
    return datetime.now(ZoneInfo(tz_name))


def today_str(tz_name: str) -> str:
    return now_tz(tz_name).strftime("%Y-%m-%d")


def normalize_space(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def strip_html(text: Optional[str]) -> str:
    return normalize_space(_HTML_TAG_RE.sub(" ", text or ""))


def looks_zh(text: Optional[str], min_chars: int = 4) -> bool:
    return sum(1 for ch in (text or "") if "\u4e00" <= ch <= "\u9fff") >= min_chars


def parse_num(text: Optional[str]) -> int:
    """把 '1.2k' / '12,345' / '1.5m' 之类转成整数。"""
    s = normalize_space(text).lower().replace(",", "").replace("，", "")
    if not s:
        return 0
    m = re.match(r"([\d.]+)\s*([km]?)", s)
    if not m:
        return 0
    try:
        val = float(m.group(1))
    except ValueError:
        return 0
    mult = {"k": 1000, "m": 1000000, "": 1}.get(m.group(2), 1)
    return int(val * mult)


@dataclass
class Item:
    title: str
    url: str
    source: str            # github | hackernews | arxiv | rss | huggingface
    category: str          # 开源仓库 | 模型 | 论文 | 新闻资讯
    summary: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)
    date: str = ""
    interpretation: str = ""
    blurb: str = ""  # 早报中文导语
    title_zh: str = ""  # 早报中文标题，空则用原标题

    @property
    def uid(self) -> str:
        return hashlib.md5(self.url.strip().encode("utf-8")).hexdigest()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Item":
        return cls(**d)


def hours_ago(tz_name: str, hours: int) -> datetime:
    return now_tz(tz_name) - timedelta(hours=hours)


def parse_datetime(value: Any, tz_name: str = "Asia/Shanghai") -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo(tz_name))
        return dt.astimezone(ZoneInfo(tz_name))
    text = str(value).strip()
    if not text:
        return None
    iso = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(ZoneInfo(tz_name))
    except ValueError:
        pass
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").replace(tzinfo=ZoneInfo(tz_name))
    except ValueError:
        return None


def published_at(item: Item, tz_name: str = "Asia/Shanghai") -> Optional[datetime]:
    for key in ("published", "created_at", "pushed_at", "lastModified"):
        dt = parse_datetime(item.meta.get(key), tz_name)
        if dt is not None:
            return dt
    return parse_datetime(item.date, tz_name)


def format_published(item: Item, tz_name: str = "Asia/Shanghai") -> str:
    kind = str(item.meta.get("published_kind") or "")
    if kind == "trending":
        return "今日热榜"
    dt = published_at(item, tz_name)
    if dt is None:
        return "时间不详"
    return f"{dt.month}月{dt.day}日 {dt.strftime('%H:%M')}"


def recency_bonus(item: Item, tz_name: str = "Asia/Shanghai") -> int:
    dt = published_at(item, tz_name)
    if dt is None:
        return 0
    hours = (now_tz(tz_name) - dt).total_seconds() / 3600
    if hours < 0:
        return 40
    if hours <= 6:
        return 50
    if hours <= 12:
        return 30
    if hours <= 24:
        return 20
    if hours <= 48:
        return 8
    return 0


def is_ai_text(text: str) -> bool:
    """短英文词按单词边界匹配，避免 ai 命中 said / email。"""
    text = strip_html(text).lower()
    if not text.strip():
        return False
    for raw in AI_KEYWORDS:
        key = str(raw).lower()
        if not key:
            continue
        if any("\u4e00" <= ch <= "\u9fff" for ch in key) or " " in key or len(key) > 3:
            if key in text:
                return True
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", text):
            return True
    return False


def is_ai_related(item: Item, title_only: bool = False) -> bool:
    if title_only:
        return is_ai_text(item.title)
    return is_ai_text(f"{item.title} {item.summary}")


def dedup_items(items: List[Item]) -> List[Item]:
    """按 URL 去重（保留先出现的一条）。"""
    seen: set = set()
    out: List[Item] = []
    for it in items:
        if it.uid in seen:
            continue
        seen.add(it.uid)
        out.append(it)
    return out


class DedupStore:
    """只记录用户点过「弃」的 URL，昨天推过的今天仍可再出现。"""

    def __init__(self, path: str, days: int = 7):
        self.path = path
        self.days = days
        self._seen: Dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self._seen = data
            except Exception:
                self._seen = {}

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self._seen, f, ensure_ascii=False, indent=2)

    def contains(self, uid: str) -> bool:
        return uid in self._seen

    def mark_seen(self, uid: str, date: str) -> None:
        self._seen[uid] = date

    def prune(self, cutoff_date: str) -> None:
        """删除 cutoff_date 之前的记录（ISO 日期字符串可直接比较）。"""
        self._seen = {k: v for k, v in self._seen.items() if v >= cutoff_date}

    def flush(self) -> None:
        self._save()
