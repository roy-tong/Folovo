from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

DEFAULT_RSSHUB_BASE = "https://rsshub.rssforever.com"

# Public RSSHub routes tested on 2026-11-30. Public instances are rate-limited and
# may change; set RSSHUB_BASE to your own instance for stable use.
RSSHUB_ROUTES: List[Dict[str, Any]] = [
    {
        "id": "rsshub-36kr-newsflashes",
        "name": "36氪快讯（RSSHub）",
        "route": "/36kr/newsflashes",
        "lang": "zh",
        "weight": 0.95,
        "status": "tested",
    },
    {
        "id": "rsshub-huxiu",
        "name": "虎嗅（RSSHub）",
        "route": "/huxiu/article",
        "lang": "zh",
        "weight": 0.90,
        "status": "tested",
    },
    {
        "id": "rsshub-jiqizhixin",
        "name": "机器之心（RSSHub）",
        "route": "/jiqizhixin/latest",
        "lang": "zh",
        "weight": 0.95,
        "status": "unstable",
    },
    {
        "id": "rsshub-pingwest",
        "name": "品玩（RSSHub）",
        "route": "/pingwest/feed",
        "lang": "zh",
        "weight": 0.90,
        "status": "unstable",
    },
    {
        "id": "rsshub-36kr-information",
        "name": "36氪资讯（RSSHub）",
        "route": "/36kr/information",
        "lang": "zh",
        "weight": 0.95,
        "status": "unstable",
    },
]

WECHAT_EXAMPLE = {
    "id": "wechat-example",
    "name": "微信公众号（示例，需替换）",
    "url": "https://wechat2rss.example.com/feed/REPLACE_ME.xml",
    "lang": "zh",
    "weight": 0.90,
    "kind": "wechat",
    "note": "替换成你自己的 wechat2rss / RSSHub 公众号输出；账号级 URL 不写进仓库。",
}


def _config_candidates() -> List[Path]:
    candidates: List[Path] = []
    env_path = os.environ.get("TOPICOVO_FEEDS")
    if env_path:
        candidates.append(Path(env_path).expanduser())
    candidates.append(Path.home() / ".topicovo" / "feeds.json")
    candidates.append(Path(__file__).resolve().parent.parent / "config" / "feeds.local.json")
    return candidates


def load_config() -> Dict[str, Any]:
    for path in _config_candidates():
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, list):
            return {"path": str(path), "rsshub_base": DEFAULT_RSSHUB_BASE, "feeds": data}
        if isinstance(data, dict):
            feeds = data.get("feeds") or []
            if isinstance(feeds, list):
                return {
                    "path": str(path),
                    "rsshub_base": data.get("rsshub_base") or DEFAULT_RSSHUB_BASE,
                    "feeds": feeds,
                }
    return {"path": None, "rsshub_base": DEFAULT_RSSHUB_BASE, "feeds": [WECHAT_EXAMPLE]}


def rsshub_base(config: Optional[Dict[str, Any]] = None) -> str:
    env_base = os.environ.get("RSSHUB_BASE")
    if env_base:
        return env_base.rstrip("/")
    config = config or load_config()
    return str(config.get("rsshub_base") or DEFAULT_RSSHUB_BASE).rstrip("/")


def build_rsshub_feeds(base: Optional[str] = None) -> List[Dict[str, Any]]:
    root = (base or rsshub_base()).rstrip("/")
    feeds: List[Dict[str, Any]] = []
    for route in RSSHUB_ROUTES:
        feeds.append(
            {
                "id": route["id"],
                "name": route["name"],
                "url": root + route["route"],
                "lang": route.get("lang", "zh"),
                "weight": route.get("weight", 0.9),
                "kind": "rsshub",
                "status": route.get("status", ""),
            }
        )
    return feeds


def _normalize_feed(feed: Dict[str, Any], index: int) -> Optional[Dict[str, Any]]:
    url = str(feed.get("url") or "").strip()
    if not url.startswith("http"):
        return None
    return {
        "id": str(feed.get("id") or f"local-{index}"),
        "name": str(feed.get("name") or url),
        "url": url,
        "lang": str(feed.get("lang") or "mixed"),
        "weight": float(feed.get("weight", 0.9) or 0.9),
        "kind": str(feed.get("kind") or "local"),
        "note": str(feed.get("note") or ""),
    }


def local_feeds(config: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    config = config or load_config()
    feeds: List[Dict[str, Any]] = []
    for index, feed in enumerate(config.get("feeds") or [], start=1):
        if not isinstance(feed, dict):
            continue
        normalized = _normalize_feed(feed, index)
        if normalized:
            feeds.append(normalized)
    return feeds


def _is_placeholder(feed: Dict[str, Any]) -> bool:
    url = str(feed.get("url") or "")
    return "REPLACE_ME" in url or "example.com" in url


def profile_feeds(profiles: Sequence[str]) -> List[Dict[str, Any]]:
    requested = [str(profile).strip().lower() for profile in profiles if str(profile).strip()]
    if not requested:
        return []
    config = load_config()
    feeds: List[Dict[str, Any]] = []
    if any(name in ("rsshub", "all") for name in requested):
        feeds.extend(build_rsshub_feeds(rsshub_base(config)))
    if any(name in ("wechat", "local", "all") for name in requested):
        local = local_feeds(config)
        if "wechat" in requested and "local" not in requested:
            local = [feed for feed in local if feed.get("kind") == "wechat"]
        feeds.extend(local)
    seen = set()
    unique: List[Dict[str, Any]] = []
    for feed in feeds:
        if _is_placeholder(feed):
            continue
        if feed["url"] in seen:
            continue
        seen.add(feed["url"])
        unique.append(feed)
    return unique


def describe() -> Dict[str, Any]:
    config = load_config()
    return {
        "rsshub_base": rsshub_base(config),
        "rsshub_routes": build_rsshub_feeds(rsshub_base(config)),
        "config_path": config.get("path"),
        "local_feeds": local_feeds(config),
        "usage": "sweep ... --profile rsshub,wechat；本地 feeds 放 ~/.topicovo/feeds.json 或 config/feeds.local.json",
    }
