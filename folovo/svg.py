"""WeChat-safe SVG block sanitizing.

WeChat articles keep inline SVG and SMIL/CSS animation, but the editor strips
scripts, event handlers and ``javascript:`` URLs. This module keeps the visual
and motion attributes (``viewBox``, ``animate``, ``animateTransform``, …) and
removes only executable content. It is intentionally regex-based so the core
stays standard-library-only and camelCase SVG attributes are not lowercased by
an HTML parser.
"""
from __future__ import annotations

import re

_DANGEROUS_BLOCK = re.compile(
    r"<(script|iframe|object|embed|audio|video)\b[^>]*>.*?</\1\s*>",
    re.I | re.S,
)
_DANGEROUS_SELF = re.compile(
    r"<(script|iframe|object|embed|audio|video)\b[^>]*?/?>",
    re.I,
)
_EVENT_ATTR = re.compile(
    r"\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)",
    re.I,
)
_JS_URL = re.compile(
    r"\s(?:href|xlink:href|src)\s*=\s*(?:\"\s*javascript:[^\"]*\"|'\s*javascript:[^']*')",
    re.I,
)
_FORM_ACTION = re.compile(r"\s(?:formaction|action)\s*=\s*(?:\"[^\"]*\"|'[^']*')", re.I)


def sanitize_svg(source: str) -> str:
    """Return an inline SVG fragment safe to paste into the WeChat editor."""
    svg = str(source or "").strip()
    if not svg:
        raise ValueError("SVG 块为空")
    if "<svg" not in svg.lower():
        raise ValueError("SVG 块缺少 <svg> 根元素")
    svg = _DANGEROUS_BLOCK.sub("", svg)
    svg = _DANGEROUS_SELF.sub("", svg)
    svg = _EVENT_ATTR.sub("", svg)
    svg = _JS_URL.sub("", svg)
    svg = _FORM_ACTION.sub("", svg)

    opening = svg.split(">", 1)[0]
    if "xmlns=" not in opening:
        svg = svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    if "preserveAspectRatio=" not in opening:
        svg = svg.replace("<svg", '<svg preserveAspectRatio="xMidYMid meet"', 1)
    return svg
