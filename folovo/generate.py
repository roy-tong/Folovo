from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional

from . import editorial_policy, knowledge, models, projects, research, routing, store

BUSINESS_RULES = editorial_policy.FALLBACK_PROMPT_BLOCK

from . import telemetry as _telemetry
from .normalize import clean_text, iso, now_utc
from .platforms import adapt_fallback, fit, load_profiles, title_of
from .projects import (
    load_project,
    read_json,
    read_jsonl,
    save_project,
    write_json,
    write_jsonl,
)

import types as _types
import importlib as _importlib
from dataclasses import MISSING as _LAZY_DEFAULT
_part_0 = _importlib.import_module('folovo.generate_parts.part_1')
_part_1 = _importlib.import_module('folovo.generate_parts.part_2')
_part_2 = _importlib.import_module('folovo.generate_parts.part_3')
def _bind_local(value,g):
    if not isinstance(value,_types.FunctionType): return value
    fn=_types.FunctionType(value.__code__,g,value.__name__,value.__defaults__,value.__closure__)
    fn.__kwdefaults__=value.__kwdefaults__;fn.__annotations__=dict(getattr(value,'__annotations__',{}));fn.__dict__.update(getattr(value,'__dict__',{}))
    return fn
_g=globals()
for _n in ['load_context', '_stamp', '_evidence_map', '_topic_score', '_fallback_topics', '_model_topics', 'generate_topics', 'select_topic', '_fallback_outline', '_model_outline', 'generate_outline', 'confirm_outline']:
    _v=getattr(_part_0,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_0,_n,_v);_g[_n]=_v
for _n in ['_sentence_ledger', '_fallback_draft', '_writing_engine', '_model_draft', '_model_platform', 'generate_draft', 'prompt_pack']:
    _v=getattr(_part_1,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_1,_n,_v);_g[_n]=_v
for _n in ['_apply_response', '_response_writing_engine', 'apply_response']:
    _v=getattr(_part_2,_n,None)
    if _v is not None:
        _v=_bind_local(_v,_g);setattr(_part_2,_n,_v);_g[_n]=_v
del _n, _v
