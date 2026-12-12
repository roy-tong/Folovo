#!/usr/bin/env python3
"""把 folovo signal 的 SQLite 采集结果汇总成选题素材清单。

用法：python3 scripts/build_signal_digest.py [--db data/signal.db] [--out data/processed]
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

THEMES = {
    "模型发布与能力": ["模型", "GPT", "Claude", "Gemini", "Qwen", "DeepSeek", "MiniMax", "开源", "评测", "基准"],
    "Agent 与自动化": ["Agent", "智能体", "自动化", "工作流", "编程", "代码", "MCP", "工具调用"],
    "具身智能与机器人": ["机器人", "具身", "人形", "机械臂", "自动驾驶"],
    "AI 视频与内容": ["视频", "Sora", "生成", "图像", "音频", "数字人", "剪辑"],
    "算力与硬件": ["英伟达", "NVIDIA", "GPU", "算力", "芯片", "数据中心", "电力", "液冷"],
    "商业与就业": ["融资", "营收", "裁员", "就业", "招聘", "价格", "订阅", "上市", "估值", "倒闭"],
    "治理与安全": ["安全", "监管", "版权", "诉讼", "风险", "伦理", "隐私", "政策"],
}


def classify(title: str, summary: str) -> list:
    text = title + " " + (summary or "")
    hits = [name for name, terms in THEMES.items() if any(t.lower() in text.lower() for t in terms)]
    return hits or ["其他"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/signal.db")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    con = sqlite3.connect(args.db)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        """
        SELECT i.key, i.title, i.summary, i.url, i.source_id, i.source_name,
               i.published_at, i.last_rank_score, i.last_query
        FROM items i
        """
    ).fetchall()

    queries_by_item = defaultdict(set)
    for r in con.execute("SELECT item_key, run_id FROM item_runs"):
        pass

    # item_runs 的列名可能是 item_key；先探测
    cols = [d[1] for d in con.execute("PRAGMA table_info(item_runs)")]
    key_col = "item_key" if "item_key" in cols else cols[0]
    run_col = "run_id" if "run_id" in cols else cols[1]
    run_queries = {
        r["run_id"]: r["query"] for r in con.execute("SELECT run_id, query FROM runs")
    }
    for r in con.execute(f"SELECT {key_col} AS k, {run_col} AS r FROM item_runs"):
        q = run_queries.get(r["r"])
        if q:
            queries_by_item[r["k"]].add(q)

    items = []
    for r in rows:
        hits = sorted(queries_by_item.get(r["key"], set()))
        items.append(
            {
                "title": r["title"],
                "summary": r["summary"],
                "url": r["url"],
                "source": r["source_name"],
                "source_id": r["source_id"],
                "published_at": r["published_at"],
                "score": round(r["last_rank_score"] or 0, 2),
                "queries": hits,
                "query_hits": len(hits),
                "themes": classify(r["title"], r["summary"] or ""),
            }
        )

    items.sort(key=lambda x: (-x["query_hits"], -(x["score"] or 0)))
    theme_counts = Counter(t for it in items for t in it["themes"])
    source_counts = Counter(it["source"] for it in items)
    dates = sorted([it["published_at"][:10] for it in items if it["published_at"]])

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_items": len(items),
        "date_range": [dates[0], dates[-1]] if dates else [],
        "source_counts": dict(source_counts),
        "theme_counts": dict(theme_counts),
        "items": items,
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "signal_digest.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = [
        "# AI 信号汇总（Folovo signal）",
        "",
        f"- 去重条目：{len(items)}",
        f"- 发布时间范围：{result['date_range'][0] if dates else '未知'} ~ {result['date_range'][-1] if dates else '未知'}",
        f"- 来源分布：{dict(source_counts)}",
        f"- 主题分布：{dict(theme_counts)}",
        "",
        "## 被多个关键词同时命中的条目（跨主题热度）",
        "",
    ]
    for it in [x for x in items if x["query_hits"] >= 2][:20]:
        lines.append(
            f"- **{it['title']}**（{it['source']}，{it['query_hits']} 个关键词：{'/'.join(it['queries'])}）  \n  {it['url']}"
        )
    lines += ["", "## 按主题取样", ""]
    by_theme = defaultdict(list)
    for it in items:
        by_theme[it["themes"][0]].append(it)
    for theme, group in sorted(by_theme.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"### {theme}（{len(group)} 条）")
        for it in group[:8]:
            lines.append(f"- {it['title']}（{it['source']}，{it['published_at'][:10] if it['published_at'] else '日期未知'}）")
        lines.append("")
    (out / "signal_digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"条目 {len(items)}；主题 {dict(theme_counts)}；日期 {result['date_range']}")
    print("多关键词命中 Top5：")
    for it in [x for x in items if x["query_hits"] >= 2][:5]:
        print(" ", it["query_hits"], it["title"][:60])


if __name__ == "__main__":
    main()
