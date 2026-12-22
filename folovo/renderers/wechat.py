"""WeChat Official Account (mp.weixin.qq.com) production frontend renderer.

Theme-aware projection of the shared document IR. Editor compatibility
transforms (list markers, quote/section, table/code width exemptions, local
image decoding, SVG wrapper and the multi-image grid) live in
:mod:`folovo.wechat_compat` so they can be reused and audited independently.
"""
from __future__ import annotations

import re
from html import escape
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from .. import design, knowledge
from ..document_ir import CompiledDocument, is_http_url
from ..wechat_compat import (
    enhance_svg,
    fix_code_blocks,
    group_image_sections,
    inline_local_image,
    replace_blockquotes,
    wrap_tables,
)

_ANCHOR_RE = re.compile(r'<a\b[^>]*\bhref=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)
_IMG_P_RE = re.compile(r"<p\b[^>]*>\s*(<img\b[^>]*>)\s*</p>", re.I)
_ATTR_SRC_RE = re.compile(r'\bsrc=["\']([^"\']+)["\']', re.I)
_ATTR_ALT_RE = re.compile(r'\balt=["\']([^"\']*)["\']', re.I)


def _hex_to_rgb(hex_color: str) -> Optional[tuple]:
    raw = str(hex_color or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        return None
    try:
        return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def _rel_luminance(rgb: tuple) -> float:
    def _lin(ch: int) -> float:
        s = ch / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _ensure_light_canvas_accent(hex_color: str, min_ratio: float = 4.5) -> str:
    """Guarantee WCAG AA contrast (>= 4.5:1) against WeChat's white canvas."""
    rgb = _hex_to_rgb(hex_color)
    if rgb is None:
        return "#1F5F63"
    ratio = 1.05 / (_rel_luminance(rgb) + 0.05)
    if ratio >= min_ratio:
        return hex_color
    r, g, b = rgb
    for step in range(1, 20):
        scale = max(0.15, 1.0 - step * 0.05)
        cand = (int(r * scale), int(g * scale), int(b * scale))
        if (1.05 / (_rel_luminance(cand) + 0.05)) >= min_ratio:
            return "#{:02X}{:02X}{:02X}".format(*cand)
    return "#1F5F63"


def _wechat_palette(theme: str = "") -> Dict[str, str]:
    """Resolve concrete hex colors safe for WeChat's white/light reading canvas."""
    chosen = design.normalize_theme(theme) or "cloud-teal"
    ds = knowledge._load("design_systems")
    if ds is not None:
        spec = ds.get_theme(chosen)
        c = spec["colors"]
        if spec.get("polarity") == "dark":
            # Keep the dark theme's signature hue while guaranteeing >=4.5:1 contrast on white.
            return {
                "ink": "#1C2128",
                "muted": "#5A6573",
                "accent": _ensure_light_canvas_accent(c["accent"]),
                "surface": "#F6F7F9",
                "line": "#DCE1E8",
                "code_bg": "#F1F3F6",
            }
        return {
            "ink": c["ink"],
            "muted": c["muted"],
            "accent": _ensure_light_canvas_accent(c["accent"]),
            "surface": c["surface_2"],
            "line": c["line"],
            "code_bg": c["surface_2"],
        }
    return {
        "ink": "#182428",
        "muted": "#526268",
        "accent": "#1F5F63",
        "surface": "#F4F6F5",
        "line": "#D4DCD9",
        "code_bg": "#EEF3F1",
    }


def _inline_styles(p: Dict[str, str]) -> Dict[str, str]:
    return {
        "h2": (
            f"font-size:20px;line-height:1.45;margin:34px 0 14px;padding-left:12px;"
            f"border-left:4px solid {p['accent']};color:{p['ink']};font-weight:700"
        ),
        "h3": f"font-size:17px;line-height:1.45;margin:26px 0 10px;color:{p['accent']};font-weight:700",
        "p": "margin:0 0 18px;letter-spacing:0.02em;text-align:justify",
        "strong": "font-weight:700;color:inherit",
        "ul": "margin:0 0 18px;padding-left:25px;list-style-type:disc;list-style-position:outside",
        "ol": "margin:0 0 18px;padding-left:25px;list-style-type:decimal;list-style-position:outside",
        "li": "margin:0 0 8px;display:list-item",
        "blockquote": (
            f"margin:22px 0;padding:12px 16px;background:{p['surface']};"
            f"border-left:3px solid {p['accent']};color:{p['muted']};border-radius:0 4px 4px 0"
        ),
        "code": (
            f"font-family:Menlo,Consolas,monospace;font-size:13.5px;background:{p['code_bg']};"
            f"color:{p['ink']};padding:2px 6px;border-radius:3px;"
            "text-align:left;letter-spacing:0;word-spacing:0"
        ),
        "pre": (
            f"margin:18px 0;padding:14px 16px;background:{p['code_bg']};border:1px solid {p['line']};"
            f"border-radius:6px;white-space:pre-wrap;overflow-wrap:anywhere;overflow-x:auto;"
            f"text-align:left;font-family:Menlo,Consolas,monospace;font-size:13px;line-height:1.6"
        ),
        "hr": f"border:none;border-top:1px solid {p['line']};margin:28px 0",
        "img": (
            "display:block;width:100%;max-width:100%;height:auto;border-radius:6px;"
            "margin:0 auto;box-sizing:border-box"
        ),
        "table": (
            f"border-collapse:collapse;width:100%;min-width:100%;font-size:14px;"
            f"line-height:1.55;margin:0"
        ),
        "th": (
            f"padding:8px 10px;border:1px solid {p['line']};background:{p['surface']};"
            f"color:{p['ink']};font-weight:700;text-align:left;white-space:nowrap"
        ),
        "td": (
            f"padding:8px 10px;border:1px solid {p['line']};color:{p['ink']};"
            "vertical-align:top;word-break:keep-all"
        ),
    }


def _rewrite_external_links(html: str, p: Dict[str, str], footnotes: List[Tuple[str, str]]) -> str:
    """Replace non-WeChat <a href> anchors with clean text + footnote index."""
    def repl(match: re.Match) -> str:
        href = match.group(1).strip()
        label = match.group(2)
        host = (urlsplit(href).hostname or "").lower()
        if host == "mp.weixin.qq.com":
            return f'<a href="{escape(href)}" style="color:{p["accent"]};text-decoration:underline">{label}</a>'
        if is_http_url(href):
            idx = next((i for i, (_, u) in enumerate(footnotes, 1) if u == href), None)
            if idx is None:
                footnotes.append((re.sub(r"<[^>]+>", "", label).strip() or href, href))
                idx = len(footnotes)
            return (
                f'<span style="color:{p["accent"]};border-bottom:1px dashed {p["accent"]}">{label}</span>'
                f'<sup style="color:{p["muted"]};font-size:11px;margin-left:2px">[{idx}]</sup>'
            )
        return label

    return _ANCHOR_RE.sub(repl, html)


def _enhance_images(html: str, p: Dict[str, str], embed_local: bool) -> str:
    def render_figure(tag: str) -> str:
        src_m = _ATTR_SRC_RE.search(tag)
        alt_m = _ATTR_ALT_RE.search(tag)
        src = src_m.group(1) if src_m else ""
        alt = alt_m.group(1).strip() if alt_m else ""
        if embed_local and src:
            inlined = inline_local_image(src)
            if inlined != src:
                tag = _ATTR_SRC_RE.sub(f'src="{inlined}"', tag, count=1)
        caption = (
            f'<figcaption style="margin-top:8px;font-size:13px;line-height:1.5;'
            f'color:{p["muted"]};text-align:center">{escape(alt)}</figcaption>'
            if alt else ""
        )
        return f'<figure style="margin:20px 0;padding:0;text-align:center">{tag}{caption}</figure>'

    return _IMG_P_RE.sub(lambda m: render_figure(m.group(1)), html)


def _source_lines(document: CompiledDocument, p: Dict[str, str], footnotes: List[Tuple[str, str]]) -> List[str]:
    if not document.sources and not footnotes:
        return []
    body: List[str] = [
        f'<section style="margin-top:32px;padding:16px 18px;background:{p["surface"]};'
        f'border-radius:6px;border:1px solid {p["line"]}">'
        f'<h2 style="font-size:16px;margin:0 0 12px;color:{p["accent"]};font-weight:700">参考来源</h2>'
    ]
    for eid, row in document.sources.items():
        url = row["url"]
        label = escape(row["title"] or eid)
        text = f"[{escape(eid)}] {label}：{escape(url)}" if row["title"] and url else (
            f"[{escape(eid)}] {escape(url or label)}"
        )
        body.append(f'<p style="font-size:13.5px;line-height:1.65;margin:0 0 8px;color:{p["muted"]};word-break:break-all">{text}</p>')
    for idx, (label, url) in enumerate(footnotes, 1):
        body.append(
            f'<p style="font-size:13.5px;line-height:1.65;margin:0 0 8px;color:{p["muted"]};word-break:break-all">'
            f"[{idx}] {escape(label)}：{escape(url)}</p>"
        )
    body.append("</section>")
    return body


def render_wechat(document: CompiledDocument, *, theme: str = "", embed_local_images: bool = True) -> str:
    palette = _wechat_palette(theme)
    styles = _inline_styles(palette)
    footnotes: List[Tuple[str, str]] = []
    body: List[str] = []
    for index, block in enumerate(document.blocks):
        if index == 0 and block.kind == "h1":
            # WeChat has a separate title input; body HTML must not repeat <h1>.
            continue
        html = _rewrite_external_links(block.markup, palette, footnotes)
        for tag, style in styles.items():
            html = re.sub(f"<{tag}(?=[ >])", f'<{tag} style="{style}"', html)
        html = replace_blockquotes(html)
        html = _enhance_images(html, palette, embed_local_images)
        html = wrap_tables(html)
        html = fix_code_blocks(html)
        if "<svg" in html.lower():
            html = enhance_svg(html)
        body.append(f'<section id="{block.key}">{html}</section>')
    body.extend(_source_lines(document, palette, footnotes))
    content = group_image_sections("\n".join(body))
    return (
        f'<section style="font-family:-apple-system,BlinkMacSystemFont,\'PingFang SC\',\'Hiragino Sans GB\',sans-serif;'
        f'font-size:16px;line-height:1.85;color:{palette["ink"]};'
        f'overflow-wrap:anywhere;padding:0 6px;box-sizing:border-box;max-width:100%;margin:0 auto">'
        + content + "</section>"
    )


# Private aliases kept for callers that patched the renderer internals.
_maybe_inline_local_image = inline_local_image
_wrap_tables = wrap_tables
_replace_blockquotes = replace_blockquotes
_enhance_svg = enhance_svg
_group_image_sections = group_image_sections
_fix_code_blocks = fix_code_blocks
