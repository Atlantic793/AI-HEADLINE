"""采集 → 排序 → 短讯 → 雷达笔记 → Wechatian 早报。"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple

import yaml

from collectors import arxiv, community, github, hackernews, huggingface, labs, rss
from collectors.excerpt import enrich_items
from collectors.base import DedupStore, Item, LAST_PUSH_PATH, SKIPPED_PATH, dedup_items, set_keywords, today_str
from collectors.focus import set_focus
from digest import render_radar, render_wechat
from interpret import interpret_items
from push import push_markdown
from rank import record_github_seen, select_briefing
from vault import ensure_vault_dirs, save_radar_state, write_radar_note


def load_config(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    if os.environ.get("DEEPSEEK_API_KEY"):
        cfg.setdefault("llm", {})["api_key"] = os.environ["DEEPSEEK_API_KEY"]
    return cfg


def collect_all(cfg: Dict[str, Any], tz: str) -> Tuple[List[Item], List[str]]:
    sources = cfg.get("sources", {})
    limits = cfg.get("limits", {})
    hours = int(cfg.get("lookback_hours") or 48)
    feeds = cfg.get("rss_feeds", [])
    items: List[Item] = []
    empty: List[str] = []

    def take(name: str, enabled: bool, fn) -> None:
        if not enabled:
            return
        try:
            batch = fn()
        except Exception as exc:
            print(f"[{name}] 采集失败: {exc}")
            empty.append(name)
            return
        if not batch:
            print(f"[{name}] 今天没有新条目")
            empty.append(name)
            return
        items.extend(batch)

    take("github", sources.get("github", True), lambda: github.collect(int(limits.get("github", 6)), tz))
    take(
        "hackernews",
        sources.get("hackernews", True),
        lambda: hackernews.collect(int(limits.get("hackernews", 6)), hours),
    )
    take("arxiv", sources.get("arxiv", True), lambda: arxiv.collect(int(limits.get("arxiv", 4)), tz, hours))
    take("rss", sources.get("rss", True), lambda: rss.collect(feeds, int(limits.get("rss", 6)), tz, hours))
    take(
        "labs",
        sources.get("labs", True),
        lambda: labs.collect(
            (cfg.get("lab_orgs") or {}).get("github") or [],
            (cfg.get("lab_orgs") or {}).get("huggingface") or [],
            tz,
            hours,
            cfg.get("watch_repos") or [],
        ),
    )
    take(
        "community",
        sources.get("community", True),
        lambda: community.collect(cfg.get("github_topics") or [], tz, hours, int(limits.get("community", 6))),
    )
    take("huggingface", sources.get("huggingface", True), lambda: huggingface.collect(int(limits.get("huggingface", 4)), tz, hours))
    return dedup_items(items), empty


def _already_pushed(today: str) -> bool:
    if not os.path.exists(LAST_PUSH_PATH):
        return False
    try:
        with open(LAST_PUSH_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return bool(data.get("ok") and data.get("date") == today)
    except Exception:
        return False


def _mark_pushed(today: str) -> None:
    os.makedirs(os.path.dirname(LAST_PUSH_PATH), exist_ok=True)
    with open(LAST_PUSH_PATH, "w", encoding="utf-8") as f:
        json.dump({"date": today, "ok": True}, f, ensure_ascii=False, indent=2)


def run(cfg: Dict[str, Any], args: argparse.Namespace) -> int:
    tz = cfg.get("timezone") or "Asia/Shanghai"
    today = today_str(tz)
    if not args.dry_run and not getattr(args, "force", False) and _already_pushed(today):
        print(f"=== AI 早报 · {today} ===")
        print("今日已推过，跳过（开机补跑不会再发一封）。")
        return 0
    set_keywords(cfg.get("ai_keywords"))
    set_focus(cfg.get("focus_keywords"), cfg.get("noise_keywords"))
    max_items = int((cfg.get("briefing") or {}).get("max_items") or 10)
    max_github = int((cfg.get("briefing") or {}).get("max_github") or 3)
    max_labs = int((cfg.get("briefing") or {}).get("max_labs") or 3)
    max_media = int((cfg.get("briefing") or {}).get("max_media") or 2)

    print(f"=== AI 早报 · {today} ===")
    print("[1/5] 采集…")
    items, empty_sources = collect_all(cfg, tz)
    print(f"      共 {len(items)} 条；空源：{empty_sources or '无'}")

    print("[2/5] 过滤弃稿 + 按时间排序…")
    dedup_days = int(cfg.get("dedup", {}).get("days", 7))
    store = DedupStore(SKIPPED_PATH, dedup_days)
    cutoff = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=dedup_days)).date().isoformat()
    store.prune(cutoff)
    fresh = [it for it in items if not store.contains(it.uid)]
    print(f"      候选 {len(fresh)}，用户弃过 {len(items) - len(fresh)}")
    picked = select_briefing(fresh, today, max_items, max_github, max_labs, max_media, tz)
    if not picked:
        print("[!] 没有可推的新条目，不凑数。")
        store.flush()
        return 0
    print(f"      早报 {len(picked)} 条（上限 {max_items}）")

    print("[3/5] 正文摘录 + 新闻短讯…")
    picked = enrich_items(picked)
    excerpted = sum(1 for it in picked if it.meta.get("excerpted"))
    if excerpted:
        print(f"      补了 {excerpted} 条正文")
    if args.no_interpret:
        print("      已跳过中文改写")
    else:
        picked = interpret_items(picked, cfg.get("llm", {}))

    print("[4/5] 写雷达笔记…")
    wechat_body = render_wechat(picked, today)
    radar_body = render_radar(picked, today, empty_sources)
    save_radar_state(today, picked, empty_sources)
    try:
        ensure_vault_dirs(cfg)
        radar_path = write_radar_note(cfg, today, radar_body)
        print(f"      {radar_path}")
    except Exception as exc:
        print(f"      雷达未写入库：{exc}")
        radar_path = ""

    print("[5/5] 推送到微信通道…")
    push_cfg = dict(cfg.get("push") or {})
    if args.dry_run:
        push_cfg["channel"] = "none"
    push_cfg["outbox_filename"] = f"briefing-{today}.md"
    result = push_markdown(f"AI 早报 {today}", wechat_body, push_cfg, cfg)
    delivered = False
    if result.get("skipped"):
        print("      未发微信（dry-run 或 channel=none）。")
    elif result.get("ok"):
        print(f"      已写入发件箱：{result.get('path')}")
        print("      装好 Wechatian 且 Obsidian 开着时，约 1 分钟后手机能收到。")
        delivered = True
    else:
        print(f"      推送失败: {result.get('error')}（下次会再推）")

    if delivered:
        _mark_pushed(today)
        record_github_seen(picked, today)
    store.flush()
    if radar_path:
        print("完成。用 python watch.py 监听「深挖 / 弃 / 留」。")
    else:
        print("完成。库路径不对时，先把 obsidian.vault_path 填对。")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="AI 早报")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--dry-run", action="store_true", help="写雷达，不发微信")
    parser.add_argument("--force", action="store_true", help="今天已推过也再跑一版")
    parser.add_argument("--no-interpret", action="store_true")
    args = parser.parse_args(argv)
    if not os.path.exists(args.config):
        print(f"[!] 找不到 {args.config}")
        return 1
    return run(load_config(args.config), args)


if __name__ == "__main__":
    sys.exit(main())
