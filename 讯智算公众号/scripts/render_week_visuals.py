#!/usr/bin/env python3
"""Render 讯智算 week covers and data cards as PNG via headless Chrome.

Usage: python3 scripts/render_week_visuals.py
"""
from __future__ import annotations

import html
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "week-2026-W51" / "visual"
WEEK_LABEL = "2026-W51"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

ARTICLES = [
    {
        "id": "01-a1",
        "num": "01",
        "cover_big": "5 亿",
        "cover_title": "融资近 5 亿的机器人公司，只卖出 50 台",
        "card_title": "一笔融资，摊到 50 台",
        "rows": [
            ("6000 万欧元", "5 年累计融资", "折合人民币近 5 亿元"),
            ("50 台", "累计销量", "距离 10 万台目标很远"),
            ("1537 万欧元", "2025 年营业亏损", "营收 169 万欧元"),
        ],
        "note": "来源：铅笔道（媒体转述）；亏损单位欧元；发布前尽量补公司公告或法院文件。",
        "takeaway": "平均每卖一台，背后是 120 万欧元融资。",
    },
    {
        "id": "02-a2",
        "num": "02",
        "cover_big": "3 类",
        "cover_title": "AI 账单对不上，先查这几类重试",
        "card_title": "对账的三种结论",
        "rows": [
            ("确认", "记录与账单一致", "有原始事件流，金额能对上"),
            ("差异", "记录与账单不一致", "重试、缓存、溢出，逐项解释"),
            ("待补证", "缺记录，不猜", "缺失本身就是结论"),
        ],
        "note": "示例：一张三列对账表；不是真实账单。",
        "takeaway": "先分结论，再谈节省。",
    },
    {
        "id": "03-a3",
        "num": "03",
        "cover_big": "5 步",
        "cover_title": "AI 稿里的数字，怎么一个个核",
        "card_title": "每个数字，先分三类",
        "rows": [
            ("事实", "有一手来源", "公告、法院文件、财报、论文"),
            ("公司说法", "只有当事方口径", "采访、新闻稿、发布会"),
            ("推断", "由数据算出来", "必须标注计算方式"),
        ],
        "note": "三类混写，读者会把推断当事实。",
        "takeaway": "能把三类分开，稿子就稳了一半。",
    },
    {
        "id": "04-b1",
        "num": "04",
        "cover_big": "24h",
        "cover_title": "GPT-6.3 能看会听，还能连续工作一整天",
        "card_title": "这次更新的三个数字",
        "rows": [
            ("24h", "持续模式", "可独立工作数小时，有时超过一天"),
            ("3x", "订阅用量", "Plus / Pro / Business"),
            ("$8", "每百万输入 token", "标准 API 价格未涨"),
        ],
        "note": "来源：OpenAI 官方；持续模式成本更高，长任务另算。",
        "takeaway": "能连续跑，不等于能放心让它跑。",
    },
    {
        "id": "05-b2",
        "num": "05",
        "cover_big": "5 份",
        "cover_title": "AI 说完成了，怎么知道它真的完成了",
        "card_title": "验收的五种结论",
        "rows": [
            ("通过", "记录齐全，有人签收", "产物与合同对得上"),
            ("失败", "明确不满足", "合同、证据或产物对不上"),
            ("未测", "没测，不算通过", "先补测试，再谈交付"),
            ("无法判定", "证据不足", "保留疑问，不硬下结论"),
            ("过期", "证据失效", "环境或数据变了，重新验"),
        ],
        "note": "五态来自 ovo-lab；实验性，不证明业务结果。",
        "takeaway": "没测，就是没测。",
    },
    {
        "id": "06-b3",
        "num": "06",
        "cover_big": "4 题",
        "cover_title": "怎么判断一个 AI 产品是不是伪需求",
        "card_title": "四个问题，先过一遍",
        "rows": [
            ("替代", "他现在怎么解决", "笨办法、别的产品，还是没想过"),
            ("流程", "愿不愿意改", "砍掉哪笔预算、谁的工作会变"),
            ("反证", "谁明确说不需要", "理由是什么，你能不能复述"),
            ("行为", "付费、复用、推荐", "不看问卷，看动作"),
        ],
        "note": "四题来自 Askovo 的需求验证方法。",
        "takeaway": "用户的行为，比他的评价更值钱。",
    },
    {
        "id": "07-c1",
        "num": "07",
        "cover_big": "¥1/分",
        "cover_title": "AI 视频 1 分钟不到 1 块钱",
        "card_title": "一笔 24 小时直播账",
        "rows": [
            ("0.98 元", "Lite 每分钟", "59 元/小时"),
            ("1411 元", "24 小时 API 费", "按 Lite 刊例价"),
            ("4.2 万元", "30 天连续直播", "不含运营、硬件、客服"),
        ],
        "note": "按刊例价计算；自己部署，8 张 RTX 5090 的硬件与电费另算。",
        "takeaway": "便宜的是生成，不是信任。",
    },
    {
        "id": "08-c2",
        "num": "08",
        "cover_big": "3 步",
        "cover_title": "全景视频怎么自动剪成 1 分钟",
        "card_title": "自动剪辑的三步",
        "rows": [
            ("找片段", "从长素材里筛", "视觉变化、传感器运动、颜色轨迹"),
            ("定视角", "360° 选平面", "每一秒决定朝哪看、跟谁"),
            ("渲染交付", "MP4 / 工程文件", "UEP、Premiere XML、Resolve OTIO"),
        ],
        "note": "Vidovo 工程候选；真实 VLM、Gold Set、NLE 宿主等外部 Gate 未过。",
        "takeaway": "工具帮你筛素材，不替你当导演。",
    },
    {
        "id": "09-c3",
        "num": "09",
        "cover_big": "100 封",
        "cover_title": "AI 写了 100 封开发信，为什么没人回",
        "card_title": "开发信的三道检查",
        "rows": [
            ("名单", "他正在解决这个问题吗", "花钱、花时间，或有明确变化"),
            ("第一句", "你懂他的场景吗", "具体事实，不是自我介绍"),
            ("跟进", "有没有新理由", "新案例、新数据、更小的请求"),
        ],
        "note": "Growovo：交付合格商机，不以发送量计；验证中。",
        "takeaway": "发得多不是本事，发得准才是。",
    },
]

COVER_CSS = """
@page { size: 900px 383px; margin: 0; }
html,body { margin:0; padding:0; width:900px; height:383px; overflow:hidden; background:#F7F6F2; }
.cover { position:relative; width:900px; height:383px; box-sizing:border-box; padding:36px 56px 44px; font-family:"PingFang SC","Hiragino Sans GB","Noto Sans SC",sans-serif; color:#181C24; }
.top { display:flex; justify-content:space-between; font-size:12px; letter-spacing:2px; color:#525866; }
.big { margin-top:24px; font-family:"Songti SC","Noto Serif SC","Source Han Serif SC",serif; font-size:96px; line-height:0.95; color:#B91C1C; font-weight:700; letter-spacing:-3px; }
.title { margin-top:16px; font-size:32px; line-height:1.28; font-weight:600; max-width:790px; }
.bottom { position:absolute; left:56px; right:56px; bottom:24px; display:flex; justify-content:space-between; font-size:13px; color:#525866; letter-spacing:1px; }
.rule { position:absolute; left:0; bottom:0; width:100%; height:6px; background:#B91C1C; }
"""

CARD_CSS = """
@page { size: 900px 500px; margin: 0; }
html,body { margin:0; padding:0; width:900px; height:500px; overflow:hidden; background:#FFFFFF; }
.card { position:relative; width:900px; height:500px; box-sizing:border-box; padding:34px 56px 30px; border:1px solid #D6D3C9; font-family:"PingFang SC","Hiragino Sans GB","Noto Sans SC",sans-serif; color:#181C24; }
.kicker { font-size:11px; letter-spacing:2px; color:#B91C1C; font-weight:600; }
.card-title { font-family:"Songti SC","Noto Serif SC","Source Han Serif SC",serif; font-size:25px; line-height:1.3; margin:8px 0 16px; font-weight:700; }
.row { display:flex; align-items:baseline; gap:18px; border-top:1px solid #D6D3C9; padding:10px 0; }
.num { font-family:"JetBrains Mono","SF Mono","Menlo",monospace; font-size:26px; line-height:1.15; color:#B91C1C; min-width:210px; font-weight:600; }
.label { font-size:15px; font-weight:600; line-height:1.35; }
.desc { font-size:12px; color:#525866; margin-top:3px; font-weight:400; }
.takeaway { position:absolute; left:56px; right:56px; bottom:52px; padding-top:9px; border-top:1px solid #D6D3C9; font-family:"Songti SC","Noto Serif SC",serif; font-size:17px; line-height:1.35; color:#1E3A5F; }
.note { position:absolute; left:56px; right:56px; bottom:18px; font-size:10.5px; line-height:1.4; color:#525866; }
.top-rule { position:absolute; left:0; top:0; width:100%; height:4px; background:#B91C1C; }
.card.dense .row { padding:6px 0; }
.card.dense .num { font-size:23px; }
.card.dense .label { font-size:14px; }
.card.dense .desc { font-size:11px; }
"""


def cover_html(a: dict) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{COVER_CSS}</style></head>
<body><div class="cover">
<div class="top"><span>讯智算 XUNZHISUAN</span><span>{WEEK_LABEL} / {a['num']}</span></div>
<div class="big">{html.escape(a['cover_big'])}</div>
<div class="title">{html.escape(a['cover_title'])}</div>
<div class="bottom"><span>AI 与算力的大事</span><span>算给你看</span></div>
<div class="rule"></div>
</div></body></html>"""


def card_html(a: dict) -> str:
    rows = "\n".join(
        f'<div class="row"><div class="num">{html.escape(n)}</div>'
        f'<div class="label">{html.escape(l)}<div class="desc">{html.escape(d)}</div></div></div>'
        for n, l, d in a["rows"]
    )
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{CARD_CSS}</style></head>
<body><div class="card{" dense" if len(a["rows"]) >= 5 else ""}">
<div class="kicker">本期算稿 / {a['num']}</div>
<div class="card-title">{html.escape(a['card_title'])}</div>
{rows}
<div class="takeaway">{html.escape(a['takeaway'])}</div>
<div class="note">{html.escape(a['note'])}</div>
<div class="top-rule"></div>
</div></body></html>"""


def shot(html_text: str, out_png: Path, width: int, height: int) -> None:
    html_path = out_png.with_suffix(".html")
    html_path.write_text(html_text, encoding="utf-8")
    subprocess.run(
        [
            CHROME,
            "--headless",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--screenshot={out_png}",
            f"--window-size={width},{height}",
            f"file://{html_path}",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def main() -> None:
    (OUT / "covers").mkdir(parents=True, exist_ok=True)
    (OUT / "cards").mkdir(parents=True, exist_ok=True)
    for a in ARTICLES:
        shot(cover_html(a), OUT / "covers" / f"{a['id']}.png", 900, 383)
        shot(card_html(a), OUT / "cards" / f"{a['id']}.png", 900, 500)
        print("rendered", a["id"])

    # contact sheet
    covers = "\n".join(
        f'<figure><img src="covers/{a["id"]}.png"><figcaption>{a["num"]} · {html.escape(a["cover_title"])}</figcaption></figure>'
        for a in ARTICLES
    )
    sheet = f"""<!doctype html><html><head><meta charset="utf-8"><style>
    @page {{ size: 1500px 1040px; margin:0; }}
    html,body{{margin:0;background:#EDE9E0;font-family:"PingFang SC",sans-serif;color:#181C24;}}
    .wrap{{width:1500px;box-sizing:border-box;padding:40px;}}
    h1{{font-family:"Songti SC",serif;font-size:28px;margin:0 0 24px;}}
    .grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:22px;}}
    figure{{margin:0;background:#fff;border:1px solid #D6D3C9;}}
    img{{width:100%;display:block;}}
    figcaption{{font-size:12px;padding:10px 12px;color:#525866;line-height:1.4;}}
    </style></head><body><div class="wrap"><h1>讯智算 · {WEEK_LABEL} 封面</h1><div class="grid">{covers}</div></div></body></html>"""
    shot(sheet, OUT / "contact-sheet.png", 1500, 1040)
    print("rendered contact-sheet")


if __name__ == "__main__":
    main()
