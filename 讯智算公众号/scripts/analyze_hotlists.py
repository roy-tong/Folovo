#!/usr/bin/env python3
"""从热榜快照中筛出 AI 相关条目，输出跨平台对照与统计。

用法：python3 scripts/analyze_hotlists.py [--raw data/raw] [--out data/processed]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

AI_TERMS = [
    "AI", "A.I.", "人工智能", "大模型", "模型", "智能体", "Agent", "agent",
    "机器人", "具身", "OpenAI", "ChatGPT", "GPT", "Claude", "Gemini", "DeepSeek",
    "英伟达", "黄仁勋", "NVIDIA", "GPU", "算力", "芯片", "Sora", "视频生成", "生成式",
    "AIGC", "自动驾驶", "智驾", "AI手机", "AI眼镜", "AI 眼镜", "AI硬件",
    "机器学习", "深度学习", "神经网络", "算法", "千问", "Qwen", "豆包", "文心",
    "Kimi", "元宝", "混元", "开源模型", "数字人", "AI养宠", "AI医疗", "AI教育",
    "AI编程", "AI 编程", "Copilot", "Cursor", "MCP", "AGI", "超级智能",
]

# 明确不是 AI 的常见误命中（用于人工复核提示）
FALSE_FRIENDS = ["模型手办", "车模", "航模"]


def is_ai(title: str) -> bool:
    if any(f in title for f in FALSE_FRIENDS):
        return False
    low = title.lower()
    return any(term.lower() in low for term in AI_TERMS)


def norm(title: str) -> str:
    keep = [ch for ch in title if ch.isalnum() or "\u4e00" <= ch <= "\u9fff"]
    return "".join(keep)[:60]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    raw = Path(args.raw)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    result = {"generated_from": str(raw), "platforms": [], "ai_items": []}
    for f in sorted(raw.glob("*.json")):
        if f.name == "index.json":
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if "name" not in d or "items" not in d:
            continue
        items = d.get("items", [])
        ai = [it for it in items if is_ai(it["title"])]
        result["platforms"].append(
            {
                "key": f.stem,
                "name": d["name"],
                "total": len(items),
                "ai_count": len(ai),
                "ai_ratio": round(len(ai) / len(items), 3) if items else 0,
            }
        )
        for it in ai:
            result["ai_items"].append(
                {
                    "platform": d["name"],
                    "platform_key": f.stem,
                    "rank": it["rank"],
                    "title": it["title"],
                    "heat": it["heat"],
                    "url": it["url"],
                }
            )

    # 同题聚合：标题前 18 个字符做粗聚类，供人工判断是否同一事件
    groups = {}
    for it in result["ai_items"]:
        key = norm(it["title"])[:18]
        groups.setdefault(key, []).append(it)
    result["clusters"] = [
        {"key": k, "count": len(v), "platforms": sorted({x["platform"] for x in v}), "items": v}
        for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))
        if len(v) > 1
    ]

    (out_dir / "ai_hotlist.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = ["# AI 相关热榜条目（抓取快照）", "", "| 平台 | 榜单条数 | AI 条数 | 占比 |", "| --- | ---: | ---: | ---: |"]
    for p in result["platforms"]:
        lines.append(f"| {p['name']} | {p['total']} | {p['ai_count']} | {p['ai_ratio']*100:.0f}% |")
    lines += ["", "## 跨平台同题", ""]
    if result["clusters"]:
        for c in result["clusters"]:
            lines.append(f"- **{len(c['items'])} 条 / {len(c['platforms'])} 平台**：" + "；".join(
                f"{i['title']}（{i['platform']} #{i['rank']}）" for i in c["items"]
            ))
    else:
        lines.append("- 本次快照未发现明显同题。")
    lines += ["", "## AI 条目明细", "", "| 平台 | 排名 | 标题 | 热度 |", "| --- | ---: | --- | --- |"]
    for it in result["ai_items"]:
        lines.append(f"| {it['platform']} | {it['rank']} | {it['title']} | {it['heat'] or '-'} |")
    (out_dir / "ai_hotlist.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"AI 条目 {len(result['ai_items'])} 条，跨平台同题 {len(result['clusters'])} 组")
    for p in sorted(result["platforms"], key=lambda x: -x["ai_ratio"]):
        print(f"  {p['name']:12s} {p['ai_count']:2d}/{p['total']:3d}  {p['ai_ratio']*100:5.1f}%")


if __name__ == "__main__":
    main()
