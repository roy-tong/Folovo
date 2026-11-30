from __future__ import annotations

from datetime import timedelta, timezone
from typing import Any, Dict, List

from .normalize import parse_datetime

BEIJING = timezone(timedelta(hours=8))


def _time(value: Any) -> str:
    parsed = parse_datetime(value)
    if parsed is None:
        return "时间未知"
    return parsed.astimezone(BEIJING).strftime("%Y-%m-%d %H:%M")


def _source_label(item: Dict[str, Any]) -> str:
    return str((item.get("source") or {}).get("name") or (item.get("source") or {}).get("id") or "未知来源")


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _item_block(index: int, item: Dict[str, Any]) -> List[str]:
    lines = [f"### {index}. {item.get('title', '')}", ""]
    meta = [f"来源：{_source_label(item)}", _time(item.get("published_at"))]
    if item.get("category"):
        meta.append(f"分类：{item['category']}")
    if item.get("query", {}).get("matched_terms"):
        meta.append("命中：" + "、".join(item["query"]["matched_terms"]))
    native = item.get("native", {})
    if native.get("score") is not None:
        meta.append(f"源站评分：{native['score']}（{native.get('score_kind', '')}）")
    if native.get("selected") is True:
        meta.append("精选")
    lines.append("- " + " · ".join(meta))
    if item.get("summary"):
        lines.append(f"- 摘要：{_clip(item['summary'], 420)}")
    if item.get("native", {}).get("reason"):
        lines.append(f"- 推荐理由：{_clip(item['native']['reason'], 260)}")
    if item.get("url"):
        lines.append(f"- 原文：{item['url']}")
    if item.get("url_page") and item["url_page"] != item.get("url"):
        lines.append(f"- 站内：{item['url_page']}")
    lines.append(f"- 排序分：{item.get('rank_score', 0)}（仅本次检索的相对排序，不代表可信度）")
    lines.append("")
    return lines


def render_brief(
    query: str,
    terms: List[str],
    items: List[Dict[str, Any]],
    source_results: List[Dict[str, Any]],
    params: Dict[str, Any],
    generated_at: str,
    top_n: int = 12,
) -> str:
    zh_count = sum(1 for item in items if item.get("lang") == "zh")
    clusters = [item for item in items if int(item.get("duplicate_count", 1)) > 1]
    ok_sources = sum(1 for row in source_results if not row.get("error"))
    lines: List[str] = [
        f"# 情报扫描：{query}",
        "",
        f"- 生成时间：{_time(generated_at)}",
        f"- 时间窗口：最近 {params.get('days')} 天",
        f"- 检索词：{'、'.join(terms)}",
        f"- 命中：{len(items)} 条（去重后），其中中文 {zh_count} 条，多源共同报道 {len(clusters)} 组",
        f"- 信源：{ok_sources}/{len(source_results)} 个可用",
        "",
        "## 候选清单（按相关度与新鲜度排序）",
        "",
    ]

    if not items:
        lines.append("没有命中。可以放宽天数、换关键词，或用 `--en` 给 arXiv / Hacker News 提供英文别名。")
        lines.append("")
    for index, item in enumerate(items[:top_n], start=1):
        lines.extend(_item_block(index, item))

    if clusters:
        lines.extend(["## 多源共同报道", ""])
        for item in clusters[:10]:
            seen = "、".join(item.get("also_seen_in", []))
            lines.append(
                f"- **{item.get('title', '')}** — {_source_label(item)}，另见 {seen}，共 {item.get('duplicate_count')} 条"
            )
        lines.append("")

    lines.extend(["## 来源覆盖", "", "| 信源 | 条目 | 状态 | 耗时 | 说明 |", "| --- | ---: | --- | ---: | --- |"])
    for row in source_results:
        status = "失败" if row.get("error") else "可用"
        note = row.get("error") or "；".join(row.get("warnings", [])[:2]) or ""
        lines.append(
            f"| {row.get('name', row.get('source_id'))} | {row.get('count', 0)} | {status} | "
            f"{row.get('elapsed_ms', 0)} ms | {_clip(note, 120)} |"
        )
    lines.append("")

    warnings = [
        f"- {row.get('name', row.get('source_id'))}：{row['error']}"
        for row in source_results
        if row.get("error")
    ]
    warnings += [
        f"- {row.get('name', row.get('source_id'))}：{warning}"
        for row in source_results
        for warning in row.get("warnings", [])
    ]
    if warnings:
        lines.extend(["## 抓取说明", ""] + warnings + [""])

    lines.extend(
        [
            "## 使用提示",
            "",
            "- 排序分只用于本次检索的相对排序，不是事实可信度；重要结论请打开原文核对。",
            "- 多源共同报道只表示标题相近，仍可能是同一篇通稿的转载，不等于独立验证。",
            "- 中文覆盖来自 AIHOT、AI News Radar 归档和中文 RSS；36氪、机器之心、虎嗅当前没有可用标准 feed，可用 `--feed` 自行补。",
            "",
        ]
    )
    return "\n".join(lines)
