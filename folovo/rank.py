from __future__ import annotations

import math
from typing import Dict, Iterable, List

from .normalize import freshness_score, match_terms, relevance_score


def rank_items(
    items: List[Dict],
    terms: Iterable[str],
    half_life_days: float = 7.0,
) -> List[Dict]:
    term_list = list(terms)
    for item in items:
        title = item.get("title", "")
        summary = item.get("summary", "")
        relevance = relevance_score(title, summary, term_list)
        fresh = freshness_score(item.get("published_at"), half_life_days)
        source = item.get("source", {})
        try:
            weight = float(source.get("weight", 1.0) or 1.0)
        except (TypeError, ValueError):
            weight = 1.0
        weight_norm = min(1.0, weight / 1.2)
        native = item.get("native", {})
        native_score = native.get("score")
        score_kind = native.get("score_kind")
        try:
            value = float(native_score) if native_score is not None else None
        except (TypeError, ValueError):
            value = None
        native_bonus = 0.0
        if value is not None:
            if score_kind == "aihot_score":
                native_bonus = min(10.0, max(0.0, value) / 10.0)
            elif score_kind == "radar_ai_score":
                native_bonus = min(5.0, value * 5.0 if value <= 1.0 else value / 20.0)
            elif score_kind == "hn_points":
                native_bonus = min(5.0, math.log1p(max(0.0, value)) / 1.5)
            else:
                native_bonus = min(5.0, max(0.0, value) / 20.0)
        if native.get("selected") is True:
            native_bonus += 6.0
        elif native.get("selected") is False and score_kind == "aihot_score":
            native_bonus = max(0.0, native_bonus - 4.0)
        score = 100.0 * (0.55 * relevance + 0.30 * fresh + 0.15 * weight_norm) + native_bonus
        item["query"] = {
            "terms": term_list,
            "matched_terms": match_terms(title + " " + summary, term_list),
            "relevance": round(relevance, 4),
            "freshness": round(fresh, 4),
            "rank_score": round(score, 2),
        }
        item["rank_score"] = round(score, 2)
    return sorted(
        items,
        key=lambda item: (item.get("rank_score", 0), item.get("published_at") or ""),
        reverse=True,
    )
