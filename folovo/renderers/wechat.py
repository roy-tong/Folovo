"""WeChat Official Account (mp.weixin.qq.com) production frontend renderer.

Handles real WeChat editor constraints automatically:
- 100% concrete inline hex styles (no <style>, no var(--*), no CSS grid, no position:fixed);
- Dark themes automatically adapt their accent onto WeChat's light reading canvas
  so pasted text is never invisible white-on-white;
- External <a href> links outside mp.weixin.qq.com are converted to footnote
  references with plain-text URLs listed at the bottom;
- Images become responsive full-width <figure> cards with centered captions;
- Tables sit inside horizontal-scroll <section> wrappers for 375px phone screens.
"""
from __future__ import annotations

import base64
import mimetypes
import re
from html import escape
from pathlib import Path
from typing import Dict, List, Tuple
from urllib.parse import urlsplit

from .. import design, knowledge
from ..document_ir import CompiledDocument, is_http_url

_ANCHOR_RE = re.compile(r'<a\b[^>]*\bhref=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)
_IMG_P_RE = re.compile(r"<p\b[^>]*>\s*(<img\b[^>]*>)\s*</p>", re.I)
_IMG_TAG_RE = re.compile(r"<img\b([^>]*)>", re.I)
_ATTR_SRC_RE = re.compile(r'\bsrc=["\']([^"\']+)["\']', re.I)
_ATTR_ALT_RE = re.compile(r'\balt=["\']([^"\']*)["\']', re.I)


def _wechat_palette(theme: str = "") -> Dict[str, str]:
    """Resolve concrete hex colors safe for WeChat's white/light reading canvas."""
    chosen = design.normalize_theme(theme) or "cloud-teal"
    ds = knowledge._load("design_systems")
    if ds is not None:
        spec = ds.get_theme(chosen)
        c = spec["colors"]
        if spec.get("polarity") == "dark":
            # Keep the dark theme's signature accent but enforce dark ink on WeChat light canvas.
            accent = c["accent"]
            return {
                "ink": "#1C2128",
                "muted": "#5A6573",
                "accent": "#1F5F63" if accent.upper() in ("#E2B778", "#5EEAD4", "#2DD4BF") else accent,
                "surface": "#F6F7F9",
                "line": "#DCE1E8",
                "code_bg": "#F1F3F6",
            }
        return {
            "ink": c["ink"],
            "muted": c["muted"],
            "accent": c["accent"],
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
        "p": "margin:0 0 18px;letter-spacing:0.02em",
        "strong": f"font-weight:700;color:{p['ink']}",
        "ul": "margin:0 0 18px;padding-left:22px",
        "ol": "margin:0 0 18px;padding-left:22px",
        "li": "margin:0 0 8px",
        "blockquote": (
            f"margin:22px 0;padding:12px 16px;background:{p['surface']};"
            f"border-left:3px solid {p['accent']};color:{p['muted']};border-radius:0 4px 4px 0"
        ),
        "code": (
            f"font-family:Menlo,Consolas,monospace;font-size:13.5px;background:{p['code_bg']};"
            f"color:{p['ink']};padding:2px 6px;border-radius:3px"
        ),
        "pre": (
            f"margin:18px 0;padding:14px 16px;background:{p['code_bg']};border:1px solid {p['line']};"
            f"border-radius:6px;white-space:pre-wrap;overflow-wrap:anywhere;overflow-x:auto;"
            f"font-family:Menlo,Consolas,monospace;font-size:13px;line-height:1.6"
        ),
        "hr": f"border:none;border-top:1px solid {p['line']};margin:28px 0",
        "img": "display:block;width:100%;max-width:100%;height:auto;border-radius:6px;margin:0 auto",
        "table": (
            f"border-collapse:collapse;width:100%;min-width:320px;font-size:14px;"
            f"line-height:1.55;margin:0"
        ),
        "th": (
            f"padding:8px 10px;border:1px solid {p['line']};background:{p['surface']};"
            f"color:{p['ink']};font-weight:700;text-align:left;white-space:nowrap"
        ),
        "td": f"padding:8px 10px;border:1px solid {p['line']};color:{p['ink']};vertical-align:top",
    }


def _maybe_inline_local_image(src: str) -> str:
    raw = str(src or "").strip()
    if not raw or raw.lower().startswith(("http://", "https://", "data:")):
        return raw
    candidate = Path(raw).expanduser()
    if candidate.is_file() and candidate.stat().st_size <= 3_000_000:
        mime, _ = mimetypes.guess_type(str(candidate))
        if mime and mime.startswith("image/"):
            b64 = base64.b64encode(candidate.read_bytes()).decode("ascii")
            return f"data:{mime};base64,{b64}"
    return raw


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
            inlined = _maybe_inline_local_image(src)
            if inlined != src:
                tag = _ATTR_SRC_RE.sub(f'src="{inlined}"', tag, count=1)
        caption = (
            f'<figcaption style="margin-top:8px;font-size:13px;line-height:1.5;'
            f'color:{p["muted"]};text-align:center">{escape(alt)}</figcaption>'
            if alt else ""
        )
        return f'<figure style="margin:20px 0;padding:0;text-align:center">{tag}{caption}</figure>'

    return _IMG_P_RE.sub(lambda m: render_figure(m.group(1)), html)


def _wrap_tables(html: str) -> str:
    if "<table" not in html:
        return html
    html = re.sub(
        r"(<table\b[^>]*>.*?</table>)",
        r'<section style="overflow-x:auto;-webkit-overflow-scrolling:touch;margin:18px 0">\1</section>',
        html,
        flags=re.I | re.S,
    )
    return html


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
        html = _enhance_images(html, palette, embed_local_images)
        html = _wrap_tables(html)
        body.append(f'<section id="{block.key}">{html}</section>')
    body.extend(_source_lines(document, palette, footnotes))
    content = "\n".join(body)
    return (
        f'<section style="font-family:-apple-system,BlinkMacSystemFont,\'PingFang SC\',\'Hiragino Sans GB\',sans-serif;'
        f'font-size:16px;line-height:1.85;color:{palette["ink"]};'
        f'overflow-wrap:anywhere;padding:0 6px">' + content + "</section>"
    )
