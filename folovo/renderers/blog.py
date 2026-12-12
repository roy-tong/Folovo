"""Blog & report HTML projection powered by the shared OVO design systems.

Produces a publication-grade, responsive, print-ready standalone HTML document
with an editorial masthead, sticky desktop table of contents, clean tabular
data styling, and an optional live theme switcher across all 12 curated
cross-domain palettes (hidden on print).
"""
from __future__ import annotations

import base64
import mimetypes
import re
from html import escape
from pathlib import Path
from typing import List
from urllib.parse import unquote

from .. import design, knowledge
from ..document_ir import CompiledDocument, is_http_url

_IMG_P_RE = re.compile(r"<p>\s*(<img\b[^>]*>)\s*</p>", re.I)
_ATTR_SRC_RE = re.compile(r'\bsrc=["\']([^"\']+)["\']', re.I)
_ATTR_ALT_RE = re.compile(r'\balt=["\']([^"\']*)["\']', re.I)


def _inline_local_image(src: str) -> str:
    raw = str(src or "").strip()
    if not raw or raw.lower().startswith(("http://", "https://", "data:")):
        return raw
    # markdown-it percent-encodes non-ASCII paths; decode before touching the filesystem.
    decoded = unquote(raw)
    if decoded.lower().startswith("file://"):
        decoded = decoded[7:]
    candidate = Path(decoded).expanduser()
    if candidate.is_file() and candidate.stat().st_size <= 4_000_000:
        mime, _ = mimetypes.guess_type(str(candidate))
        if mime and mime.startswith("image/"):
            return f"data:{mime};base64," + base64.b64encode(candidate.read_bytes()).decode("ascii")
    return raw


def _enhance_article_markup(markup: str, embed_local_images: bool) -> str:
    def fig_repl(match: re.Match) -> str:
        tag = match.group(1)
        src_m = _ATTR_SRC_RE.search(tag)
        alt_m = _ATTR_ALT_RE.search(tag)
        alt = alt_m.group(1).strip() if alt_m else ""
        if embed_local_images and src_m:
            inlined = _inline_local_image(src_m.group(1))
            if inlined != src_m.group(1):
                tag = _ATTR_SRC_RE.sub(f'src="{inlined}"', tag, count=1)
        if "loading=" not in tag:
            tag = tag[:-1] + ' loading="lazy" decoding="async">'
        cap = f"<figcaption>{escape(alt)}</figcaption>" if alt else ""
        return f'<figure class="ov-figure">{tag}{cap}</figure>'

    out = _IMG_P_RE.sub(fig_repl, markup)
    if "<table" in out:
        out = re.sub(r"(<table\b[^>]*>.*?</table>)", r'<div class="ov-table-wrap">\1</div>', out, flags=re.I | re.S)
    return out

FALLBACK_CSS = """
body{margin:0;color:#152326;font:18px/1.82 system-ui,sans-serif;background:#f0eee9}
.ov-shell{max-width:1080px;margin:auto;padding:clamp(24px,5vw,56px) 6% 72px}
.ov-masthead{border-top:4px solid #1f5f63;padding:24px 0 28px;margin-bottom:32px;border-bottom:1px solid #d3d6d0}
.ov-masthead h1{margin:0;font-size:clamp(30px,4.5vw,46px);line-height:1.18;text-wrap:balance}
.ov-toc{padding:16px 18px;background:#faf9f5;border:1px solid #d3d6d0;border-radius:6px;margin-bottom:28px}
.ov-toc a{display:block;padding:4px 0;color:#4c5e61;text-decoration:none}
article{max-width:44em;overflow-wrap:anywhere}article h1{display:none}
article h2{margin-top:2.2em}a{color:#1f5f63}img{max-width:100%;height:auto}
blockquote{margin:1.4em 0;border-left:3px solid #1f5f63;padding:12px 18px;background:#faf9f5}
pre,table{display:block;overflow:auto}table{border-collapse:collapse}
th,td{padding:9px 12px;border:1px solid #d3d6d0}th{background:#e5e2d9}
.sources{margin-top:2.8em;padding:20px;background:#faf9f5;border:1px solid #d3d6d0;border-radius:6px}
.source-item{font-size:14px;line-height:1.7;margin:0 0 8px}
@media(max-width:600px){body{font-size:16px}}
"""


def _sources_section(document: CompiledDocument) -> str:
    if not document.sources:
        return ""
    items: List[str] = ['<section class="sources"><h2>参考来源</h2>']
    for eid, row in document.sources.items():
        url = row["url"]
        label = escape(row["title"] or url or eid)
        if is_http_url(url):
            label = f'<a href="{escape(url)}">{label}</a>'
        items.append(f'<p class="source-item">[{escape(eid)}] {label}</p>')
    items.append("</section>")
    return "\n".join(items)


def _theme_switcher(active_theme: str) -> str:
    ds = knowledge._load("design_systems")
    if ds is None:
        return ""
    options = []
    for item in ds.list_themes():
        sel = " selected" if item["id"] == active_theme else ""
        options.append(f'<option value="{escape(item["id"])}"{sel}>{escape(item["name"])}</option>')
    return (
        '<div class="ov-theme-bar" aria-label="切换配色主题">'
        '<span>THEME</span>'
        '<select id="ov-theme-select">' + "".join(options) + "</select></div>"
        "<script>(function(){var s=document.getElementById('ov-theme-select');"
        "if(s){s.addEventListener('change',function(){document.documentElement.setAttribute('data-theme',s.value);});}})();</script>"
    )


def render_blog(document: CompiledDocument, *, theme: str = "", embed_local_images: bool = True) -> str:
    chosen = design.normalize_theme(theme) or "cloud-teal"
    ds = knowledge._load("design_systems")
    extra_css = (
        ".ov-figure{margin:1.8em 0;padding:12px;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius)}"
        ".ov-figure img{display:block;width:100%;height:auto;border:none;border-radius:calc(var(--radius) * 0.5)}"
        ".ov-figure figcaption{margin-top:10px;font:400 13.5px/1.5 var(--font-mono);color:var(--muted);text-align:center}"
        ".ov-table-wrap{margin:1.6em 0;overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--line);border-radius:var(--radius);background:var(--surface)}"
        ".ov-table-wrap table{display:table;width:100%;margin:0;border:none}"
    )
    if ds is not None:
        spec = ds.get_theme(chosen)
        chosen = spec["id"]
        css = ds.theme_css_bundle(chosen) + "\n" + ds.article_css(chosen) + "\n" + extra_css
        eyebrow = f'{spec["art_style"]} · {spec["domain"]}'
    else:
        spec = {"id": chosen, "name": chosen, "art_style": "Editorial"}
        css = FALLBACK_CSS.strip() + "\n" + extra_css
        eyebrow = "FOLOVO EDITORIAL"

    toc = [
        f'<a href="#{block.key}">{escape(block.text)}</a>'
        for block in document.blocks if block.kind == "h2"
    ]
    body = "\n".join(
        f'<section id="{block.key}">{_enhance_article_markup(block.markup, embed_local_images)}</section>'
        for block in document.blocks
    )
    sources = _sources_section(document)
    if sources:
        body = body + "\n" + sources
    nav = (
        '<nav class="ov-toc" aria-label="目录"><p class="ov-toc-title">目录导航</p>'
        + "".join(toc) + "</nav>"
        if len(toc) > 1 else ""
    )
    layout_cls = "ov-layout ov-layout--with-toc" if nav else "ov-layout"
    meta_items = [
        f"平台：{escape(document.platform or 'editorial')}",
        f"来源：{len(document.sources)} 条",
        f"风格：{escape(spec['name'])}",
    ]
    masthead = (
        '<header class="ov-masthead">'
        f'<div class="ov-eyebrow">{escape(eyebrow)}</div>'
        f'<h1>{escape(document.title)}</h1>'
        '<div class="ov-meta">' + "".join(f"<span>{item}</span>" for item in meta_items) + "</div>"
        "</header>"
    )
    switcher = _theme_switcher(chosen)
    csp_tag = (
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        "img-src 'self' data: https:; style-src 'unsafe-inline' 'self' data:; "
        "script-src 'none'; font-src 'self' data:; connect-src 'none'; "
        "frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'\">"
    )
    try:
        from ovo_content import html_safety as _hs

        css, _ = _hs.sanitize_css(css, allow_external=False)
        script_hashes = []
        s_start = switcher.find("<script>")
        s_end = switcher.find("</script>")
        if s_start >= 0 and s_end > s_start:
            script_hashes.append(_hs.script_csp_hash(switcher[s_start + len("<script>"):s_end]))
        csp_tag = _hs.csp_meta(allow_external=True, script_hashes=script_hashes)
    except ImportError:
        pass
    return (
        f'<!doctype html><html lang="zh-CN" data-theme="{escape(chosen)}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'{csp_tag}'
        f'<title>{escape(document.title)}</title>'
        f'<style>{css}</style></head><body>'
        f'<div class="ov-shell">{masthead}<div class="{layout_cls}">{nav}<article>{body}</article></div></div>'
        f'{switcher}</body></html>'
    )
