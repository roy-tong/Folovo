from __future__ import annotations

import io
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote, urlencode, urlsplit

from .cache import fetch_cached
from .normalize import (
    CJK_RE,
    build_item,
    clean_text,
    now_utc,
    parse_datetime,
    term_match,
)
from .schema import make_source

AIHOT_BASE = "https://aihot.news"
RADAR_BASE = "https://news.learnprompt.pro/data"

@dataclass
class SourceResult:
    source_id: str
    items: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None
    elapsed_ms: int = 0
    requests: int = 0


SOURCE_REGISTRY: Dict[str, Dict[str, Any]] = {
    "aihot": {
        "id": "aihot",
        "name": "AIHOT",
        "kind": "curated_api",
        "lang": "zh",
        "weight": 1.15,
        "description": "中文 AI 精选与事件聚合；关键词检索 7 天内条目，附分数、推荐理由和原文链接",
    },
    "radar": {
        "id": "radar",
        "name": "AI News Radar",
        "kind": "archive_json",
        "lang": "mixed",
        "weight": 1.10,
        "description": "24,000+ 条 AI 资讯归档，含中文 AI 媒体、小红书/抖音、WaytoAGI、AIbase",
    },
    "reports": {
        "id": "reports",
        "name": "AIHOT 日报归档",
        "kind": "report_archive",
        "lang": "zh",
        "weight": 1.15,
        "description": "AIHOT 日报归档，最多 180 期；按关键词回补 7 天以上历史",
    },
    "rss": {
        "id": "rss",
        "name": "中文/英文 RSS",
        "kind": "rss",
        "lang": "mixed",
        "weight": 1.0,
        "description": "量子位、InfoQ、钛媒体、爱范儿、少数派、雷峰网，以及可扩展的自定义 feed",
    },
    "arxiv": {
        "id": "arxiv",
        "name": "arXiv",
        "kind": "paper_api",
        "lang": "en",
        "weight": 1.05,
        "description": "论文元数据与摘要；中文关键词需要 --en 英文别名",
    },
    "hn": {
        "id": "hn",
        "name": "Hacker News",
        "kind": "forum_api",
        "lang": "en",
        "weight": 0.90,
        "description": "技术社区讨论与热度；中文关键词需要 --en 英文别名",
    },
}

FEEDS: List[Dict[str, Any]] = [
    {"id": "qbitai", "name": "量子位", "url": "https://www.qbitai.com/feed", "lang": "zh", "weight": 1.0},
    {"id": "infoq", "name": "InfoQ 中文", "url": "https://www.infoq.cn/feed", "lang": "zh", "weight": 0.95},
    {"id": "tmtpost", "name": "钛媒体", "url": "https://www.tmtpost.com/rss.xml", "lang": "zh", "weight": 0.95},
    {"id": "ifanr", "name": "爱范儿", "url": "https://www.ifanr.com/feed", "lang": "zh", "weight": 0.95},
    {"id": "sspai", "name": "少数派", "url": "https://sspai.com/feed", "lang": "zh", "weight": 0.90},
    {"id": "leiphone", "name": "雷峰网", "url": "https://www.leiphone.com/feed", "lang": "zh", "weight": 0.95},
    {"id": "techcrunch-ai", "name": "TechCrunch AI", "url": "https://techcrunch.com/category/artificial-intelligence/feed/", "lang": "en", "weight": 1.0},
    {"id": "the-decoder", "name": "The Decoder", "url": "https://the-decoder.com/feed/", "lang": "en", "weight": 0.95},
]


class _CachedHTTPResponse(io.BytesIO):
    def __init__(self, response):
        super().__init__(response.body)
        self.headers = response.headers
        self._url = response.url

    def geturl(self):
        return self._url

import types as _types
import importlib as _importlib
from dataclasses import MISSING as _LAZY_DEFAULT
_part_0 = _importlib.import_module('folovo.sources_parts.part_1')
_part_1 = _importlib.import_module('folovo.sources_parts.part_2')
_part_2 = _importlib.import_module('folovo.sources_parts.part_3')
def _bind_local(value,g):
    if not isinstance(value,_types.FunctionType): return value
    fn=_types.FunctionType(value.__code__,g,value.__name__,value.__defaults__,value.__closure__)
    fn.__kwdefaults__=value.__kwdefaults__;fn.__annotations__=dict(getattr(value,'__annotations__',{}));fn.__dict__.update(getattr(value,'__dict__',{}))
    return fn
_g=globals()
for _n in ['source_ids', '_registry_source', 'resolve_sources', '_json_or_none', '_aihot_item', '_query_variants', '_collect_aihot_items', 'fetch_aihot', 'fetch_aihot_reports', '_radar_row']:
    _v=getattr(_part_0,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_0,_n,_v);_g[_n]=_v
for _n in ['fetch_radar', '_feed_entries', '_stdlib_feed', 'parse_feed', '_shared_feed', '_shared_hn', '_feed_source', 'fetch_rss', 'fetch_arxiv']:
    _v=getattr(_part_1,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_1,_n,_v);_g[_n]=_v
for _n in ['fetch_hn', 'fetch_all']:
    _v=getattr(_part_2,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_2,_n,_v);_g[_n]=_v
del _n, _v

ADAPTERS = {
    "aihot": fetch_aihot,
    "reports": fetch_aihot_reports,
    "radar": fetch_radar,
    "rss": fetch_rss,
    "arxiv": fetch_arxiv,
    "hn": fetch_hn,
}

