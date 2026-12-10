"""Thin renderers that project the canonical document IR into each medium.

Every renderer takes one :class:`folovo.document_ir.CompiledDocument`; none of
them re-parse Markdown, re-check approval or invent facts.
"""
from __future__ import annotations

from . import artifact, blog, md, slides, wechat
from .pptx import render_powerpoint

__all__ = ["artifact", "blog", "md", "slides", "wechat", "render_powerpoint"]
