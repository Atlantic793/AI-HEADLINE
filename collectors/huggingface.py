"""HuggingFace Trending 模型。挂了就空着，不拿总 likes 榜凑数。"""
from __future__ import annotations

from typing import Any, List

from .base import Item, get_session, hours_ago, parse_datetime

TRENDING_URL = "https://huggingface.co/api/trending"
MODELS_URL = "https://huggingface.co/api/models"


def collect(limit: int, tz: str = "Asia/Shanghai", lookback_hours: int = 48) -> List[Item]:
    sess = get_session()
    entries: List[dict] = []
    try:
        resp = sess.get(TRENDING_URL, params={"limit": max(limit * 3, 12)}, timeout=30)
        resp.raise_for_status()
        entries = _entries(resp.json())
    except Exception as exc:
        print(f"[huggingface] trending 接口失败: {exc}")

    if not entries:
        try:
            resp = sess.get(
                MODELS_URL,
                params={"sort": "trendingScore", "direction": "-1", "limit": max(limit * 2, 8)},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                entries = [{"repoData": row, "repoType": "model"} for row in data]
        except Exception as exc:
            print(f"[huggingface] 采集失败: {exc}")
            return []

    items: List[Item] = []
    for entry in entries:
        repo_type = (entry.get("repoType") or entry.get("type") or "model").lower()
        if repo_type and repo_type not in ("model", "models"):
            continue
        repo = entry.get("repoData") or entry
        if not isinstance(repo, dict):
            continue
        rid = repo.get("id") or repo.get("repoId") or ""
        if not rid:
            continue
        task = repo.get("pipeline_tag") or ""
        likes = repo.get("likes", 0) or 0
        created = repo.get("createdAt") or repo.get("created_at") or ""
        created_dt = parse_datetime(created, tz)
        if created_dt is None or created_dt < hours_ago(tz, lookback_hours):
            continue
        summary = f"HuggingFace 新模型 {rid}"
        if task:
            summary += f"，任务 {task}"
        items.append(
            Item(
                title=rid,
                url=f"https://huggingface.co/{rid}",
                source="huggingface",
                category="模型",
                summary=summary,
                meta={
                    "id": rid,
                    "likes": likes,
                    "downloads": repo.get("downloads", 0) or 0,
                    "pipeline_tag": task,
                    "published": created_dt.isoformat(),
                    "event": "new_model",
                },
                date=created_dt.date().isoformat(),
            )
        )
    return items[:limit]


def _entries(data: Any) -> List[dict]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        print("[huggingface] 返回格式异常，跳过")
        return []
    for key in ("recentlyTrending", "trending", "models"):
        rows = data.get(key)
        if isinstance(rows, list):
            return [x for x in rows if isinstance(x, dict)]
    print("[huggingface] 返回格式异常，跳过")
    return []
