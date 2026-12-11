"""Compatibility shim: edition page planning and rendering moved to ``folovo.renderers``.

Kept for one release so external callers and tests can import ``plan_pages``
from ``folovo.edition_slides``; the canonical implementation lives in
``folovo/renderers/slides.py`` and projects the shared document IR.
"""
from __future__ import annotations

from .document_ir import Block
from .renderers.slides import (
    Box,
    _build_review_document,
    _html_box,
    _join_wrapped_slice,
    _render_builtin_slides,
    _wrap,
    plan_deck_from_document,
    plan_pages,
    render_slides,
)

__all__ = [
    "Block",
    "Box",
    "_build_review_document",
    "_html_box",
    "_join_wrapped_slice",
    "_render_builtin_slides",
    "_wrap",
    "plan_deck_from_document",
    "plan_pages",
    "render_slides",
]
