"""盯 Wechatian 当日对话：深挖 / 弃 / 留。"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from typing import Any, Dict, Set
from zoneinfo import ZoneInfo

import yaml

from collectors.base import DATA_DIR, DedupStore, SKIPPED_PATH, today_str
from interpret import deepen_item
from vault import item_from_number, load_radar_state, vault_root, write_deepen_note
from wechatian import read_commands, write_outbox

STATE_PATH = os.path.join(DATA_DIR, "watch_state.json")
LOCK_PATH = os.path.join(DATA_DIR, "watch.lock")


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _acquire_lock() -> bool:
    if os.path.exists(LOCK_PATH):
        try:
            old = int(open(LOCK_PATH, encoding="utf-8").read().strip())
            if old and _pid_alive(old) and old != os.getpid():
                print(f"[watch] 已有进程 {old} 在听，不重复开。")
                return False
        except Exception:
            pass
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(LOCK_PATH, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    return True


def _release_lock() -> None:
    try:
        if not os.path.exists(LOCK_PATH):
            return
        old = int(open(LOCK_PATH, encoding="utf-8").read().strip())
        if old == os.getpid():
            os.remove(LOCK_PATH)
    except Exception:
        pass


def load_config(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    if os.environ.get("DEEPSEEK_API_KEY"):
        cfg.setdefault("llm", {})["api_key"] = os.environ["DEEPSEEK_API_KEY"]
    return cfg


def _load_state() -> Dict[str, Any]:
    if not os.path.exists(STATE_PATH):
        return {}
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_state(state: Dict[str, Any]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def _handled_set(state: Dict[str, Any], date: str) -> Set[str]:
    raw = (state.get(date) or {}).get("handled") or []
    return set(str(x) for x in raw)


def process_once(cfg: Dict[str, Any], date: str, dry_run: bool = False) -> int:
    radar = load_radar_state(date)
    if not radar:
        print(f"[watch] 没有 {date} 的雷达状态，先跑 python main.py")
        return 0
    state = _load_state()
    handled = _handled_set(state, date)
    commands = read_commands(cfg, date)
    if not commands:
        return 0

    store = DedupStore(SKIPPED_PATH, int(cfg.get("dedup", {}).get("days", 7)))
    did = 0
    for kind, number, extra in commands:
        key = f"{kind}:{number}"
        if key in handled:
            continue
        item = item_from_number(radar, number)
        if item is None:
            print(f"[watch] 没有编号 {number}")
            continue
        if kind == "keep":
            print(f"[watch] 留 {number} {item.title}")
        elif kind == "skip":
            print(f"[watch] 弃 {number} {item.title}")
            store.mark_seen(item.uid, date)
        elif kind == "deepen":
            print(f"[watch] 深挖 {number} {item.title}")
            sections = deepen_item(item, extra, cfg.get("llm") or {})
            note_path = write_deepen_note(cfg, item, sections, extra)
            print(f"      笔记：{note_path}")
            if not dry_run:
                rel = note_path.replace(vault_root(cfg) + os.sep, "").replace("\\", "/")
                write_outbox(cfg, f"archived-{number}.md", f"已归档到 {rel}")
        else:
            continue
        handled.add(key)
        did += 1

    state.setdefault(date, {})["handled"] = sorted(handled)
    _save_state(state)
    store.flush()
    return did


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="监听微信回复")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--once", action="store_true", help="只扫一轮")
    parser.add_argument("--dry-run", action="store_true", help="深挖写笔记，不回微信")
    args = parser.parse_args(argv)
    if not os.path.exists(args.config):
        print(f"[!] 找不到 {args.config}")
        return 1
    cfg = load_config(args.config)
    tz = cfg.get("timezone") or "Asia/Shanghai"
    watch_cfg = cfg.get("watch") or {}
    poll = int(watch_cfg.get("poll_seconds") or 90)
    until = str(watch_cfg.get("until") or "23:59")

    if args.once:
        n = process_once(cfg, today_str(tz), args.dry_run)
        print(f"[watch] 本轮处理 {n} 条")
        return 0

    if not _acquire_lock():
        return 0
    print(f"[watch] 每 {poll}s 看一眼微信对话，直到 {until}。Ctrl+C 退出。")
    try:
        while True:
            now = datetime.now(ZoneInfo(tz))
            today = now.strftime("%Y-%m-%d")
            hhmm = now.strftime("%H:%M")
            try:
                process_once(cfg, today, args.dry_run)
            except KeyboardInterrupt:
                print("\n已退出。")
                return 0
            except Exception as exc:
                print(f"[watch] {exc}")
            if hhmm >= until:
                print("[watch] 到达截止时间，结束。")
                return 0
            try:
                time.sleep(poll)
            except KeyboardInterrupt:
                print("\n已退出。")
                return 0
    finally:
        _release_lock()


if __name__ == "__main__":
    sys.exit(main())
