"""Offline source self-check for `folovo signal doctor --offline` (zero network requests)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from . import sources as sources_mod
from .feeds import profile_feeds

_ADAPTER_OVERRIDE = {"reports": "fetch_aihot_reports"}


def offline_requested(args) -> bool:
    return bool(getattr(args, "offline", False)) or os.environ.get("FOLOVO_OFFLINE") == "1"


def run_offline_doctor(args) -> int:
    selected = sources_mod.resolve_sources(args.sources, args.days)
    print("doctor（离线模式，零网络请求）：query=%r，sources=%s" % (args.query, ",".join(selected)))
    errors = []
    rows = []
    for sid in selected:
        reg = sources_mod.SOURCE_REGISTRY.get(sid) or {}
        fn_name = _ADAPTER_OVERRIDE.get(sid, "fetch_" + sid)
        fn = getattr(sources_mod, fn_name, None)
        ok = bool(reg.get("id") == sid and reg.get("kind") and callable(fn))
        rows.append((sid, reg.get("name", sid), "OK" if ok else "缺失", fn_name))
        if not ok:
            errors.append("source %s adapter/metadata invalid" % sid)

    feed_items = profile_feeds(args.profile) if args.profile else list(sources_mod.FEEDS)
    bad_feeds = [f.get("id", "?") for f in feed_items if urlsplit(str(f.get("url") or "")).scheme not in ("http", "https")]
    if bad_feeds:
        errors.append("invalid feed urls: " + ",".join(map(str, bad_feeds)))

    local_feed_cfg = Path(os.path.expanduser("~/.folovo/feeds.json"))
    if local_feed_cfg.is_file():
        try:
            json.loads(local_feed_cfg.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append("local feeds.json invalid JSON: %s" % exc)

    print("%-14s %-20s %-8s %s" % ("信源ID", "信源", "自检", "本地适配器"))
    print("-" * 72)
    for sid, name, status, fn_name in rows:
        print("%-14s %-20s %-8s %s" % (sid, name[:20], status, fn_name))
    print("离线自检汇总：%d 个信源适配器就绪，feed 配置检查 %s；未发起任何网络请求（在线体检请去掉 --offline）" % (
        len(rows), "通过" if not bad_feeds else "失败"))
    return 0 if not errors else 1
