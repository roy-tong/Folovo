"""WeChat Official Account projection.

WeChat strips external anchors inside the editor, so citations stay visibly
readable as plain-text URLs, the title moves to the editor's title input and
every block carries the inline style the real editor preserves.
"""
from __future__ import annotations

import re
from html import escape
from typing import List

from ..document_ir import Block, CompiledDocument, is_http_url

WECHAT_INLINE_STYLES = {
    "h2": "font-size:21px;line-height:1.45;margin:34px 0 14px;color:#205747;font-weight:700",
    "h3": "font-size:18px;line-height:1.45;margin:26px 0 12px;color:#205747;font-weight:700",
    "p": "margin:0 0 18px",
    "a": "color:#176b57;text-decoration:underline",
    "strong": "font-weight:700;color:#17251d",
    "ul": "margin:0 0 18px;padding-left:22px",
    "ol": "margin:0 0 18px;padding-left:22px",
    "li": "margin:0 0 8px",
    "blockquote": "margin:22px 0;padding:8px 18px;border-left:3px solid #36735f;color:#405e55",
    "code": "font-family:Menlo,Consolas,monospace;font-size:14px;background:#eef4f0;padding:2px 5px;border-radius:3px",
    "pre": "margin:18px 0;padding:12px 14px;background:#eef4f0;border-radius:4px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px",
    "hr": "border:none;border-top:1px solid #cfdbd7;margin:28px 0",
    "img": "max-width:100%;height:auto",
    "table": "border-collapse:collapse;width:100%;font-size:14px;table-layout:fixed;margin:18px 0",
    "th": "padding:6px;border:1px solid #cfdbd7;background:#eef4f0",
    "td": "padding:6px;border:1px solid #cfdbd7",
}


def _source_lines(document: CompiledDocument) -> List[str]:
    body: List[str] = []
    if not document.sources:
        return body
    body.append('<h2 style="font-size:20px;margin:32px 0 12px;color:#205747;font-weight:700">参考来源</h2>')
    for eid, row in document.sources.items():
        url = row["url"]
        label = escape(row["title"] or eid)
        if is_http_url(url):
            # WeChat strips non-mp.weixin.qq.com anchor links; keep the URL visibly readable.
            text = f"[{escape(eid)}] {label}：{escape(url)}" if row["title"] else f"[{escape(eid)}] {escape(url)}"
        else:
            text = f"[{escape(eid)}] {label}"
        body.append(f'<p style="font-size:14px;line-height:1.7;margin:0 0 8px;color:#405e55">{text}</p>')
    return body


def render_wechat(document: CompiledDocument) -> str:
    body: List[str] = []
    for index, block in enumerate(document.blocks):
        if index == 0 and block.kind == "h1":
            # The editor has a separate title input; body HTML must not repeat it.
            continue
        html = block.markup
        for tag, style in WECHAT_INLINE_STYLES.items():
            html = re.sub(f"<{tag}(?=[ >])", f'<{tag} style="{style}"', html)
        body.append(f'<section id="{block.key}">{html}</section>')
    body.extend(_source_lines(document))
    content = "\n".join(body)
    return (
        '<section style="font-size:16px;line-height:1.85;color:#20332c;'
        'overflow-wrap:anywhere;padding:0 8px">' + content + "</section>"
    )
