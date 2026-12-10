"""Lazy proxy delegating to ``ovo_acceptance.adaptive_strategy`` (T2-1).

The shared module is loaded on first use, not at import time: a core Folovo
install must be importable without the sibling ``ovo-lab`` checkout. Calling a
strategy function without the shared layer raises a clear ``ImportError``.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path


def _load_shared():
    try:
        return importlib.import_module("ovo_acceptance.adaptive_strategy")
    except ImportError:
        pass
    candidates = []
    env = os.environ.get("OVO_LAB_HOME")
    if env:
        candidates.append(Path(env).expanduser())
    for parent in Path(__file__).resolve().parents:
        candidates.append(parent / "ovo-lab")
    for root in candidates:
        if (root / "ovo_acceptance" / "adaptive_strategy.py").is_file():
            text = str(root)
            if text not in sys.path:
                sys.path.insert(0, text)
            return importlib.import_module("ovo_acceptance.adaptive_strategy")
    raise ImportError("adaptive_strategy requires ovo-lab (ovo_acceptance.adaptive_strategy)")


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    value = getattr(_load_shared(), name)
    globals()[name] = value
    return value
