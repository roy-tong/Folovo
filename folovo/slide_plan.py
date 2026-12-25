"""IR → slide page plan for deck briefs and ``ovo.deck-review/1`` documents.

The brief is built from the approved draft and the evidence ledger; it never
re-parses Markdown and never invents a fact. Rendering lives in ``deck_render``
and the shared review in ``deck_audit``.
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import creative as creative_mod
from . import design as design_mod
from . import editorial_policy, knowledge, platforms, projects, review as review_mod, routing
from .normalize import clean_text, iso, now_utc
from .projects import load_project, project_dir, read_json, read_jsonl

DECK_SCHEMA = "folovo.deck/1"
BRIEF_SCHEMA = "my-taste.deck-brief/1"
#: 共享层的确定性审查合同；本文件只负责组文档与执行，规则正本在 ovo_content.deck。
REVIEW_SCHEMA = "ovo.deck-review/1"

# 三档生产路径：结构草稿 → 专业版 → 创意版。
# 档位决定页序、是否绑定设计令牌、以及能不能对外；它不是排版主题。
# `structural-draft` 沿用 deck-brief 既有取值，不为了改名去动下游合同。
DRAFT_TIER = "structural-draft"
DECK_TIERS = (DRAFT_TIER, "professional", "creative")

# 创意版的验收标准：没有这些就不许自称 creative。
CREATIVE_ACCEPTANCE = (
    "概念一句话：这套视觉要让人记住什么，且必须能被证据支持",
    "视觉参考 3–5 张（My Taste contract §3 的边界），并写明取用其中哪一部分",
    "先出 Hero / 证据 / 论证 / 收尾 四页原型，评审通过后再铺全篇",
    "设计令牌与图形母题写进 deck-brief 的 creative 块，换机器也能复现",
    "产品负责人签核后才算创意版；签核前状态是 pending_human_signoff",
)

TIER_NOTES = {
    DRAFT_TIER: (
        "结构草稿：材料、页序与缺口已就位，但未经过 My Taste 的 Creative Direction、"
        "视觉参考和 4 页原型评审。对外 BP/发布会/品牌材料请用 My Taste 重做视觉。"
    ),
    "professional": (
        "专业版：阅读顺序、逐节展开、材料附录与讲者备注已铺满，用 My Taste 现有组件直接渲染。"
        "未经 Creative Direction 与视觉参考评审，可内部或客户讨论用，不算品牌级创意稿。"
    ),
    "creative": (
        "创意版：已绑定 My Taste Creative Direction 与设计令牌；概念、视觉参考与四页原型"
        "仍需人工签核，签核前不对外称「已完成创意设计」。"
    ),
}


#: 逐槽文字预算：先算再排，避免把 90 字的段落塞进 40 字的槽位。
#: 单位是去除空白后的字符数；超了先删内容，不要靠缩字号。
SLOT_BUDGET = {"title": 24, "lede": 60, "claim": 40, "desc": 40, "notes": 160}


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: List[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("style", "script"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag.lower() in ("style", "script") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and str(data).strip():
            self.parts.append(str(data).strip())


_SLIDE_MEASUREMENT_KEYS = (
    "min_font_px", "title_font_px", "body_font_px", "geometry", "visual",
    "blocks", "footer_top", "overflow", "card_gap", "empty_blocks",
    "broken_media", "regions",
)

import types as _types
import importlib as _importlib
from dataclasses import MISSING as _LAZY_DEFAULT
_part_0 = _importlib.import_module('folovo.slide_plan_parts.part_1')
_part_1 = _importlib.import_module('folovo.slide_plan_parts.part_2')
_part_2 = _importlib.import_module('folovo.slide_plan_parts.part_3')
def _bind_local(value,g):
    if not isinstance(value,_types.FunctionType): return value
    fn=_types.FunctionType(value.__code__,g,value.__name__,value.__defaults__,value.__closure__)
    fn.__kwdefaults__=value.__kwdefaults__;fn.__annotations__=dict(getattr(value,'__annotations__',{}));fn.__dict__.update(getattr(value,'__dict__',{}))
    return fn
_g=globals()
for _n in ['normalize_tier', 'design_system', '_discover_direction', 'creative_direction', 'document_renderer', 'mytaste_home', '_approved_platform_variant', 'renderer_identity', '_platform_name', '_review_for', '_topic_for', '_preferred_ids', '_rows_from_facts', '_fact_rows', '_metrics_from_rows', '_gap_text', '_outline_steps', '_variant_count']:
    _v=getattr(_part_0,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_0,_n,_v);_g[_n]=_v
for _n in ['build_brief', '_section_pages', '_agenda_page']:
    _v=getattr(_part_1,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_1,_n,_v);_g[_n]=_v
for _n in ['_appendix_page', '_slot_texts', 'audit_brief', '_brief_slide_title', '_brief_visible_text', '_brief_text_chars', '_brief_role', '_brief_spine', '_require_deck_plan', 'plan_from_brief', 'build_review_document', '_apply_measurements']:
    _v=getattr(_part_2,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_2,_n,_v);_g[_n]=_v
del _n, _v
