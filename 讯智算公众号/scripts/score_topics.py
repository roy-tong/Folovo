#!/usr/bin/env python3
"""把热榜与信号两个数据集对齐到「事件」，生成选题机会打分表。

事件用关键词定义；平台覆盖、垂类信号数由数据计算，角度与标题为编辑判断。
用法：python3 scripts/score_topics.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOT = ROOT / "data/processed/ai_hotlist.json"
SIG = ROOT / "data/processed/signal_digest.json"
OUT = ROOT / "data/processed/topic_scorecard.md"

MASS = {"wechat_24h", "weibo", "zhihu", "baidu", "douyin", "toutiao", "tencent_news", "36kr", "huxiu", "yicai"}
VERTICAL = {"qbitai", "jiqizhixin", "readhub", "woshipm", "juejin", "36kr", "huxiu", "ithome"}

EVENTS = [
    {
        "id": "E1",
        "name": "GPT-6.3 Astra 发布：能看视频、能连续跑一天",
        "terms": ["GPT-6.3", "Astra", "GPT‑6.3"],
        "angle": "从「AI 能连续干一天活」讲起：它第一次像同事而不是工具；对普通人的影响是工作方式，不是参数。",
        "titles": ["AI 第一次能连续上一天班，先慌的不是程序员", "GPT-6.3 会看视频了，但真正变的是它能干一整天"],
        "risk": "发布会口径多、数字以官方为准；避免「取代人类」断言。",
    },
    {
        "id": "E2",
        "name": "Anthropic Model 7 自主研发 AI，官方上调风险等级",
        "terms": ["Model 7", "Anthropic", "Claude 之父", "Claude Duet", "Opus 5.5"],
        "angle": "「造 AI 的公司开始怕自己的 AI」：把风险评级翻译成普通人能懂的三件事。",
        "titles": ["造 AI 的人先怕了：Anthropic 为什么给自己加风险等级", "AI 开始参与造 AI，最先改的是安全规则"],
        "risk": "风险表述敏感，需官方原文与多家来源；不做灾难化预测。",
    },
    {
        "id": "E3",
        "name": "AI 视频价格战：直播 1 分钟比离线 1 秒还便宜",
        "terms": ["视频模型", "AI视频", "视频生成", "直播", "杀红眼"],
        "angle": "用「一条 1 分钟视频的成本」算给读者看，落到短视频、广告、影视外包的饭碗。",
        "titles": ["AI 视频便宜到按厘算，先消失的是哪类工作", "1 分钟 AI 视频比 1 秒离线还便宜，钱被谁赚走了"],
        "risk": "价格数字必须可追溯；区分「生成成本」与「可用成片成本」。",
    },
    {
        "id": "E4",
        "name": "融资近 5 亿的机器人公司倒闭，具身智能商业模式受质疑",
        "terms": ["机器人公司", "具身", "人形机器人", "机器人"],
        "exclude": ["养猫", "AI养宠", "宠物", "薪酬最高", "黑客松", "物理 Claude Code", "火锅"],
        "angle": "「机器人还没进你家，公司先倒了」：讲清具身智能的钱从哪来、花到哪去。",
        "titles": ["融资近 5 亿的机器人公司倒了，机器人离你家还有多远", "具身智能最大的谎言：先造机器人，再想卖给谁"],
        "risk": "倒闭原因需一手信源；不把所有具身公司一概而论。",
    },
    {
        "id": "E5",
        "name": "英伟达从卖芯片改租算力，黄仁勋薪酬与处罚成话题",
        "terms": ["英伟达", "黄仁勋", "算力房东", "租算力", "Vera Rubin"],
        "angle": "「卖铲子的人开始收房租」：算力租赁怎么改变 AI 创业成本和云厂商格局。",
        "titles": ["英伟达不卖芯片改收租，AI 创业更便宜还是更贵", "黄仁勋拿 1 美元年薪，英伟达却在改收租模式"],
        "risk": "财务与监管信息以 SEC/公司公告为准；区分传闻与披露。",
    },
    {
        "id": "E6",
        "name": "OpenAI 在中国内地首设子公司",
        "terms": ["OpenAI 在中国", "中国内地", "子公司"],
        "angle": "「OpenAI 来了」是误读还是信号：它现在能做什么、不能做什么。",
        "titles": ["OpenAI 在中国设子公司，先别急着说「进来了」", "OpenAI 落地中国内地：能做的和不能做的"],
        "risk": "主体、业务范围以工商与官方回应为准；避免政策猜测。",
    },
    {
        "id": "E7",
        "name": "「AI 味儿」到底是什么味儿",
        "terms": ["AI味儿", "AI 味", "AI味"],
        "angle": "大众最熟的体验：为什么一眼看出 AI 写的？给出 5 个可自查特征。",
        "titles": ["你一眼看出的 AI 味儿，到底是哪 5 个毛病", "AI 味儿不是玄学：5 个特征，3 秒能认出来"],
        "risk": "不点名具体个人/公司；例子用公开文本。",
    },
    {
        "id": "E8",
        "name": "FDE（前线部署工程师）成为 AI 圈抢手岗位",
        "terms": ["FDE", "前线部署", "部署工程师"],
        "angle": "「AI 最缺的不是算法博士，是能把它装进公司的人」：新岗位的技能与薪资逻辑。",
        "titles": ["AI 圈最抢手的岗位，不写算法，专门「装 AI」", "FDE 火了：不会写模型的工程师，为什么更贵"],
        "risk": "薪资数字需招聘平台/报道来源；不夸大。",
    },
    {
        "id": "E9",
        "name": "AI 养宠：陪伴机器人到智能诊断的万元账单",
        "terms": ["AI养宠", "宠物", "陪伴机器人", "智能诊断", "养猫"],
        "exclude": [],
        "angle": "从一张宠物账单讲 AI 消费：哪些是真需求，哪些是焦虑税。",
        "titles": ["养猫花掉一万块，AI 已经盯上你的宠物", "宠物医院的 AI 账单，哪些该花哪些是智商税"],
        "risk": "医疗建议边界；不做诊断推荐。",
    },
    {
        "id": "E10",
        "name": "高盛因 AI 削减初级招聘，AI 先替代哪批人",
        "terms": ["高盛", "初级招聘", "裁员", "就业", "招聘"],
        "angle": "「第一批被 AI 挤掉的，是刚毕业的名校生」：用招聘数据讲职业选择。",
        "titles": ["AI 先抢走的不是蓝领饭碗，是名校毕业生的入场券", "高盛砍掉 10% 初级招聘，AI 正在改写第一份工作"],
        "risk": "就业数据需原始报道；避免「AI 导致失业」单因果。",
    },
    {
        "id": "E11",
        "name": "AI 安全担忧：网安股上涨、谷歌工程师辞职",
        "terms": ["安全", "网安", "辞职", "风险评级"],
        "angle": "「AI 越强，卖锁的越赚钱」：安全从技术问题变成生意。",
        "titles": ["AI 越强，卖「锁」的越赚钱", "谷歌 14 年工程师辞职：他到底在怕什么"],
        "risk": "人物动机以其公开信为准；股价不做投资建议。",
    },
    {
        "id": "E12",
        "name": "中国模型跌出前十，中美 AI 差距再讨论",
        "terms": ["中国模型", "中美", "跌出前10", "方升", "MiniMax"],
        "angle": "「榜单第十名，能说明多少问题」：拆开评测口径，避免情绪化对比。",
        "titles": ["中国模型跌出前十，这个榜单到底测了什么", "中美 AI 差距又拉大了？先看榜单没告诉你的事"],
        "risk": "评测口径与样本需原文；不做民族情绪煽动。",
    },
    {
        "id": "E13",
        "name": "AI 陪伴与情感：豆包「性与爱的十大谎言」",
        "terms": ["豆包", "性与爱", "陪伴", "情感"],
        "angle": "「跟 AI 谈恋爱」背后的真实需求与风险：隐私、依赖、付费。",
        "titles": ["跟 AI 谈恋爱的人，到底在买什么", "AI 陪伴越像人，越要问的三个问题"],
        "risk": "敏感题材；不猎奇、不暴露用户隐私。",
    },
    {
        "id": "E14",
        "name": "AI 眼镜与 AI 硬件",
        "terms": ["AI眼镜", "AI 眼镜", "智能眼镜", "AI硬件"],
        "angle": "「戴上就能用」还是「买回去吃灰」：三类真实场景。",
        "titles": ["AI 眼镜又火了，这次能摘下来吗", "买 AI 眼镜前，先看这三个真实场景"],
        "risk": "体验结论需实测；不做参数复读。",
    },
    {
        "id": "E15",
        "name": "Agent 与 AI 编程：从写代码到交接工作",
        "terms": ["Agent", "智能体", "Claude Code", "编程", "MCP"],
        "angle": "「AI 编程」对非程序员的意义：哪些工作会被重新分工。",
        "titles": ["AI 编程不只是程序员的工具，它在改公司分工", "智能体开始接管整段工作，人还剩哪一步"],
        "risk": "区分演示与实际交付；不把 demo 当生产力。",
    },
]


def match(title: str, terms: list, exclude=None) -> bool:
    low = title.lower()
    if exclude and any(t.lower() in low for t in exclude):
        return False
    return any(t.lower() in low for t in terms)


def main() -> None:
    hot = json.loads(HOT.read_text(encoding="utf-8"))
    sig = json.loads(SIG.read_text(encoding="utf-8"))
    rows = []
    for ev in EVENTS:
        hot_hits = [x for x in hot["ai_items"] if match(x["title"], ev["terms"], ev.get("exclude"))]
        mass_platforms = sorted({x["platform"] for x in hot_hits if x["platform_key"] in MASS})
        vertical_platforms = sorted({x["platform"] for x in hot_hits if x["platform_key"] in VERTICAL})
        sig_hits = [x for x in sig["items"] if match(x["title"], ev["terms"], ev.get("exclude"))]
        best_rank = min([x["rank"] for x in hot_hits], default=None)
        mass_score = len(mass_platforms)
        breadth = len({x["platform_key"] for x in hot_hits})
        signal_score = len(sig_hits)
        total = mass_score * 3 + breadth * 1.5 + min(signal_score, 20) * 0.6 + (1.5 if best_rank and best_rank <= 5 else 0)
        rows.append(
            {
                **ev,
                "mass_platforms": mass_platforms,
                "vertical_platforms": vertical_platforms,
                "hot_count": len(hot_hits),
                "signal_count": len(sig_hits),
                "best_rank": best_rank,
                "score": round(total, 1),
                "hot_titles": [f"{x['platform']} #{x['rank']} {x['title']}" for x in hot_hits[:6]],
            }
        )
    rows.sort(key=lambda r: -r["score"])

    lines = [
        "# 选题机会打分表（2026-12-12 快照）",
        "",
        "打分口径：大众平台覆盖 ×3 + 平台广度 ×1.5 + 垂类信号数 ×0.6 + 前五名加分 1.5。",
        "满分不代表必爆，只表示「此刻证据多、跨平台在涨、值得先写」。",
        "",
        "| 排序 | 事件 | 得分 | 大众平台 | 垂类信号 | 最佳名次 |",
        "| ---: | --- | ---: | --- | ---: | ---: |",
    ]
    for i, r in enumerate(rows, 1):
        lines.append(
            f"| {i} | {r['name']} | {r['score']} | {('、'.join(r['mass_platforms']) or '—')} | {r['signal_count']} | {r['best_rank'] or '—'} |"
        )
    lines += ["", "## 逐条：角度、标题候选、风险", ""]
    for r in rows:
        lines += [
            f"### {r['id']} {r['name']}（得分 {r['score']}）",
            "",
            f"- 角度：{r['angle']}",
            f"- 标题候选：{'；'.join(r['titles'])}",
            f"- 风险：{r['risk']}",
            f"- 热榜命中：{len(r['hot_titles'])} 条" + ("；" + "；".join(r["hot_titles"][:4]) if r["hot_titles"] else ""),
            "",
        ]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"写出 {OUT}，共 {len(rows)} 个事件")
    for r in rows[:10]:
        print(f"  {r['score']:5.1f}  {r['id']}  {r['name']}")


if __name__ == "__main__":
    main()
