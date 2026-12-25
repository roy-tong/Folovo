"""Reusable WeChat Official Account compatibility layer.

The functions here encode the editor constraints verified against the real
mp.weixin.qq.com editor and the open-source formatters (doocs/md, WeMD,
胡胜编辑器, 135 编辑器):

- list markers must be explicit (``list-style-type``) because the editor
  resets native list styles;
- ``<blockquote>`` becomes ``<section>`` so WeChat's own grey bar cannot
  double the theme border;
- tables and ``<pre>`` carry ``data-ignore-width`` (on the node and its
  scroll wrapper) so the structure checker lets them scroll;
- table cells use ``word-break: keep-all``; code blocks reset
  ``text-align`` / ``letter-spacing`` / ``word-spacing``;
- local image paths are URL-decoded before inline embedding, so Chinese
  filenames survive;
- inline SVG is constrained to the reading column and exempted from width
  checks; consecutive standalone images become a 2–3 column grid.

The renderer stays theme-aware; this module only owns the editor
compatibility transforms.
"""
from __future__ import annotations

import base64
import mimetypes
import re
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import unquote

WECHAT_MAX_WIDTH_PX = 677
LOCAL_IMAGE_LIMIT = 3_000_000
GRID_COLUMNS = 3

#: Declarative profile for callers and audits. It is documentation with a
#: machine-readable shape; it does not replace the functions below.
WECHAT_COMPAT_PROFILE: Dict[str, Any] = {
    "max_width_px": WECHAT_MAX_WIDTH_PX,
    "inline_styles_only": True,
    "list_style": "disc/decimal + padding-left",
    "quote": "blockquote -> section",
    "table": "data-ignore-width on table and wrapper; word-break: keep-all",
    "code": "data-ignore-width; reset justify/letter-spacing/word-spacing",
    "image": "unquote local paths; inline <= %d bytes" % LOCAL_IMAGE_LIMIT,
    "svg": "constrain to reading column; keep SMIL attributes",
    "image_grid": "consecutive figures -> %d-column table" % GRID_COLUMNS,
    "smil": "reader may pause/strip SMIL; use GIF/WebP for motion",
}

_ATTR_SRC_RE = re.compile(r'\bsrc=["\']([^"\']+)["\']', re.I)
_FIGURE_SECTION_RE = re.compile(
    r'(?:<section id="[^"]+">\s*<figure\b[^>]*>.*?</figure>\s*</section>\s*){2,}',
    re.I | re.S,
)
_FIGURE_RE = re.compile(r"<figure\b[^>]*>.*?</figure>", re.I | re.S)


def decode_local_image_path(src: str) -> str:
    """Decode a Markdown image path without touching remote or data URIs."""
    raw = str(src or "").strip()
    if not raw or raw.lower().startswith(("http://", "https://", "data:")):
        return raw
    decoded = unquote(raw)
    if decoded.lower().startswith("file://"):
        decoded = decoded[7:]
    return decoded


def inline_local_image(src: str, *, limit: int = LOCAL_IMAGE_LIMIT) -> str:
    """Inline a local image as a data URI, or return the original path."""
    raw = str(src or "").strip()
    if not raw or raw.lower().startswith(("http://", "https://", "data:")):
        return raw
    candidate = Path(decode_local_image_path(raw)).expanduser()
    if candidate.is_file() and candidate.stat().st_size <= limit:
        mime, _ = mimetypes.guess_type(str(candidate))
        if mime and mime.startswith("image/"):
            b64 = base64.b64encode(candidate.read_bytes()).decode("ascii")
            return f"data:{mime};base64,{b64}"
    return raw


def wrap_tables(html: str) -> str:
    """Put every table in a horizontal-scroll section and exempt it from width checks."""
    if "<table" not in html:
        return html

    def wrap(match: re.Match) -> str:
        table = match.group(1)
        if "data-ignore-width" not in table:
            table = re.sub(
                r"<table\b",
                '<table data-ignore-width=""',
                table,
                count=1,
                flags=re.I,
            )
        return (
            '<section data-ignore-width="" style="overflow-x:auto;-webkit-overflow-scrolling:touch;'
            'margin:18px 0;max-width:100%;box-sizing:border-box">'
            + table
            + "</section>"
        )

    return re.sub(r"(<table\b[^>]*>.*?</table>)", wrap, html, flags=re.I | re.S)


def replace_blockquotes(html: str) -> str:
    """WeChat paints its own grey bar on <blockquote>; a <section> keeps the theme bar only."""
    return re.sub(
        r"<blockquote(\b[^>]*)>(.*?)</blockquote>",
        r"<section\1>\2</section>",
        html,
        flags=re.I | re.S,
    )


def enhance_svg(html: str) -> str:
    """Constrain inline SVG to the reading column and prevent fixed-pixel overflow."""
    style = "display:block;width:100%;max-width:100%;height:auto;margin:0 auto"
    has_viewbox = bool(re.search(r'\bviewBox\s*=\s*["\'][^"\']+["\']', html, re.I))

    def normalize_svg(match: re.Match) -> str:
        tag = match.group(0)
        tag_has_vb = bool(re.search(r'\bviewBox\s*=\s*["\'][^"\']+["\']', tag, re.I))
        if tag_has_vb:
            # Strip fixed pixel width/height attributes so WeChat/preview containers
            # scale cleanly via viewBox instead of overflowing 677px/375px columns.
            tag = re.sub(r'\s+(?:width|height)\s*=\s*["\']\s*\d+(?:\.\d+)?(?:px)?\s*["\']', "", tag, flags=re.I)
            if not re.search(r'\bwidth\s*=', tag, re.I):
                tag = tag.replace("<svg", '<svg width="100%"', 1)
        if re.search(r'\bstyle\s*=', tag, re.I):
            return re.sub(
                r'\bstyle\s*=\s*"([^"]*)"',
                lambda m: f'style="{style};{m.group(1)}"',
                tag,
                count=1,
                flags=re.I,
            )
        return tag.replace("<svg", f'<svg style="{style}"', 1)

    html = re.sub(r"<svg\b[^>]*>", normalize_svg, html, flags=re.I)
    overflow_rule = "overflow:hidden" if has_viewbox else "overflow-x:auto"
    return (
        '<section data-ignore-width="" '
        f'style="margin:20px 0;max-width:100%;{overflow_rule};box-sizing:border-box">'
        + html
        + "</section>"
    )


def group_image_sections(content: str) -> str:
    """Group consecutive standalone images into a WeChat-safe 2–3 column grid."""

    def repl(match: re.Match) -> str:
        figures = _FIGURE_RE.findall(match.group(0))
        if len(figures) < 2:
            return match.group(0)
        rows: List[str] = []
        for index in range(0, len(figures), GRID_COLUMNS):
            row = figures[index:index + GRID_COLUMNS]
            width = 100 // len(row)
            cells = "".join(
                '<td style="padding:4px;vertical-align:top;width:%d%%">%s</td>'
                % (width, figure.replace("margin:20px 0", "margin:0"))
                for figure in row
            )
            rows.append(f"<tr>{cells}</tr>")
        return (
            '<section data-ignore-width="" '
            'style="margin:20px 0;max-width:100%;overflow-x:auto;box-sizing:border-box">'
            '<table data-ignore-width="" style="width:100%;table-layout:fixed;border-collapse:collapse;'
            'border:none;background:transparent"><tbody>'
            + "".join(rows)
            + "</tbody></table></section>"
        )

    return _FIGURE_SECTION_RE.sub(repl, content)


def fix_code_blocks(html: str) -> str:
    """Keep code readable under WeChat's justify/letter-spacing and exempt it from width checks."""
    if "<pre" not in html:
        return html

    def fix_pre(match: re.Match) -> str:
        attrs, inner = match.group(1), match.group(2)
        if "data-ignore-width" not in attrs:
            attrs += ' data-ignore-width=""'
        inner = re.sub(
            r"<code\b[^>]*>",
            (
                '<code style="background:none;padding:0;color:inherit;font-family:inherit;'
                'font-size:inherit;text-align:left;letter-spacing:0;word-spacing:0">'
            ),
            inner,
            flags=re.I,
        )
        return f"<pre{attrs}>{inner}</pre>"

    return re.sub(r"<pre\b([^>]*)>(.*?)</pre>", fix_pre, html, flags=re.I | re.S)


__all__ = [
    "WECHAT_MAX_WIDTH_PX",
    "LOCAL_IMAGE_LIMIT",
    "GRID_COLUMNS",
    "WECHAT_COMPAT_PROFILE",
    "decode_local_image_path",
    "inline_local_image",
    "wrap_tables",
    "replace_blockquotes",
    "enhance_svg",
    "group_image_sections",
    "fix_code_blocks",
]
