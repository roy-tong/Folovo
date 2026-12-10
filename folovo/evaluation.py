"""Compatibility facade over ``ovo_eval.blind_review`` (migrated in T1-1).

Canonical blind-evaluation implementation lives in ``ovo-lab/ovo_eval/blind_review.py``
so research evaluation infrastructure stays out of the Folovo product core while
existing Folovo CLI/MCP surfaces and ``folovo.*`` artifact schemas remain intact.
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from pathlib import Path

RUN_SCHEMA = "folovo.evaluation-run/1"
PACKET_SCHEMA = "folovo.review-packet/1"
MAPPING_SCHEMA = "folovo.evaluation-mapping/1"
REVIEW_SCHEMA = "folovo.review-submission/1"
REVEAL_SCHEMA = "folovo.evaluation-reveal/1"
REPORT_SCHEMA = "folovo.evaluation-report/1"
ADOPTION_SCHEMA = "folovo.adoption-record/1"
PUBLICATION_OBSERVATION_SCHEMA = "folovo.publication-observation/1"

_SCHEMA_OVERRIDES = {
    "RUN_SCHEMA": RUN_SCHEMA,
    "PACKET_SCHEMA": PACKET_SCHEMA,
    "MAPPING_SCHEMA": MAPPING_SCHEMA,
    "REVIEW_SCHEMA": REVIEW_SCHEMA,
    "REVEAL_SCHEMA": REVEAL_SCHEMA,
    "REPORT_SCHEMA": REPORT_SCHEMA,
    "ADOPTION_SCHEMA": ADOPTION_SCHEMA,
    "PUBLICATION_OBSERVATION_SCHEMA": PUBLICATION_OBSERVATION_SCHEMA,
}


def _find_blind_review_path() -> Path:
    spec = importlib.util.find_spec("ovo_eval.blind_review")
    if spec and spec.origin:
        return Path(spec.origin)
    env = os.environ.get("OVO_LAB_HOME")
    candidates = [Path(env).expanduser()] if env else []
    for parent in Path(__file__).resolve().parents:
        candidates.append(parent / "ovo-lab")
    for root in candidates:
        target = root / "ovo_eval" / "blind_review.py"
        if target.is_file():
            return target
    raise ImportError("folovo.evaluation requires ovo-lab (ovo_eval.blind_review)")


def _load_backend():
    path = _find_blind_review_path()
    spec = importlib.util.spec_from_file_location("_folovo_blind_review_backend", str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load blind_review backend from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    for key, value in _SCHEMA_OVERRIDES.items():
        setattr(module, key, value)
    return module


def __getattr__(name):
    """Load the shared blind-review backend on first use, never at import time."""
    if name.startswith("__"):
        raise AttributeError(name)
    value = getattr(_load_backend(), name)
    globals()[name] = value
    return value
