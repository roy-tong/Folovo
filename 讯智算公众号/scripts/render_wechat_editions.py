#!/usr/bin/env python3
"""Render the nine articles as WeChat-ready HTML and browser previews.

Usage: python3 scripts/render_wechat_editions.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEEK = ROOT / "week-2026-W51"
WEEK_LABEL = "2026-W51"
FOLOVO = Path("/Users/roytong/Documents/ai/01-商业项目/ovo family/Folovo")
sys.path.insert(0, str(FOLOVO))

from folovo.document_ir import CompiledDocument, COMPILED_DOCUMENT_SCHEMA, compile_blocks  # noqa: E402
from folovo.renderers.wechat import render_wechat  # noqa: E402

ARTICLES = [
    ("01-a1", "01", "01-A1-主条-融资近5亿只卖50台.md"),
    ("02-a2", "02", "02-A2-子条-AI账单.md"),
    ("03-a3", "03", "03-A3-子条-数字怎么核.md"),
    ("04-b1", "04", "04-B1-主条-GPT63.md"),
    ("05-b2", "05", "05-B2-子条-AI说完成了.md"),
    ("06-b3", "06", "06-B3-子条-伪需求.md"),
    ("07-c1", "07", "07-C1-主条-AI视频1分钟1块钱.md"),
    ("08-c2", "08", "08-C2-子条-全景视频自动剪.md"),
    ("09-c3", "09", "09-C3-子条-开发信为什么没人回.md"),
]

BODY = (
    "font-family:'PingFang SC','Hiragino Sans GB','Noto Sans SC',sans-serif;"
    "font-size:16px;line-height:1.9;color:#181C24;overflow-wrap:anywhere;"
    "padding:0;box-sizing:border-box;max-width:100%;margin:0 auto;letter-spacing:0.01em"
)
H2 = (
    "font-family:'Songti SC','Noto Serif SC','Source Han Serif SC',serif;"
    "font-size:21px;line-height:1.5;margin:38px 0 16px;padding-left:12px;"
    "border-left:3px solid #B91C1C;color:#181C24;font-weight:700"
)
H3 = (
    "font-family:'Songti SC','Noto Serif SC','Source Han Serif SC',serif;"
    "font-size:17px;line-height:1.55;margin:28px 0 10px;color:#1E3A5F;font-weight:700"
)
P = "margin:0 0 20px;letter-spacing:0.01em;text-align:justify;font-size:16px;line-height:1.9;color:#181C24"
LEAD = "margin:0 0 22px;letter-spacing:0.01em;text-align:justify;font-size:17px;line-height:1.9;color:#1E3A5F;font-weight:500"
UL = "margin:0 0 20px;padding-left:22px;list-style-type:disc;list-style-position:outside"
OL = "margin:0 0 20px;padding-left:22px;list-style-type:decimal;list-style-position:outside"
LI = "margin:0 0 10px;display:list-item;font-size:15px;line-height:1.8"
TABLE = "border-collapse:collapse;width:100%;min-width:100%;font-size:14px;line-height:1.6;margin:0 0 22px;border-top:2px solid #B91C1C"
TH = "padding:10px 10px;border:1px solid #D6D3C9;background:#F1E6E3;color:#7A1F1F;font-weight:700;text-align:left"
TD = "padding:10px 10px;border:1px solid #D6D3C9;color:#181C24;vertical-align:top"
HR = "border:none;border-top:1px solid #D6D3C9;margin:30px 0"


def restyle(html: str) -> str:
    html = re.sub(r'^<section style="[^"]*">', f'<section style="{BODY}">', html, count=1)
    for tag, style in [("h2", H2), ("h3", H3), ("ul", UL), ("ol", OL), ("li", LI), ("table", TABLE), ("th", TH), ("td", TD), ("hr", HR)]:
        html = re.sub(rf'<{tag} style="[^"]*"', f'<{tag} style="{style}"', html)
    html = re.sub(r'<p style="[^"]*"', f'<p style="{P}"', html)
    html = re.sub(r'<strong style="[^"]*"', '<strong style="font-weight:700;color:inherit"', html)
    # blockquote was converted to a section by render_wechat
    html = html.replace(
        "margin:22px 0;padding:12px 16px;background:#EAE8E0;border-left:3px solid #B91C1C;color:#525866;border-radius:0 4px 4px 0",
        "margin:24px 0;padding:16px 18px;background:#F1E6E3;border-left:3px solid #B91C1C;color:#1E3A5F;font-size:15px;line-height:1.85",
    )
    return html


def kicker(num: str) -> str:
    return (
        '<section style="font-size:11px;letter-spacing:1.5px;color:#525866;margin:0 0 10px">'
        f"讯智算 · AI 与算力的大事　|　{WEEK_LABEL} / {num}</section>"
        '<section style="height:3px;width:44px;background:#B91C1C;margin:0 0 28px"></section>'
    )


def add_kicker(html: str, num: str) -> str:
    # insert inside the root section, right after its opening tag
    m = re.match(r'(<section style="[^"]*">)', html)
    if not m:
        return kicker(num) + html
    return html[: m.end()] + kicker(num) + html[m.end():]


def add_lead(html: str) -> str:
    return re.sub(r'<p style="[^"]*"', f'<p style="{LEAD}"', html, count=1)


def style_footer(html: str) -> str:
    pattern = r'(<p style="[^"]*"><strong style="[^"]*">两个号</strong></p>)(.*?</ul>)'
    def repl(m):
        return (
            '<section style="margin:34px 0 0;padding:18px 20px;background:#F7F6F2;'
            'border-top:2px solid #B91C1C;border-bottom:1px solid #D6D3C9">'
            + m.group(1) + m.group(2) + "</section>"
        )
    return re.sub(pattern, repl, html, flags=re.S)


def build_preview(body_html: str, article_id: str, title: str) -> str:
    body_html = body_html.replace("{{ELLI_RECENT_LINK}}", '<span style="color:#1E3A5F">elli木头最近一篇</span>')
    cover = f"../visual/covers/{article_id}.png"
    card = f"../visual/cards/{article_id}.png"
    # place the data card before the second h2, else at the end
    positions = [m.start() for m in re.finditer(r"<h2 ", body_html)]
    if len(positions) >= 2:
        insert_at = positions[1]
        body_html = body_html[:insert_at] + f'<img src="{card}" alt="数据卡" style="display:block;width:100%;height:auto;margin:26px 0">' + body_html[insert_at:]
    else:
        body_html += f'<img src="{card}" alt="数据卡" style="display:block;width:100%;height:auto;margin:26px 0">'
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>
html,body{{margin:0;padding:0;background:#EDE9E0;font-family:"PingFang SC",sans-serif;color:#181C24;}}
.frame{{max-width:780px;margin:0 auto;padding:30px 24px 48px;}}
.meta{{font-size:12px;letter-spacing:1.5px;color:#525866;margin:0 0 12px;}}
.cover{{display:block;width:100%;height:auto;margin:0 0 26px;border:1px solid #D6D3C9;}}
.article{{background:#FFFFFF;border:1px solid #D6D3C9;padding:30px 30px 36px;}}
</style></head><body><div class="frame"><div class="meta">讯智算 · {WEEK_LABEL} · 预览</div><img class="cover" src="{cover}" alt="封面"><div class="article">{body_html}</div></div></body></html>"""


def main() -> None:
    (WEEK / "wechat").mkdir(parents=True, exist_ok=True)
    (WEEK / "preview").mkdir(parents=True, exist_ok=True)
    links = []
    for article_id, num, filename in ARTICLES:
        src = WEEK / filename
        text = src.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip()
        body = text.split("## 导语", 1)[1].split("**发布检查**", 1)[0]
        md = f"# {title}\n\n{body}"
        blocks = compile_blocks(md, {})
        doc = CompiledDocument(
            schema=COMPILED_DOCUMENT_SCHEMA,
            project_id=article_id,
            draft_id="D1",
            platform="wechat",
            title=title,
            markdown=md,
            content_sha256="",
            review_id="",
            approval={},
            source_task_id="",
            blocks=blocks,
            sources={},
            metrics=[],
            citations=[],
            links=[],
            tables=[],
            media=[],
        )
        html = render_wechat(doc, theme="research-intelligence")
        html = restyle(html)
        html = add_kicker(html, num)
        html = add_lead(html)
        html = style_footer(html)
        paste_html = html.replace("{{ELLI_RECENT_LINK}}", '<span style="color:#B91C1C;border-bottom:1px dashed #B91C1C">【发布前替换：elli木头最近一篇】</span>')
        (WEEK / "wechat" / f"{article_id}.html").write_text(paste_html, encoding="utf-8")
        (WEEK / "preview" / f"{article_id}.html").write_text(build_preview(html, article_id, title), encoding="utf-8")
        links.append((article_id, title))
        print("rendered", article_id)

    index = "<!doctype html><html><head><meta charset='utf-8'><style>body{font-family:'PingFang SC',sans-serif;background:#EDE9E0;padding:40px;color:#181C24}h1{font-family:'Songti SC',serif}a{display:block;margin:10px 0;color:#1E3A5F}</style></head><body><h1>讯智算 · 2026-W51 预览</h1>"
    for article_id, title in links:
        index += f"<a href='{article_id}.html'>{article_id} · {title}</a>"
    index += "</body></html>"
    (WEEK / "preview" / "index.html").write_text(index, encoding="utf-8")
    print("rendered preview index")


if __name__ == "__main__":
    main()
