"""Blog projection: clean semantic HTML plus an external stylesheet."""
from __future__ import annotations

from html import escape
from typing import List

from ..document_ir import CompiledDocument, is_http_url

BLOG_CSS = """
body{margin:0;color:#182d26;font:18px/1.85 system-ui,sans-serif;background:#fafbf9}
main{max-width:40em;margin:auto;padding:clamp(20px,6vw,80px) 6%;overflow-wrap:anywhere}
h1,h2,h3{line-height:1.35;text-wrap:balance}h1{font-size:clamp(30px,5vw,48px)}
h2{margin-top:2em}nav{padding:18px 0;border-block:1px solid #cbd8d0}
nav a{display:block}a{color:#176b57}img{max-width:100%;height:auto}
blockquote{margin:1em 0;border-left:3px solid #36735f;padding-left:1em}
pre,table{display:block;overflow:auto}table{border-collapse:collapse}
th,td{padding:8px 12px;border:1px solid #cfdbd7}th{background:#eef4f0}
.sources{margin-top:2.5em;padding-top:1em;border-top:1px solid #cbd8d0}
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


def render_blog(document: CompiledDocument) -> str:
    toc = [
        f'<a href="#{block.key}">{escape(block.text)}</a>'
        for block in document.blocks if block.kind == "h2"
    ]
    body = "\n".join(
        f'<section id="{block.key}">{block.markup}</section>' for block in document.blocks
    )
    sources = _sources_section(document)
    if sources:
        body = body + "\n" + sources
    nav = '<nav aria-label="目录">' + "".join(toc) + "</nav>" if len(toc) > 1 else ""
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(document.title)}</title>
<style>{BLOG_CSS.strip()}</style><body><main>{nav}<article>{body}</article></main></body></html>"""
