"""Metric-value binding for numbers used in delivered content.

A number that appears somewhere in the source is not evidence that it is used
with the right metric. A fact can carry ``metric``, ``value`` and ``unit``;
this module checks the nearby metric for every number in the rendered text and
flags a contradiction. Text without structured facts stays on the weaker
"number appears in the source" check, and says so.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

SCHEMA = "folovo.metric-binding/1"
WINDOW = 32

NUMBER_RE = re.compile(
    r"(?<![0-9A-Za-z_.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
    r"(\s*(%|％|pp|倍|万|亿|千|k|K|M|m|x|X|分钟|小时|秒钟|毫秒|天|周|个月|月|年|个|条|次|人|元|美元|万元|亿元|秒|分))?")
METRIC_KEYS = ("metric", "metric_name", "indicator", "label", "指标", "指标名")


def _decimal(value: Any) -> Optional[Decimal]:
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _unit(value: Any) -> str:
    text = str(value or "").strip()
    return "%" if text in ("%", "％") else text


def _metric_names(fact: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    for key in METRIC_KEYS:
        value = fact.get(key)
        if isinstance(value, str) and value.strip():
            names.append(value.strip())
    aliases = fact.get("aliases") or fact.get("alias") or []
    if isinstance(aliases, str):
        aliases = [aliases]
    for alias in aliases:
        text = str(alias).strip()
        if text and text not in names:
            names.append(text)
    return names


def build_fact_table(facts: Any) -> List[Dict[str, Any]]:
    table: List[Dict[str, Any]] = []
    for index, fact in enumerate(facts or []):
        if not isinstance(fact, dict):
            continue
        value = _decimal(fact.get("value"))
        names = _metric_names(fact)
        if value is None or not names:
            continue
        table.append({
            "fact_id": str(fact.get("fact_id") or fact.get("id") or "F%d" % index),
            "metric": names[0],
            "aliases": names,
            "value": value,
            "unit": _unit(fact.get("unit")),
            "period": str(fact.get("period") or ""),
            "entity": str(fact.get("entity") or ""),
            "source": str(fact.get("source") or fact.get("source_title") or ""),
        })
    return table


def _mentions(text: str, name: str) -> List[tuple]:
    rows = []
    start = 0
    while name and True:
        at = text.find(name, start)
        if at < 0:
            break
        rows.append((at, at + len(name)))
        start = at + 1
    return rows


def _numbers(text: str) -> List[Dict[str, Any]]:
    rows = []
    for match in NUMBER_RE.finditer(text):
        value = _decimal(match.group(1))
        if value is None:
            continue
        rows.append({
            "value": value,
            "unit": _unit(match.group(3)),
            "start": match.start(),
            "end": match.end(),
            "raw": match.group(0).strip(),
        })
    return rows


def _nearest(number: Dict[str, Any], mentions: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    best = None
    for mention in mentions:
        if mention["end"] <= number["start"]:
            distance = number["start"] - mention["end"]
        elif mention["start"] >= number["end"]:
            distance = mention["start"] - number["end"]
        else:
            distance = 0
        if distance > WINDOW:
            continue
        rank = (distance, mention["name"], mention["fact"]["fact_id"])
        if best is None or rank < best[0]:
            best = (rank, mention)
    return best[1] if best else None


def _display(fact: Dict[str, Any]) -> str:
    value = format(fact["value"].normalize(), "f")
    return value + fact["unit"]


def check_metric_bindings(facts: Any, text: str) -> Dict[str, Any]:
    table = build_fact_table(facts)
    findings: List[Dict[str, Any]] = []
    checked = 0
    if table:
        mentions: List[Dict[str, Any]] = []
        seen = set()
        for fact in table:
            for name in fact["aliases"]:
                for start, end in _mentions(str(text or ""), name):
                    key = (name, start, end, fact["fact_id"])
                    if key in seen:
                        continue
                    seen.add(key)
                    mentions.append({"name": name, "start": start, "end": end, "fact": fact})
        reported = set()
        for number in _numbers(str(text or "")):
            nearest = _nearest(number, mentions)
            if nearest is None:
                continue
            checked += 1
            fact = nearest["fact"]
            unit_mismatch = bool(number["unit"] and fact["unit"]
                                 and number["unit"] != fact["unit"])
            if number["value"] == fact["value"] and not unit_mismatch:
                continue
            detail = "「%s」附近是 %s，材料里的 %s 是 %s" % (
                nearest["name"], number["raw"], fact["metric"], _display(fact))
            if detail in reported:
                continue
            reported.add(detail)
            findings.append({
                "code": "metric_value_mismatch",
                "severity": "error",
                "fact_id": fact["fact_id"],
                "metric": fact["metric"],
                "expected": _display(fact),
                "found": number["raw"],
                "detail": detail,
            })
    if findings:
        status = "fail"
        detail = "；".join(row["detail"] for row in findings)
    elif checked:
        status = "checked"
        detail = "%d 个数字与结构化指标的数值/单位一致" % checked
    else:
        status = "existence_only"
        detail = ("材料没有结构化指标；只证明数字出现在材料中，未核对指标-数值对应"
                  if not table else "结构化指标未被这些数字使用；只做存在性检查")
    return {
        "schema": SCHEMA,
        "structured_facts": len(table),
        "checked": checked,
        "findings": findings,
        "status": status,
        "detail": detail,
        "blockers": [row["detail"] for row in findings],
    }
