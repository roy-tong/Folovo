from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

from . import store
from .normalize import clean_text
from .platforms import fit
from .projects import load_project, project_dir, read_json, read_jsonl, save_project, write_json

CITATION_RE = re.compile(r"\[(E\d+)\]")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")
YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
LIST_MARKER_RE = re.compile(r"^\s*\d{1,2}[.、)）]\s*")
RISK_WORDS = ("涉嫌", "内幕", "据传", "据说", "未经证实", "骗子", "垃圾", "必然", "一定")


def _numbers(text: str) -> List[str]:
    """Numbers worth verifying: skip years and bare single digits (list markers, generic counts)."""
    result: List[str] = []
    for number in NUMBER_RE.findall(text):
        if YEAR_RE.match(number):
            continue
        if number.isdigit() and len(number) < 2:
            continue
        result.append(number)
    return result


def _evidence_map(project_id: str) -> Dict[str, Dict[str, Any]]:
    items = read_jsonl(project_id, "items.jsonl")
    facts = read_jsonl(project_id, "facts.jsonl")
    mapping: Dict[str, Dict[str, Any]] = {}
    for item in items:
        eid = item.get("evidence_id")
        if eid:
            mapping[eid] = {
                "text": " ".join(
                    part for part in (item.get("title"), item.get("summary"), item.get("content_excerpt")) if part
                ),
                "has_excerpt": bool(item.get("content_excerpt")),
                "url": item.get("url") or item.get("url_page") or "",
                "source": (item.get("source") or {}).get("id", ""),
                "title": item.get("title", ""),
            }
    for fact in facts:
        for eid in fact.get("evidence_ids", []):
            mapping.setdefault(eid, {"text": "", "has_excerpt": False, "url": fact.get("source_url", ""), "source": "", "title": fact.get("source_title", "")})
            mapping[eid]["text"] += " " + (fact.get("quote") or fact.get("statement") or "")
    return mapping


def _sentences(markdown: str) -> List[str]:
    text = re.sub(r"^#+.*$", "", markdown, flags=re.M)
    text = re.sub(r"^>.*$", "", text, flags=re.M)
    return [s.strip() for s in re.split(r"(?<=[。！？!?])\s*", text) if s.strip()]


def review_draft(project_id: str, draft_id: str = "D1") -> Dict[str, Any]:
    context = {"project": load_project(project_id)}
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    evidence = _evidence_map(project_id)
    markdown = draft.get("markdown", "")
    cited = CITATION_RE.findall(markdown)
    missing = sorted({eid for eid in cited if eid not in evidence})
    sentences = _sentences(markdown)
    unsupported = []
    number_issues = []
    number_checked = 0
    risk_flags = []
    for sentence in sentences:
        ids = CITATION_RE.findall(sentence)
        if not ids and (NUMBER_RE.search(sentence) or any(word in sentence for word in ("发布", "宣布", "收购", "融资", "增长", "下降", "超过", "达到"))):
            unsupported.append(sentence[:180])
        clean_sentence = LIST_MARKER_RE.sub("", CITATION_RE.sub("", sentence))
        for eid in ids:
            row = evidence.get(eid, {})
            text = row.get("text", "")
            scope = "全文" if row.get("has_excerpt") else "摘要"
            for number in _numbers(clean_sentence):
                number_checked += 1
                if number and number not in text:
                    number_issues.append(f"{eid}（{scope}）中未找到数字 {number}：{sentence[:80]}")
        if any(word in sentence for word in RISK_WORDS):
            risk_flags.append(sentence[:160])

    domains = set()
    sources = set()
    for eid in cited:
        row = evidence.get(eid) or {}
        url = row.get("url") or ""
        if "://" in url:
            domains.add(url.split("://", 1)[1].split("/", 1)[0].lower())
        if row.get("source"):
            sources.add(row["source"])
    source_diversity = len(domains) or len(sources)

    platform_results = []
    platform_ok = True
    skeleton = draft.get("mode") == "skeleton"
    variant_platforms = {variant.get("platform") for variant in (draft.get("variants") or [])}
    if (draft.get("platform") or "wechat") not in variant_platforms:
        canonical_fit = fit(markdown, draft.get("platform") or "wechat")
        platform_results.append(canonical_fit)
        if canonical_fit["verdict"] == "FAIL":
            platform_ok = False
    for variant in draft.get("variants") or []:
        platform = variant.get("platform")
        variant_doc = read_json(project_id, f"drafts/{variant.get('draft_id')}.json", {})
        if variant_doc.get("markdown"):
            result = fit(variant_doc["markdown"], platform)
            if skeleton:
                result = dict(result)
                result["warnings"] = list(result.get("warnings", [])) + list(result.get("issues", []))
                result["issues"] = []
                result["verdict"] = "PASS_WITH_GAP" if result["warnings"] else "PASS"
            platform_results.append(result)
            if result["verdict"] == "FAIL":
                platform_ok = False

    issues = []
    if missing:
        issues.append({"level": "fail", "message": f"悬空引用：{', '.join(missing)}"})
    if unsupported:
        issues.append({"level": "warn", "message": f"{len(unsupported)} 句事实/数字缺少引用"})
    if number_issues:
        issues.append({"level": "warn", "message": f"{len(number_issues)} 个数字未在证据中找到"})
    if source_diversity < 2:
        issues.append({"level": "fail", "message": f"独立来源只有 {source_diversity} 个，至少需要 2 个"})
    if risk_flags:
        issues.append({"level": "warn", "message": f"{len(risk_flags)} 句含风险表述"})
    for result in platform_results:
        for issue in result.get("issues", []):
            issues.append({"level": "fail", "message": f"{result.get('platform')}: {issue}"})
        for warning in result.get("warnings", []):
            issues.append({"level": "warn", "message": f"{result.get('platform')}: {warning}"})

    fail = bool(missing) or source_diversity < 2 or not platform_ok
    warn = bool(unsupported or number_issues or risk_flags)
    verdict = "FAIL" if fail else ("PASS_WITH_GAP" if warn else "PASS")
    review = {
        "id": "R1",
        "project_id": project_id,
        "draft_id": draft_id,
        "checks": {
            "citation_integrity": "fail" if missing else "pass",
            "cited_evidence": len(set(cited)),
            "unsupported_claims": len(unsupported),
            "number_checked": number_checked,
            "number_issues": len(number_issues),
            "source_diversity": source_diversity,
            "risk_flags": risk_flags,
            "platforms": platform_results,
        },
        "issues": issues,
        "unsupported_examples": unsupported[:5],
        "number_examples": number_issues[:5],
        "verdict": verdict,
    }
    write_json(project_id, f"reviews/{review['id']}.json", review)
    draft["status"] = "review_passed" if verdict != "FAIL" else "needs_revision"
    write_json(project_id, f"drafts/{draft_id}.json", draft)
    project = load_project(project_id)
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


def approve_draft(project_id: str, draft_id: str = "D1") -> Dict[str, Any]:
    review = read_json(project_id, "reviews/R1.json", {})
    if review.get("verdict") == "FAIL":
        raise ValueError("质量门未通过，不能批准；先修复引用/来源/平台问题")
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    draft["status"] = "approved"
    write_json(project_id, f"drafts/{draft_id}.json", draft)
    project = load_project(project_id)
    project["status"] = "approved"
    save_project(project)
    return {"draft": draft, "review": review}


def export_draft(project_id: str, draft_id: str = "D1", platform: str = "", out: str = "") -> Dict[str, Any]:
    draft = read_json(project_id, f"drafts/{draft_id}.json")
    if not draft:
        raise FileNotFoundError(f"draft not found: {draft_id}")
    if draft.get("status") != "approved":
        raise ValueError("草稿尚未批准；先 approve")
    platform = (platform or draft.get("platform") or "wechat").strip()
    if platform and platform != draft.get("platform"):
        variant = read_json(project_id, f"drafts/{draft_id}-{platform}.json", {})
        if variant.get("markdown"):
            markdown = variant["markdown"]
        else:
            markdown = draft.get("markdown", "")
    else:
        markdown = draft.get("markdown", "")
    evidence = _evidence_map(project_id)
    lines = [markdown.rstrip(), "", "---", "", "## 证据附录", ""]
    for eid, row in sorted(evidence.items(), key=lambda pair: int(pair[0][1:])):
        lines.append(f"- {eid} {row.get('title') or ''}：{row.get('url') or ''}")
    text = "\n".join(lines).strip() + "\n"
    target = Path(out).expanduser() if out else project_dir(project_id) / "exports" / f"{draft_id}-{platform}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    project = load_project(project_id)
    project["status"] = "exported"
    save_project(project)
    return {"path": str(target), "chars": len(text), "platform": platform}
