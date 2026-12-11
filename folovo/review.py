from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import approval, editorial_policy, knowledge, projects, store
from .dedup import cluster_items
from . import telemetry as _telemetry
from .normalize import clean_text, iso, now_utc
from .platforms import fit
from .projects import load_project, project_dir, read_json, read_jsonl, save_project, write_json

CITATION_RE = re.compile(r"\[(E\d+)\]")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")
YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
YEAR_IN_TEXT_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
LIST_MARKER_RE = re.compile(r"^\s*\d{1,2}[.、)）]\s*")
RISK_WORDS = ("涉嫌", "内幕", "据传", "据说", "未经证实", "骗子", "垃圾", "必然", "一定")

#: 数字 + 可选单位后缀。逗号千分位先归一，再比较数值。
NUMBER_TOKEN_RE = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(%|％|千|万|亿)?"
)
UNIT_RE = re.compile(r"(亿元|万元|美元|元|台|人|个|家|次|秒|分钟|小时|天|倍|条|篇|款|项)")
MULTIPLIERS = {"千": 1000, "万": 10_000, "亿": 100_000_000}
QUOTE_PUNCT_RE = re.compile(r"[^\w\u3400-\u4dbf\u4e00-\u9fff]+", re.U)


def content_sha256(markdown: str) -> str:
    return "sha256:" + hashlib.sha256((markdown or "").encode("utf-8")).hexdigest()


def _decimal_key(value: Decimal) -> str:
    normalized = value.normalize()
    if normalized == normalized.to_integral():
        return str(normalized.quantize(Decimal(1)))
    return format(normalized, "f").rstrip("0").rstrip(".")


def _number_tokens(text: str) -> List[Dict[str, str]]:
    """Numbers as (value, unit) pairs; years written as 2025年 are checked separately."""
    tokens: List[Dict[str, str]] = []
    raw_text = text or ""
    for match in NUMBER_TOKEN_RE.finditer(raw_text):
        raw = match.group(1)
        suffix = match.group(2) or ""
        rest = raw_text[match.end():].lstrip()
        if not suffix and YEAR_RE.match(raw) and rest.startswith("年"):
            continue
        try:
            value = Decimal(raw.replace(",", "")) * MULTIPLIERS.get(suffix, 1)
        except InvalidOperation:
            continue
        percent = suffix in ("%", "％")
        unit_match = UNIT_RE.match(rest[:4])
        tokens.append(
            {
                "value": _decimal_key(value),
                "unit": "%" if percent else (unit_match.group(1) if unit_match else ""),
                "display": match.group(0).strip(),
            }
        )
    return tokens


def _number_matches(claim: Dict[str, str], tokens: List[Dict[str, str]]) -> bool:
    for token in tokens:
        if token["value"] != claim["value"]:
            continue
        if claim["unit"] == "%" or token["unit"] == "%":
            if claim["unit"] == token["unit"]:
                return True
            continue
        if not claim["unit"] or not token["unit"] or claim["unit"] == token["unit"]:
            return True
    return False


def _numbers(text: str) -> List[str]:
    """Kept for callers that only need raw number strings."""
    return [token["display"] for token in _number_tokens(text)]


def _evidence_map(project_id: str) -> Dict[str, Dict[str, Any]]:
    items = read_jsonl(project_id, "items.jsonl")
    facts = read_jsonl(project_id, "facts.jsonl")
    mapping: Dict[str, Dict[str, Any]] = {}
    for item in items:
        eid = item.get("evidence_id")
        if not eid:
            continue
        raw_text = " ".join(
            part for part in (item.get("title"), item.get("summary"), item.get("content_excerpt")) if part
        )
        source = item.get("source") or {}
        mapping[eid] = {
            "text": raw_text,
            "raw_text": raw_text,
            "has_excerpt": bool(item.get("content_excerpt")),
            "url": item.get("url") or item.get("url_page") or "",
            "source": source.get("id", ""),
            "source_kind": source.get("kind", ""),
            "title": item.get("title", ""),
            "content_hash": item.get("content_hash") or "",
            "cluster_id": item.get("cluster_id") or "",
            "duplicate_of": item.get("duplicate_of") or "",
            "evidence_id": eid,
        }
    for fact in facts:
        quote = fact.get("quote") or fact.get("statement") or ""
        for eid in fact.get("evidence_ids", []):
            row = mapping.setdefault(
                eid,
                {
                    "text": "",
                    "raw_text": "",
                    "has_excerpt": False,
                    "url": fact.get("source_url", ""),
                    "source": "",
                    "source_kind": "",
                    "title": fact.get("source_title", ""),
                    "content_hash": "",
                    "cluster_id": "",
                    "duplicate_of": "",
                    "evidence_id": eid,
                },
            )
            row["text"] = (row.get("text") or "") + " " + quote
    return mapping


def _sentences(markdown: str) -> List[str]:
    text = re.sub(r"^#+.*$", "", markdown, flags=re.M)
    text = re.sub(r"^>.*$", "", text, flags=re.M)
    return [s.strip() for s in re.split(r"(?<=[。！？!?])\s*", text) if s.strip()]


def _polish_numbers(markdown: str, original: str) -> Dict[str, Any]:
    def counts(text):
        prose = CITATION_RE.sub("", text or "")
        return Counter((token["value"], token["unit"]) for token in _number_tokens(prose))
    expected = counts(original)
    actual = counts(markdown)
    issues = []
    for value, unit in sorted(set(expected) | set(actual)):
        if expected[(value, unit)] != actual[(value, unit)]:
            issues.append("数字 %s%s：原文 %d 次，润色稿 %d 次" % (
                value, unit, expected[(value, unit)], actual[(value, unit)]))
    return {"checked": sum(actual.values()), "issues": issues}


def _check_markdown(markdown: str, evidence: Dict[str, Dict[str, Any]],
                    original_text: str = "") -> Dict[str, Any]:
    cited = CITATION_RE.findall(markdown)
    missing = sorted({eid for eid in cited if eid not in evidence})
    unsupported: List[str] = []
    number_issues: List[str] = []
    year_issues: List[str] = []
    risk_flags: List[str] = []
    number_checked = 0
    for sentence in _sentences(markdown):
        ids = CITATION_RE.findall(sentence)
        if not ids and (NUMBER_RE.search(sentence) or any(word in sentence for word in ("发布", "宣布", "收购", "融资", "增长", "下降", "超过", "达到"))):
            unsupported.append(sentence[:180])
        clean_sentence = LIST_MARKER_RE.sub("", CITATION_RE.sub("", sentence))
        if ids:
            source_text = " ".join((evidence.get(eid) or {}).get("text", "") for eid in ids)
            source_tokens = _number_tokens(source_text)
            scope = "全文" if any((evidence.get(eid) or {}).get("has_excerpt") for eid in ids) else "摘要"
            for token in _number_tokens(clean_sentence):
                number_checked += 1
                if not _number_matches(token, source_tokens):
                    number_issues.append(
                        f"{'、'.join(sorted(set(ids)))}（{scope}）中未找到数字 {token['display']}：{sentence[:80]}"
                    )
            source_years = set(YEAR_IN_TEXT_RE.findall(source_text))
            for year in YEAR_IN_TEXT_RE.findall(clean_sentence):
                if year not in source_years:
                    year_issues.append(f"{'、'.join(sorted(set(ids)))} 中未找到年份 {year}：{sentence[:80]}")
        if any(word in sentence for word in RISK_WORDS):
            risk_flags.append(sentence[:160])
    if original_text:
        polished = _polish_numbers(markdown, original_text)
        unsupported = []
        number_checked = polished["checked"]
        number_issues = polished["issues"]
        year_issues = []
    return {
        "cited": cited,
        "missing": missing,
        "unsupported": unsupported,
        "number_issues": number_issues,
        "number_checked": number_checked,
        "year_issues": year_issues,
        "risk_flags": risk_flags,
    }


def _domain_key(url: str) -> str:
    raw = url or ""
    if "://" not in raw:
        return ""
    host = raw.split("://", 1)[1].split("/", 1)[0].lower()
    host = host.split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def _source_groups(evidence: Dict[str, Dict[str, Any]], cited: List[str]) -> List[Dict[str, Any]]:
    rows = []
    for eid in sorted(set(cited), key=lambda value: int(value[1:])):
        row = evidence.get(eid)
        if not row:
            continue
        rows.append(
            {
                "evidence_id": eid,
                "url": row.get("url") or "",
                "title": row.get("title") or "",
                "content_hash": row.get("content_hash") or "",
                "cluster_id": row.get("cluster_id") or "",
                "duplicate_of": row.get("duplicate_of") or "",
            }
        )
    groups = []
    for group in cluster_items(rows):
        groups.append(
            {
                "evidence_ids": [item["evidence_id"] for item in group],
                "title": group[0].get("title") or "",
                "size": len(group),
            }
        )
    return groups


def _quote_key(text: str) -> str:
    return QUOTE_PUNCT_RE.sub("", (text or "").lower())


def _official_support_mismatches(
    project_id: str, evidence: Dict[str, Dict[str, Any]], cited: List[str]
) -> List[str]:
    """An official citation must contain the claim it is cited for, when we hold its excerpt."""
    mismatches: List[str] = []
    cited_set = set(cited)
    for fact in read_jsonl(project_id, "facts.jsonl"):
        quote = clean_text(fact.get("quote") or fact.get("statement") or "", 400)
        if not quote:
            continue
        for eid in set(fact.get("evidence_ids") or []) & cited_set:
            row = evidence.get(eid) or {}
            if row.get("source_kind") != "official" or not row.get("has_excerpt"):
                continue
            if _quote_key(quote) not in _quote_key(row.get("raw_text") or ""):
                mismatches.append(f"{eid} 标记为官方来源，但摘录中找不到该主张：{quote[:60]}")
                break
    return mismatches


def _review_variant(
    project_id: str,
    variant: Dict[str, Any],
    evidence: Dict[str, Dict[str, Any]],
    skeleton: bool,
) -> Dict[str, Any]:
    draft_id = variant.get("id") or ""
    markdown = variant.get("markdown") or ""
    platform = variant.get("platform") or ""
    project = load_project(project_id)
    polish = project.get("intent") == "polish"
    original = str((project.get("seed") or {}).get("text") or "") if polish else ""
    checks = _check_markdown(markdown, evidence, original_text=original)
    fit_result = dict(fit(markdown, platform, intent="polish" if polish else ""))
    if skeleton:
        fit_result["warnings"] = list(fit_result.get("warnings", [])) + list(fit_result.get("issues", []))
        fit_result["issues"] = []
        fit_result["verdict"] = "PASS_WITH_GAP" if fit_result["warnings"] else "PASS"
    fact_errors = list(checks["missing"]) + list(checks["number_issues"])
    fact_warnings = (
        list(checks["unsupported"])
        + list(checks["year_issues"])
        + list(checks["risk_flags"])
    )
    verdict = "PASS"
    if fact_errors or fit_result["verdict"] == "FAIL":
        verdict = "FAIL"
    elif fact_warnings or fit_result["verdict"] == "PASS_WITH_GAP":
        verdict = "PASS_WITH_GAP"
    if skeleton and verdict == "FAIL":
        verdict = "PASS_WITH_GAP"
    issues: List[Dict[str, str]] = []
    table_result = {}
    tables_mod = knowledge.shared_tables()
    if tables_mod is not None:
        try:
            table_result = tables_mod.review_markdown(markdown)
        except Exception as exc:  # noqa: BLE001 - 共享层异常不能变成「已通过」
            table_result = {"findings": [], "error": "%s: %s" % (type(exc).__name__, exc)}
        for item in table_result.get("findings") or []:
            issues.append({"level": "warn",
                           "message": "组织表：%s（L%s）" % (item.get("detail"), item.get("line"))})
    if table_result.get("findings") and verdict == "PASS":
        verdict = "PASS_WITH_GAP"
    editorial_result = editorial_policy.audit_draft(project, markdown, skeleton=skeleton)
    if editorial_result["fail"]:
        verdict = "FAIL"
    elif editorial_result["warn"] and verdict == "PASS":
        verdict = "PASS_WITH_GAP"
    issues.extend(editorial_result["issues"])
    if checks["missing"]:
        issues.append({"level": "fail", "message": f"悬空引用：{', '.join(checks['missing'])}"})
    if checks["number_issues"]:
        issues.append({"level": "fail", "message": f"{len(checks['number_issues'])} 个数字未在证据中找到"})
    for issue in fit_result.get("issues", []):
        issues.append({"level": "fail", "message": issue})
    for warning in list(checks["unsupported"])[:1]:
        issues.append({"level": "warn", "message": f"未引用的事实句：{warning}"})
    for warning in fit_result.get("warnings", []):
        issues.append({"level": "warn", "message": warning})
    result = {
        "id": f"R-{draft_id}",
        "project_id": project_id,
        "draft_id": draft_id,
        "platform": platform,
        "content_sha256": content_sha256(markdown),
        "reviewed_at": iso(now_utc()),
        "host_context_revision": int(project.get("host_context_revision") or 0),
        "checks": {
            "citation_integrity": "fail" if checks["missing"] else "pass",
            "cited_evidence": len(set(checks["cited"])),
            "unsupported_claims": len(checks["unsupported"]),
            "number_checked": checks["number_checked"],
            "number_issues": len(checks["number_issues"]),
            "year_issues": len(checks["year_issues"]),
            "risk_flags": checks["risk_flags"],
            "platform_fit": fit_result,
            "editorial": {
                "verdict": editorial_result.get("verdict"),
                "counts": editorial_result.get("counts") or {},
            },
        },
        "issues": issues,
        "unsupported_examples": checks["unsupported"][:5],
        "number_examples": checks["number_issues"][:5],
        "verdict": verdict,
    }
    write_json(project_id, f"reviews/{draft_id}.json", result)
    variant["review"] = {
        "review_id": result["id"],
        "verdict": verdict,
        "content_sha256": result["content_sha256"],
        "reviewed_at": result["reviewed_at"],
    }
    variant["status"] = "review_passed" if verdict != "FAIL" else "needs_revision"
    write_json(project_id, f"drafts/{draft_id}.json", variant)
    return result


def _review_canonical(
    project_id: str,
    draft: Dict[str, Any],
    evidence: Dict[str, Dict[str, Any]],
    draft_id: str,
) -> Dict[str, Any]:
    markdown = draft.get("markdown", "")
    project = load_project(project_id)
    polish = project.get("intent") == "polish"
    original = str((project.get("seed") or {}).get("text") or "") if polish else ""
    checks = _check_markdown(markdown, evidence, original_text=original)
    groups = _source_groups(evidence, checks["cited"])
    source_diversity = len(groups)
    domains = {_domain_key((evidence.get(eid) or {}).get("url") or "") for eid in checks["cited"]}
    domains.discard("")
    official_mismatches = _official_support_mismatches(project_id, evidence, checks["cited"])

    platform_results: List[Dict[str, Any]] = []
    platform_ok = True
    skeleton = draft.get("mode") == "skeleton"
    variant_platforms = {variant.get("platform") for variant in (draft.get("variants") or [])}
    if (draft.get("platform") or "wechat") not in variant_platforms:
        canonical_fit = fit(markdown, draft.get("platform") or "wechat",
                            intent="polish" if polish else "")
        canonical_fit["draft_id"] = draft_id
        platform_results.append(canonical_fit)
        if canonical_fit["verdict"] == "FAIL":
            platform_ok = False

    variant_reviews: List[Dict[str, Any]] = []
    for variant in draft.get("variants") or []:
        variant_id = variant.get("draft_id")
        variant_doc = read_json(project_id, f"drafts/{variant_id}.json", {})
        if not variant_doc.get("markdown"):
            continue
        result = _review_variant(project_id, variant_doc, evidence, skeleton)
        variant_reviews.append(
            {
                "draft_id": variant_id,
                "platform": result.get("platform"),
                "verdict": result["verdict"],
                "content_sha256": result["content_sha256"],
            }
        )
        fit_result = result["checks"]["platform_fit"]
        platform_results.append(
            {
                "platform": result.get("platform"),
                "draft_id": variant_id,
                "verdict": result["verdict"],
                "fit_verdict": fit_result["verdict"],
                "issues": fit_result.get("issues", []),
                "warnings": fit_result.get("warnings", []),
            }
        )
        if result["verdict"] == "FAIL":
            platform_ok = False

    issues: List[Dict[str, str]] = []
    table_result: Dict[str, Any] = {}
    tables_mod = knowledge.shared_tables()
    if tables_mod is not None:
        try:
            table_result = tables_mod.review_markdown(markdown)
        except Exception as exc:  # noqa: BLE001 - 共享层异常不能变成「已通过」
            table_result = {"findings": [], "error": "%s: %s" % (type(exc).__name__, exc)}
        for item in table_result.get("findings") or []:
            issues.append({"level": "warn",
                           "message": "组织表：%s（L%s）" % (item.get("detail"), item.get("line"))})
    if checks["missing"]:
        issues.append({"level": "fail", "message": f"悬空引用：{', '.join(checks['missing'])}"})
    if checks["unsupported"]:
        issues.append({"level": "warn", "message": f"{len(checks['unsupported'])} 句事实/数字缺少引用"})
    if checks["number_issues"]:
        issues.append({"level": "fail" if polish else "warn",
                       "message": (f"{len(checks['number_issues'])} 个数字与原文不一致" if polish else
                                   f"{len(checks['number_issues'])} 个数字未在证据中找到")})
    if source_diversity < 2 and not polish:
        issues.append(
            {
                "level": "fail",
                "message": f"独立来源只有 {source_diversity} 个，至少需要 2 个（同一报道的转载已合并）",
            }
        )
    if checks["year_issues"]:
        issues.append({"level": "warn", "message": f"{len(checks['year_issues'])} 个年份未在引用证据中找到"})
    if official_mismatches:
        issues.append({"level": "warn", "message": f"{len(official_mismatches)} 条主张无法在标记为官方来源的摘录中复核"})
    if checks["risk_flags"]:
        issues.append({"level": "warn", "message": f"{len(checks['risk_flags'])} 句含风险表述"})
    for result in platform_results:
        for issue in result.get("issues", []):
            issues.append({"level": "fail", "message": f"{result.get('platform')}: {issue}"})
        for warning in result.get("warnings", []):
            issues.append({"level": "warn", "message": f"{result.get('platform')}: {warning}"})
    for variant in variant_reviews:
        if variant["verdict"] == "FAIL":
            issues.append(
                {
                    "level": "fail",
                    "message": f"{variant['platform']} 变体事实核查未通过（{variant['draft_id']}）；先修变体再批准",
                }
            )

    editorial_result = editorial_policy.audit_draft(project, markdown, skeleton=skeleton)
    issues.extend(editorial_result["issues"])
    fail = (bool(checks["missing"]) or (source_diversity < 2 and not polish)
            or (polish and bool(checks["number_issues"])) or not platform_ok
            or editorial_result["fail"])
    warn = bool(
        (checks["unsupported"] and not polish)
        or checks["number_issues"]
        or checks["year_issues"]
        or official_mismatches
        or checks["risk_flags"]
        or bool(table_result.get("findings"))
        or editorial_result["warn"]
    )
    verdict = "FAIL" if fail else ("PASS_WITH_GAP" if warn else "PASS")
    review = {
        "id": "R1",
        "project_id": project_id,
        "draft_id": draft_id,
        "content_sha256": content_sha256(markdown),
        "reviewed_at": iso(now_utc()),
        "host_context_revision": int(project.get("host_context_revision") or 0),
        "checks": {
            "citation_integrity": "fail" if checks["missing"] else "pass",
            "research_gate": "not_applicable_polish" if polish else "required",
            "cited_evidence": len(set(checks["cited"])),
            "unsupported_claims": len(checks["unsupported"]),
            "number_checked": checks["number_checked"],
            "number_issues": len(checks["number_issues"]),
            "year_issues": len(checks["year_issues"]),
            "source_diversity": source_diversity,
            "source_domains": len(domains),
            "source_groups": groups,
            "official_support_mismatches": len(official_mismatches),
            "risk_flags": checks["risk_flags"],
            "platforms": platform_results,
            "variants": variant_reviews,
            "tables": {
                "tables_reviewed": table_result.get("tables_reviewed", 0),
                "warnings": len(table_result.get("findings") or []),
                **({"error": table_result["error"]} if table_result.get("error") else {}),
            },
            "editorial": {
                "verdict": editorial_result.get("verdict"),
                "profile": editorial_result.get("profile") or {},
                "counts": editorial_result.get("counts") or {},
            },
        },
        "issues": issues,
        "unsupported_examples": checks["unsupported"][:5],
        "number_examples": checks["number_issues"][:5],
        "year_examples": checks["year_issues"][:5],
        "official_support_examples": official_mismatches[:5],
        "verdict": verdict,
    }
    write_json(project_id, f"reviews/{review['id']}.json", review)
    draft["status"] = "review_passed" if verdict != "FAIL" else "needs_revision"
    write_json(project_id, f"drafts/{draft_id}.json", draft)
    project["status"] = "review_passed" if verdict != "FAIL" else "draft_ready"
    save_project(project)
    conn = store.connect(None)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO content_reviews (project_id, review_id, draft_id, verdict, data) VALUES (?, ?, ?, ?, ?)",
            (project_id, review["id"], draft_id, verdict, json.dumps(review, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()
    return review


def review_draft(project_id: str, draft_id: str = "D1") -> Dict[str, Any]:
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    projects.require_current_dependency(load_project(project_id), draft, "草稿")
    evidence = _evidence_map(project_id)
    if draft.get("canonical") or draft_id == "D1":
        result = _review_canonical(project_id, draft, evidence, draft_id)
    else:
        result = _review_variant(project_id, draft, evidence, draft.get("mode") == "skeleton")
    verdict = str(result.get("verdict") or "unknown")
    _telemetry.emit("capability.completed",
                    status="completed" if verdict in ("PASS", "PASS_WITH_GAP") else "failed",
                    product_status=verdict.lower(),
                    product_event="content.review.completed", task_id=projects.content_task_id(project_id),
                    details={"phase": "review", "finding_count": len(result.get("findings") or []),
                             "stage_id": "review"})
    return result


def _review_for_draft(project_id: str, draft: Dict[str, Any]) -> Dict[str, Any]:
    if draft.get("canonical") or draft.get("id") == "D1":
        return read_json(project_id, "reviews/R1.json", {})
    stored = read_json(project_id, f"reviews/{draft.get('id')}.json", {})
    if stored:
        return stored
    return draft.get("review") or {}


def check_exportable(project_id: str, draft: Dict[str, Any]) -> Dict[str, Any]:
    project = load_project(project_id)
    review = _review_for_draft(project_id, draft)
    reason = projects.approval_error(project, draft, review)
    if reason:
        return {"ok": False, "reason": reason}
    return {"ok": True, "review": review}


def _approval_record(project: Dict[str, Any], review: Dict[str, Any], expected: str,
                     *, actor: str, note: str, exception_reason: str,
                     channel: str, approved_at: str) -> Dict[str, Any]:
    record = {
        "review_id": review.get("id"),
        "content_sha256": expected,
        "review_verdict": review.get("verdict"),
        "host_context_revision": int(project.get("host_context_revision") or 0),
        "source_task_id": ((project.get("host_context") or {}).get("source") or {}).get("task_id", ""),
        "actor": actor,
        "channel": channel,
        "approved_at": approved_at,
        "at": approved_at,
    }
    if note.strip():
        record["note"] = note.strip()
    if exception_reason.strip():
        record["exception_reason"] = exception_reason.strip()
    return record


def approval_preview(project_id: str, draft_id: str = "D1") -> Dict[str, Any]:
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    project = load_project(project_id)
    projects.require_current_dependency(project, draft, "草稿")
    review = _review_for_draft(project_id, draft)
    if not review:
        raise ValueError("没有找到该草稿的审查记录；先运行 review，不能跳过质量门")
    projects.require_current_dependency(project, review, "审查记录")
    expected = review.get("content_sha256")
    if not expected or expected != content_sha256(draft.get("markdown") or ""):
        raise ValueError("草稿在审查后被修改，原审查已失效；请重新 review")
    if review.get("verdict") == "FAIL":
        raise ValueError("质量门未通过，不能批准；先修复引用/来源/数字/平台问题")
    return {"project": project_id, "title": project.get("title") or project_id,
            "draft_id": draft_id, "platform": draft.get("platform") or "",
            "review_id": review.get("id"), "review_verdict": review.get("verdict"),
            "content_sha256": expected, "review": review}


def approve_draft(project_id: str, draft_id: str = "D1", *, actor: str = "",
                  confirmation_token: str = "", note: str = "",
                  allow_unchecked: bool = False, exception_reason: str = "",
                  approved_at: Optional[str] = None) -> Dict[str, Any]:
    actor = str(actor or "").strip()
    if not actor:
        raise ValueError("内容批准需要具名批准人（--actor NAME），不能用状态代替人工授权")
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    project = load_project(project_id)
    projects.require_current_dependency(project, draft, "草稿")
    review = _review_for_draft(project_id, draft)
    if not review:
        raise ValueError("没有找到该草稿的审查记录；先运行 review，不能跳过质量门")
    projects.require_current_dependency(project, review, "审查记录")
    if review.get("draft_id") != draft_id:
        raise ValueError(f"审查记录属于 {review.get('draft_id')}，与 {draft_id} 不匹配；请重新 review")
    expected = review.get("content_sha256")
    if not expected:
        raise ValueError("审查记录缺少内容哈希（旧版本记录）；请重新 review")
    if expected != content_sha256(draft.get("markdown") or ""):
        raise ValueError("草稿在审查后被修改，原审查已失效；请重新 review")
    verdict = review.get("verdict")
    if verdict == "FAIL":
        raise ValueError("质量门未通过，不能批准；先修复引用/来源/数字/平台问题")
    if verdict not in ("PASS", "PASS_WITH_GAP"):
        if not allow_unchecked:
            raise ValueError("审查结论不是 PASS/PASS_WITH_GAP；需要显式例外审批（--allow-unchecked）")
        if not exception_reason.strip():
            raise ValueError("例外批准必须记录原因（--exception-reason）")
    confirmation = approval.verify_confirmation(
        confirmation_token, project_id, draft_id, review, actor=actor)
    if (bool(confirmation["allow_unchecked"]) != bool(allow_unchecked)
            or confirmation["exception_reason"] != str(exception_reason or "").strip()):
        raise ValueError("approval confirmation does not match the requested exception")
    channel = confirmation["channel"]
    actor = confirmation["actor"]
    approved_at = approved_at or confirmation["issued_at"]

    draft["status"] = "approved"
    draft["approved_review"] = _approval_record(
        project, review, expected, actor=actor, note=note,
        exception_reason=exception_reason, channel=channel, approved_at=approved_at)
    draft["approved_host_context_revision"] = int(project.get("host_context_revision") or 0)
    write_json(project_id, f"drafts/{draft_id}.json", draft)

    approved_variants: List[str] = []
    if draft.get("canonical") or draft_id == "D1":
        for variant in draft.get("variants") or []:
            variant_id = variant.get("draft_id")
            variant_doc = read_json(project_id, f"drafts/{variant_id}.json", {})
            if not variant_doc.get("markdown"):
                continue
            if projects.dependency_error(project, variant_doc, "平台变体"):
                continue
            variant_review = _review_for_draft(project_id, variant_doc)
            if projects.dependency_error(project, variant_review, "变体审查记录"):
                continue
            variant_verdict = variant_review.get("verdict")
            if variant_verdict == "FAIL":
                continue
            if variant_verdict not in ("PASS", "PASS_WITH_GAP") and not allow_unchecked:
                continue
            if variant_review.get("content_sha256") != content_sha256(variant_doc.get("markdown") or ""):
                continue
            if variant_review.get("draft_id") != variant_id:
                continue
            variant_doc["status"] = "approved"
            variant_doc["approved_via"] = draft_id
            variant_doc["approved_review"] = _approval_record(
                project, variant_review, variant_review.get("content_sha256"),
                actor=actor, note=note, exception_reason=exception_reason,
                channel=channel, approved_at=approved_at)
            variant_doc["approved_host_context_revision"] = int(project.get("host_context_revision") or 0)
            write_json(project_id, f"drafts/{variant_id}.json", variant_doc)
            approved_variants.append(variant_id)
        project = load_project(project_id)
        project["status"] = "approved"
        save_project(project)
    return {"draft": draft, "review": review, "approved_variants": approved_variants}


def approved_source(project_id: str, draft_id: str, platform: str = "") -> tuple:
    """Resolve one approved platform text without writing files or changing project state."""
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    platform = (platform or draft.get("platform") or "wechat").strip()
    target = draft
    if platform != draft.get("platform"):
        variant = read_json(project_id, f"drafts/{draft_id}-{platform}.json", {})
        if not variant.get("markdown"):
            raise ValueError(f"没有 {platform} 平台变体；先运行 folovo draft --platform {platform}，不做静默降级")
        target = variant
    status = check_exportable(project_id, target)
    if not status["ok"]:
        raise ValueError(status["reason"])
    return draft, target, platform


def export_draft(project_id: str, draft_id: str = "D1", platform: str = "", out: str = "") -> Dict[str, Any]:
    draft, target, platform = approved_source(project_id, draft_id, platform)
    evidence = _evidence_map(project_id)
    review_record = _review_for_draft(project_id, target)
    markdown_source = str(target.get("markdown") or "")
    title = next((line.lstrip("# ").strip() for line in markdown_source.splitlines()
                  if line.startswith("# ")), draft_id)
    from .document_ir import compile_document
    from .renderers.md import render_markdown

    document = compile_document(project_id, target, evidence, title, review_record)
    text = render_markdown(document, evidence)
    target_path = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"{draft_id}-{platform}.md"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(text, encoding="utf-8")
    project = load_project(project_id)
    if draft.get("canonical") or draft_id == "D1":
        project["status"] = "exported"
        save_project(project)
    return {"path": str(target_path), "chars": len(text), "platform": platform, "draft_id": target.get("id")}
