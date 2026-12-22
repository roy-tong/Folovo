"""Folovo 专业交付闭环：内容覆盖、叙事主线、设计请求与交付状态。

This module owns the product-side contract, not the design system and not the
renderer. It turns a project into artefacts that a host or a shared design
capability can consume:

* ``content_coverage.json`` — which business questions must be answered, where
  they are answered, and what was omitted with a recorded reason.
* ``narrative_spine.json`` — one thesis, sections with a claim, page intents
  and the coverage items each page carries.
* ``design_request.json`` — the visual path, references, constraints and page
  intents handed to a renderer.
* ``design_check.json`` — a contract check of the returned result. It does not
  judge taste; it refuses results that lack references, coverage mapping or
  measurements.
* ``delivery.json`` — draft / ready / accepted / rejected, with a false-Ready
  record when a Ready deck is later rejected by the user.

The boundary is deliberate: a missing design capability returns ``missing`` or
``blocked``, never a fabricated deck.
"""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import projects
from . import design as design_mod
from . import telemetry as ovo_telemetry
from .normalize import iso, now_utc

COVERAGE_SCHEMA = "folovo.content-coverage/1"
COVERAGE_CHECK_SCHEMA = "folovo.coverage-check/1"
SPINE_SCHEMA = "folovo.narrative-spine/1"
REQUEST_SCHEMA = "folovo.design-request/1"
RESULT_CHECK_SCHEMA = "folovo.design-check/1"
DELIVERY_SCHEMA = "folovo.delivery/1"

COVERAGE_FILE = "content_coverage.json"
COVERAGE_CHECK_FILE = "coverage_check.json"
SPINE_FILE = "narrative_spine.json"
REQUEST_FILE = "design_request.json"
CHECK_FILE = "design_check.json"
PDF_CHECK_FILE = "pdf_check.json"
DELIVERY_FILE = "delivery.json"
EVENTS_FILE = "delivery_events.jsonl"

BOUNDARY = (
    "covering 和 spirit 只检查是否回答、是否给出判断、是否有来源；"
    "审美、构图和品牌判断仍由独立视觉评审与用户验收决定"
)

#: 一个 BP profile。不是固定模板：项目可以在 coverage 里增删条目，但必须写原因。
BP_COVERAGE: Tuple[Dict[str, Any], ...] = (
    {
        "id": "C01", "question": "为什么现在进入？市场窗口由哪几件事同时成熟构成？",
        "required": True, "keywords": ["why now", "市场窗口", "市场规模", "market size", "market opportunity", "需求成熟"],
        "must_include": ["同时成熟的条件", "市场测算口径", "情景不是已验证 SAM"],
    },
    {
        "id": "C02", "question": "谁购买？他们在什么场景下痛，现有方案为什么不够？",
        "required": True, "keywords": ["problem", "问题", "客户", "角色", "痛点", "beachhead", "缺口"],
        "must_include": ["四类缺口与角色", "首个 beachhead", "买家/用户/验收人"],
    },
    {
        "id": "C03", "question": "卖什么？第一次交付的具体边界是什么？之后如何扩展？",
        "required": True, "keywords": ["product", "产品", "服务", "首发", "offering", "增长引擎", "交付"],
        "must_include": ["首发交付物", "验收标准", "第二/第三引擎"],
    },
    {
        "id": "C04", "question": "为什么不是通用 Agent 或现有服务商？什么资产在模型变强后仍然值钱？",
        "required": True, "keywords": ["competition", "竞争", "护城河", "moat", "差异", "structural", "不做", "选择标准"],
        "must_include": ["四项选择标准", "五类结构性资产", "明确不做"],
    },
    {
        "id": "C05", "question": "怎么收费？单位经济是否成立？财务情景的关键假设是什么？",
        "required": True, "keywords": ["business model", "商业", "unit economics", "单位经济", "财务", "毛利", "定价"],
        "must_include": ["收费单位", "收入/成本/毛利", "基准与压力情景", "假设边界"],
    },
    {
        "id": "C06", "question": "凭什么相信现在能做到？有哪些技术基础、证据和 traction？",
        "required": True, "keywords": ["traction", "证据", "技术", "verovo", "市场证据", "进展", "proof"],
        "must_include": ["三类证据", "Verovo 能力", "技术战略", "未验证边界"],
    },
    {
        "id": "C07", "question": "怎么从当前状态走到商业交付？关键里程碑和停止条件是什么？",
        "required": True, "keywords": ["go-to-market", "gtm", "里程碑", "milestone", "扩张", "expansion", "停止"],
        "must_include": ["获客路径", "三阶段里程碑", "扩张前置与停止"],
    },
    {
        "id": "C08", "question": "为什么是这个团队？本轮融资多少、怎么花、对应什么结果？",
        "required": True, "keywords": ["founder", "团队", "融资", "fundraising", "资金", "用途", "愿景"],
        "must_include": ["创始人与业务连接", "融资额与用途", "用途对应里程碑"],
    },
)

#: 页面意图。页面不都需要一句 claim；只有论证/数据/产品/架构/融资页需要。
PAGE_INTENTS = {
    "cover": {"takeaway_required": False, "label": "封面"},
    "agenda": {"takeaway_required": False, "label": "目录"},
    "transition": {"takeaway_required": False, "label": "过渡"},
    "argument": {"takeaway_required": True, "label": "论证"},
    "data": {"takeaway_required": True, "label": "数据"},
    "product": {"takeaway_required": True, "label": "产品"},
    "architecture": {"takeaway_required": True, "label": "架构"},
    "ask": {"takeaway_required": True, "label": "融资/请求"},
    "appendix": {"takeaway_required": False, "label": "附录"},
}

PATH_RULES = {
    "standard": "高密度、可复用、需要 PPTX/PDF、时间紧",
    "freeform": "品牌/发布/作品集、视觉概念是差异化、需要动效",
    "hybrid": "标准骨架 + 自定义关键页",
}


def _text(value: Any, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _norm(value: Any) -> str:
    return _text(value).lower()


def _sha(data: Any) -> str:
    return "sha256:" + hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _read_json(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return {}
    p = Path(str(path)).expanduser()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _project_path(project_id: str, name: str) -> Path:
    return projects.project_dir(project_id) / name


def _write(project_id: str, name: str, data: Any) -> Path:
    path = _project_path(project_id, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(prefix=".delivery-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return path


def _file_sha256(path: str) -> str:
    target = Path(path).expanduser()
    if not target.is_file():
        return ""
    return "sha256:" + hashlib.sha256(target.read_bytes()).hexdigest()


def _required_formats(project_id: str) -> List[str]:
    """Declared file formats; HTML is always bound because it is measured."""
    project = projects.load_project(project_id)
    constraints = project.get("constraints") or {}
    file_formats = {"html", "pdf", "pptx", "docx", "xlsx", "md"}
    declared: List[str] = []
    fmt = constraints.get("format")
    if isinstance(fmt, str) and fmt.strip():
        declared.append(fmt.strip().lower())
    formats = constraints.get("deliverable_formats") or constraints.get("formats") or []
    if isinstance(formats, str):
        formats = [formats]
    for item in formats:
        text = str(item).strip().lower()
        if text:
            declared.append(text)
    ordered: List[str] = ["html"]
    for text in declared:
        if text in file_formats and text not in ordered:
            ordered.append(text)
    return ordered


def _content_revision(project_id: str) -> str:
    """Digest of the inputs a check was made from; excludes check outputs."""
    project = projects.load_project(project_id)
    outline = {key: value for key, value in _latest_outline(project_id).items() if key != "_path"}
    return _sha({
        "facts": _facts(project_id),
        "outline": outline,
        "deck_pages": _deck_pages(project_id),
        "constraints": project.get("constraints") or {},
        "intent": project.get("intent") or "",
        "production_plan": project.get("production_plan") or {},
    })


def _ready_freshness(project_id: str, data: Dict[str, Any]) -> List[str]:
    snapshot = ((data.get("ready") or {}).get("snapshot") or {})
    reasons: List[str] = []
    if not snapshot:
        return ["snapshot_missing"]
    if str(snapshot.get("content_revision") or "") != _content_revision(project_id):
        reasons.append("content_changed")
    html = snapshot.get("html") or {}
    if not html.get("path") or _file_sha256(str(html.get("path"))) != str(html.get("sha256") or ""):
        reasons.append("html_changed")
    for name in ("coverage", "design"):
        bound = snapshot.get(name) or {}
        if not bound.get("path") or _file_sha256(str(bound.get("path"))) != str(bound.get("sha256") or ""):
            reasons.append("%s_changed" % name)
    pdf = snapshot.get("pdf")
    if isinstance(pdf, dict) and pdf.get("path"):
        if _file_sha256(str(pdf.get("path"))) != str(pdf.get("sha256") or ""):
            reasons.append("pdf_changed")
    return reasons



def _latest_outline(project_id: str) -> Dict[str, Any]:
    folder = projects.project_dir(project_id) / "outlines"
    if not folder.exists():
        return {}
    rows = []
    for path in folder.glob("*.json"):
        data = _read_json(str(path))
        if data:
            data["_path"] = str(path)
            rows.append(data)
    if not rows:
        return {}
    rows.sort(key=lambda item: (item.get("status") == "confirmed", item.get("id", "")))
    return rows[-1]


def _deck_pages(project_id: str) -> List[Dict[str, Any]]:
    project = projects.load_project(project_id)
    paths = []
    last = project.get("last_deck") or {}
    for key in ("manifest",):
        if last.get(key):
            paths.append(str(last[key]))
    exports = projects.project_dir(project_id) / "exports"
    if exports.exists():
        paths.extend(str(path / "deck-review.json") for path in exports.glob("deck-*"))
    seen = set()
    for raw in paths:
        path = Path(raw)
        if not path.exists():
            continue
        if path.name == "manifest.json":
            manifest = _read_json(str(path))
            review_path = str((manifest.get("deck_review") or {}).get("path") or "")
            if review_path:
                path = Path(review_path)
        if not path.exists() or str(path) in seen:
            continue
        seen.add(str(path))
        data = _read_json(str(path))
        pages = (data.get("document") or {}).get("pages") or data.get("pages") or []
        if isinstance(pages, list) and pages:
            return [page for page in pages if isinstance(page, dict)]
    return []


def _facts(project_id: str) -> List[Dict[str, Any]]:
    return [row for row in projects.read_jsonl(project_id, "facts.jsonl") if isinstance(row, dict)]


def _matches(text: str, keywords: Sequence[str]) -> bool:
    body = _norm(text)
    return any(_norm(keyword) in body for keyword in keywords if _norm(keyword))


def _fact_matches(fact: Dict[str, Any], keywords: Sequence[str]) -> bool:
    return _matches(" ".join(str(fact.get(key) or "") for key in ("statement", "text", "note")), keywords)


def _section_text(section: Dict[str, Any]) -> str:
    return " ".join([str(section.get("heading") or ""), str(section.get("purpose") or ""),
                     " ".join(str(x) for x in section.get("key_points") or [])])


def _page_text(page: Dict[str, Any]) -> str:
    return " ".join([str(page.get("title") or ""), str(page.get("text") or ""),
                     str(page.get("claim") or ""), str(page.get("section") or "")])


def _page_intent(title: str, purpose: str = "") -> str:
    body = _norm(title + " " + purpose)
    if any(word in body for word in ("封面", "cover", "hero")):
        return "cover"
    if any(word in body for word in ("目录", "agenda", "contents")):
        return "agenda"
    if any(word in body for word in ("过渡", "transition", "section break", "章节")):
        return "transition"
    if any(word in body for word in ("附录", "appendix", "reference", "来源")):
        return "appendix"
    if any(word in body for word in ("problem", "问题", "缺口", "竞争", "护城河", "差异", "thesis", "论点", "why now")):
        return "argument"
    if any(word in body for word in ("市场", "数据", "指标", "财务", "经济", "规模", "market", "data", "economics", "business model", "商业模型", "单位经济")):
        return "data"
    if any(word in body for word in ("产品", "服务", "交付", "offering", "product", "portfolio")):
        return "product"
    if any(word in body for word in ("技术", "架构", "系统", "architecture", "technology")):
        return "architecture"
    if any(word in body for word in ("融资", "资金", "团队", "ask", "fundraising", "founder", "milestone")):
        return "ask"
    return "argument"


def _intent_from_role(role: str) -> str:
    return {
        "cover": "cover", "agenda": "agenda", "section": "transition",
        "argument": "argument", "evidence": "argument", "chart": "data",
        "decision": "ask", "appendix": "appendix",
    }.get(str(role or ""), "argument")


PDF_CHECK_SCHEMA = "folovo.pdf-check/1"
MEASUREMENT_SCHEMA = "folovo.measurements/1"
MEASUREMENT_SOURCE_SCHEMA = "folovo.measurement-source/1"


def _chrome_binary(explicit: str = "") -> str:
    candidates = [
        explicit,
        os.environ.get("FOLOVO_CHROME") or "",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chrome") or "",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise FileNotFoundError("找不到 Chrome/Chromium；用 FOLOVO_CHROME 指定，或安装 headless Chrome")


def parse_layout_dom(dom: str) -> List[Dict[str, Any]]:
    """Extract the layout rows a Folovo / My Taste creative shell writes."""
    match = re.search(r'data-deck-layout="([^"]*)"', dom or "")
    if not match:
        raise ValueError("DOM 里没有 data-deck-layout；这个 HTML 没有 Folovo/My Taste 测量运行时")
    raw = html_lib.unescape(match.group(1))
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows:
        raise ValueError("data-deck-layout 不是非空数组")
    return [row for row in rows if isinstance(row, dict)]


def measure_html(html_path: str, chrome: str = "", timeout: int = 60) -> Dict[str, Any]:
    """Measure a self-contained HTML deck with headless Chrome.

    This is deliberately a product-side measurement: the caller does not get to
    declare its own font size or fill. The HTML must carry the Folovo/My Taste
    measurement runtime (``data-deck-layout``).
    """
    path = Path(html_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError("HTML 不存在：%s" % path)
    browser = _chrome_binary(chrome)
    command = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--virtual-time-budget=4000", "--dump-dom", path.as_uri()]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if completed.returncode != 0:
        raise RuntimeError("headless Chrome 失败：%s" % (completed.stderr or completed.stdout)[-800:])
    rows = parse_layout_dom(completed.stdout)
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "schema": MEASUREMENT_SCHEMA,
        "source": {"schema": MEASUREMENT_SOURCE_SCHEMA, "kind": "browser",
                   "engine": "chrome-headless", "html": str(path),
                   "html_sha256": digest, "generated_at": iso(now_utc())},
        "pages": rows,
    }


def apply_measurements(result: Dict[str, Any], measurement: Dict[str, Any]) -> Dict[str, Any]:
    """Attach product-measured geometry to a design result's pages."""
    rows = {int(row.get("index")): row for row in measurement.get("pages") or []
            if isinstance(row, dict) and row.get("index") is not None}
    pages = [row for row in result.get("pages") or result.get("slides") or [] if isinstance(row, dict)]
    for offset, page in enumerate(pages, start=1):
        index = int(page.get("index") or offset)
        row = rows.get(index)
        if not row:
            continue
        geometry = row.get("geometry")
        if not isinstance(geometry, dict):
            try:
                geometry = {"x": row.get("left"), "y": row.get("top"),
                            "w": float(row.get("right") or 0) - float(row.get("left") or 0),
                            "h": float(row.get("bottom") or 0) - float(row.get("top") or 0)}
            except (TypeError, ValueError):
                geometry = None
        page["measurements"] = {
            "body_font_px": row.get("body_font_px"),
            "geometry": geometry,
            "fill": (geometry or {}).get("h"),
            "footer_top": row.get("footer_top"),
            "overflow": row.get("overflow"),
            "regions": row.get("regions"),
            "card_gap": row.get("card_gap"),
            "empty_blocks": row.get("empty_blocks"),
            "broken_media": row.get("broken_media"),
            "label": row.get("label"),
            "blocks": row.get("blocks"),
        }
    result["measurement_source"] = measurement.get("source") or {}
    return result


def _pdf_pages(pdf_path: str) -> Optional[List[str]]:
    """Extract page text when PyMuPDF is available; otherwise return None."""
    try:
        import fitz  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    try:
        document = fitz.open(pdf_path)
        return [page.get_text("text") or "" for page in document]
    except Exception:  # noqa: BLE001
        return None


def check_pdf(pdf_path: str, expect_pages: int = 0) -> Dict[str, Any]:
    path = Path(pdf_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError("PDF 不存在：%s" % path)
    pages = _pdf_pages(str(path))
    if pages is None:
        return {"schema": PDF_CHECK_SCHEMA, "pdf": str(path),
                "verdict": "UNCHECKED", "reason": "PyMuPDF 不可用；不能宣称 PDF 中文可读",
                "pages": 0, "cjk_chars": 0, "replacement_chars": 0, "empty_pages": []}
    text = "\n".join(pages)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    replacement = text.count("\ufffd")
    empty = [index for index, page in enumerate(pages, start=1) if not page.strip()]
    findings = []
    if expect_pages and len(pages) != expect_pages:
        findings.append("页数 %d != 期望 %d" % (len(pages), expect_pages))
    if cjk == 0:
        findings.append("PDF 没有可抽取的中文字符；可能是字体回退或纯图片 PDF")
    if replacement:
        findings.append("发现 %d 个替换字符（�）" % replacement)
    if empty:
        findings.append("空页：%s" % ", ".join(str(x) for x in empty))
    verdict = "FAIL" if findings else "PASS"
    return {
        "schema": PDF_CHECK_SCHEMA, "pdf": str(path), "verdict": verdict,
        "pages": len(pages), "cjk_chars": cjk, "replacement_chars": replacement,
        "empty_pages": empty, "findings": findings,
        "boundary": "只检查可抽取文字与空页；不证明排版、字体嵌入或视觉质量。",
    }


def delivery_required(project_id: str) -> Dict[str, Any]:
    """Whether this project needs the full delivery loop.

    Simple articles and one-off drafts should not be forced through coverage,
    spine, request, measure, check and ready. The gate is for professional
    decks and explicit design deliverables.
    """
    project = projects.load_project(project_id)
    platform = str(project.get("primary_platform") or "").lower()
    plan = project.get("production_plan") or {}
    constraints = project.get("constraints") or {}
    tier = str(plan.get("deck_tier") or "").lower()
    fmt = str(constraints.get("format") or "").lower()
    if platform in ("bp-deck", "deck", "pitch", "investor-bp"):
        return {"required": True, "reason": "platform=%s" % platform}
    if tier in ("creative", "professional"):
        return {"required": True, "reason": "deck_tier=%s" % tier}
    if fmt in ("deck", "design", "report", "bp"):
        return {"required": True, "reason": "format=%s" % fmt}
    return {"required": False, "reason": "文章/普通内容/草稿：不强制 professional delivery"}


def build_coverage(project_id: str, profile: str = "bp-investor") -> Dict[str, Any]:
    """Build the product's coverage checklist from facts, outline and deck pages.

    This is a producer-side checklist, not the evaluation gold. The evaluation
    must compare it to an independently written ``coverage-gold``.
    """
    project = projects.load_project(project_id)
    facts = _facts(project_id)
    outline = _latest_outline(project_id)
    sections = [row for row in outline.get("sections") or [] if isinstance(row, dict)]
    pages = _deck_pages(project_id)
    items = []
    for template in BP_COVERAGE:
        keywords = list(template.get("keywords") or [])
        evidence_ids = []
        for fact in facts:
            if _fact_matches(fact, keywords):
                fid = str(fact.get("id") or fact.get("fact_id") or "")
                if fid and fid not in evidence_ids:
                    evidence_ids.append(fid)
        matched_sections = [str(row.get("heading") or "") for row in sections if _matches(str(row.get("heading") or ""), keywords)]
        matched_pages = []
        for page in pages:
            if _matches(_page_text(page), keywords):
                matched_pages.append(int(page.get("index") or 0))
        status = "missing"
        if matched_pages and (evidence_ids or not template.get("required")):
            status = "covered"
        elif matched_pages or matched_sections or evidence_ids:
            status = "partial"
        items.append({
            "id": template["id"],
            "question": template["question"],
            "required": bool(template.get("required", True)),
            "must_include": list(template.get("must_include") or []),
            "status": status,
            "evidence_ids": evidence_ids[:8],
            "outline_sections": matched_sections,
            "pages": [page for page in matched_pages if page][:20],
            "omission_reason": "",
            "source": "bp-investor template + project facts/outline/pages (heuristic mapping)",
        })
    required = [row for row in items if row["required"]]
    covered = [row for row in required if row["status"] == "covered"]
    partial = [row for row in required if row["status"] == "partial"]
    data = {
        "schema": COVERAGE_SCHEMA,
        "project_id": project_id,
        "profile": profile,
        "items": items,
        "summary": {
            "required": len(required),
            "covered": len(covered),
            "partial": len(partial),
            "missing": len(required) - len(covered) - len(partial),
            "coverage_rate": round(len(covered) / max(1, len(required)), 3),
        },
        "boundary": "生产侧清单；评测必须另用独立的 coverage-gold 对照，不能自己出题自己判。",
    }
    _write(project_id, COVERAGE_FILE, data)
    projects.record_event(project_id, "content_coverage_built", {
        "profile": profile, "coverage_rate": data["summary"]["coverage_rate"]})
    return data


def check_coverage(project_id: str, gold_path: str) -> Dict[str, Any]:
    gold = _read_json(gold_path)
    current = projects.read_json(project_id, COVERAGE_FILE, {}) or build_coverage(project_id)
    gold_items = [row for row in gold.get("items") or [] if isinstance(row, dict) and row.get("required", True)]
    current_by_id = {str(row.get("id")): row for row in current.get("items") or [] if isinstance(row, dict)}
    rows = []
    for item in gold_items:
        cid = str(item.get("id") or "")
        got = current_by_id.get(cid, {})
        status = str(got.get("status") or "missing")
        rows.append({
            "id": cid,
            "question": item.get("question") or "",
            "status": status if status in ("covered", "partial", "missing") else "missing",
            "current_pages": got.get("pages") or [],
            "current_evidence": got.get("evidence_ids") or [],
            "omission_reason": got.get("omission_reason") or "",
            "gold_source": item.get("gold_source") or "",
        })
    covered = [row for row in rows if row["status"] == "covered"]
    partial = [row for row in rows if row["status"] == "partial"]
    missing = [row for row in rows if row["status"] == "missing"]
    data = {
        "schema": COVERAGE_CHECK_SCHEMA,
        "project_id": project_id,
        "gold": str(Path(gold_path).expanduser()),
        "rows": rows,
        "summary": {
            "required": len(rows),
            "covered": len(covered),
            "partial": len(partial),
            "missing": len(missing),
            "coverage_rate": round(len(covered) / max(1, len(rows)), 3),
        },
        "verdict": ("PASS" if not missing and not partial
                    else ("PARTIAL" if len(missing) + len(partial) <= 2 else "FAIL")),
        "missing_ids": [row["id"] for row in missing],
        "partial_ids": [row["id"] for row in partial],
        "source_digest": _content_revision(project_id),
        "coverage_digest": _sha(current),
        "boundary": "只对账清单；不证明页面上的论据成立。",
    }
    _write(project_id, COVERAGE_CHECK_FILE, data)
    projects.record_event(project_id, "coverage_checked", {
        "gold": data["gold"], "verdict": data["verdict"], "coverage_rate": data["summary"]["coverage_rate"]})
    return data


def build_spine(project_id: str) -> Dict[str, Any]:
    project = projects.load_project(project_id)
    outline = _latest_outline(project_id)
    sections = [row for row in outline.get("sections") or [] if isinstance(row, dict)]
    if not sections:
        # Fall back to the coverage questions so the spine is still explicit.
        coverage = projects.read_json(project_id, COVERAGE_FILE, {}) or build_coverage(project_id)
        sections = [{"heading": row.get("question") or row.get("id"),
                     "purpose": row.get("question") or "",
                     "key_points": row.get("must_include") or [],
                     "evidence_ids": row.get("evidence_ids") or []}
                    for row in coverage.get("items") or [] if isinstance(row, dict)]
    topic = projects.read_json(project_id, "topics.json", []) or []
    selected = next((row for row in topic if isinstance(row, dict) and row.get("selected")), None) if isinstance(topic, list) else None
    thesis = _text((selected or {}).get("title") or project.get("title") or "", 180)
    if not thesis:
        thesis = _text((project.get("seed") or {}).get("text") or "", 180)
    pages = _deck_pages(project_id)
    spine_sections = []
    flat_intents = []
    for index, section in enumerate(sections, start=1):
        heading = _text(section.get("heading") or f"Section {index}", 80)
        purpose = _text(section.get("purpose") or "", 200)
        key_points = [_text(x, 160) for x in section.get("key_points") or [] if _text(x)]
        claim = purpose or (key_points[0] if key_points else heading)
        evidence_ids = [str(x) for x in section.get("evidence_ids") or [] if str(x)]
        matched = []
        for page in pages:
            if _matches(_page_text(page), [heading] + key_points[:2]):
                matched.append(int(page.get("index") or 0))
        intent = _page_intent(heading, purpose)
        takeaway_required = bool(PAGE_INTENTS.get(intent, {}).get("takeaway_required"))
        row = {
            "id": f"S{index:02d}",
            "heading": heading,
            "purpose": purpose,
            "claim": claim,
            "evidence_ids": evidence_ids[:8],
            "key_points": key_points[:5],
            "pages": [p for p in matched if p][:20],
            "page_intent": intent,
            "takeaway_required": takeaway_required,
            "takeaway": claim if takeaway_required else "",
        }
        spine_sections.append(row)
        flat_intents.append({
            "page": index,
            "section": heading,
            "intent": intent,
            "takeaway_required": takeaway_required,
            "takeaway": claim if takeaway_required else "",
            "coverage_ids": [],
        })
    data = {
        "schema": SPINE_SCHEMA,
        "project_id": project_id,
        "thesis": thesis,
        "sections": spine_sections,
        "page_intents": flat_intents,
        "summary": {
            "sections": len(spine_sections),
            "takeaway_required": len([row for row in spine_sections if row["takeaway_required"]]),
            "pages_mapped": len([row for row in spine_sections if row["pages"]]),
        },
        "boundary": "主线由现有大纲/选题推出；没有大纲时退回 coverage 问题，不替用户发明商业判断。",
    }
    _write(project_id, SPINE_FILE, data)
    projects.record_event(project_id, "narrative_spine_built", {
        "sections": len(spine_sections), "pages_mapped": data["summary"]["pages_mapped"]})
    return data


def select_path(project_id: str) -> Dict[str, Any]:
    project = projects.load_project(project_id)
    platform = _norm(project.get("primary_platform") or "")
    constraints = project.get("constraints") or {}
    plan = project.get("production_plan") or {}
    hint = _norm(constraints.get("angle_hint") or "")
    format_name = _norm(constraints.get("format") or "")
    signals = []
    if platform in ("bp-deck", "deck", "pitch", "investor-bp"):
        signals.append("platform:" + platform)
    if _norm(plan.get("deck_tier") or "") in ("creative", "professional"):
        signals.append("deck_tier:" + _norm(plan.get("deck_tier")))
    if any(word in hint for word in ("设计", "品牌", "发布", "landing", "视觉", "动效")):
        signals.append("angle:design")
    if format_name in ("design", "deck", "landing"):
        signals.append("format:" + format_name)
    if platform in ("bp-deck", "deck", "pitch", "investor-bp") or "deck_tier:creative" in signals:
        path = "freeform"
        reason = "投资人/品牌 deck 需要视觉概念与自由版式；标准组件会压低表达上限。"
    elif platform in ("report", "newsletter", "board") or format_name in ("report", "analysis"):
        path = "hybrid"
        reason = "高信息密度报告需要稳定骨架，但关键页仍需自定义构图。"
    elif signals:
        path = "hybrid"
        reason = "存在设计/品牌信号，但没有明确的 deck 平台；先保留标准骨架和自定义关键页。"
    else:
        path = "standard"
        reason = "任务没有视觉概念或自由版式要求，优先复用结构 renderer。"
    data = {
        "schema": "folovo.production-path/1",
        "project_id": project_id,
        "path": path,
        "reason": reason,
        "signals": signals,
        "rules": PATH_RULES,
        "boundary": "路径是生产建议，不是质量结论；同一个任务可以因新证据重选。",
    }
    project["production_path"] = data
    projects.save_project(project)
    projects.record_event(project_id, "production_path_selected", {"path": path, "signals": signals})
    return data


def build_design_request(project_id: str, references_path: str = "") -> Dict[str, Any]:
    project = projects.load_project(project_id)
    coverage = projects.read_json(project_id, COVERAGE_FILE, {}) or build_coverage(project_id)
    spine = projects.read_json(project_id, SPINE_FILE, {}) or build_spine(project_id)
    path = select_path(project_id)
    platform_hint = str(project.get("primary_platform") or "")
    format_hint = "html-deck" if platform_hint in ("bp-deck", "deck", "pitch", "investor-bp") \
        else str((project.get("constraints") or {}).get("format") or platform_hint or "html-deck")
    design_plan = design_mod.plan_for_project(project, format_name=format_hint)
    creative_plan = {}
    last = project.get("last_deck") or {}
    if last.get("plan"):
        creative_plan = _read_json(str(last["plan"]))
    references = []
    raw_refs = _read_json(references_path) if references_path else {}
    if isinstance(raw_refs.get("references"), list):
        references = [row for row in raw_refs["references"] if isinstance(row, dict)]
    elif isinstance(raw_refs.get("visual_references"), list):
        references = [row for row in raw_refs["visual_references"] if isinstance(row, dict)]
    if not references:
        value = ((creative_plan.get("inputs") or {}).get("visual_references") or {}).get("value")
        if isinstance(value, list):
            references = [row for row in value if isinstance(row, dict)]
    cleaned = []
    for row in references:
        cleaned.append({
            "source": _text(row.get("source") or row.get("url") or "", 240),
            "type": _text(row.get("type") or "", 80),
            "use": _text(row.get("use") or "", 240),
            "analysis": _text(row.get("analysis") or row.get("extract") or "", 400),
            "license": _text(row.get("license") or "", 160),
            "image": _text(row.get("image") or row.get("path") or "", 240),
        })
    contract = creative_plan.get("contract") or {}
    data = {
        "schema": REQUEST_SCHEMA,
        "project_id": project_id,
        "goal": _text(project.get("title") or (project.get("seed") or {}).get("text") or "", 240),
        "audience": _text(project.get("audience") or "", 160),
        "path": path["path"],
        "path_reason": path["reason"],
        "theme": design_plan.get("theme") or design.DEFAULT_EDITORIAL_THEME,
        "design_plan": design_plan,
        "thesis": spine.get("thesis") or "",
        "coverage": {
            "summary": coverage.get("summary") or {},
            "items": [{"id": row.get("id"), "question": row.get("question"),
                       "required": row.get("required"), "status": row.get("status"),
                       "pages": row.get("pages") or []}
                      for row in coverage.get("items") or [] if isinstance(row, dict)],
        },
        "page_intents": spine.get("page_intents") or [],
        "sections": spine.get("sections") or [],
        "references": cleaned,
        "reference_requirement": {
            "min": 3,
            "recommended": 6,
            "max": 10,
            "note": "每条参考必须有来源、要借用的部分和使用边界；只有 URL 不算参考分析。",
        },
        "art_direction": {
            "concept": _text(contract.get("creative_concept") or "", 400),
            "motif": _text(contract.get("visual_motif") or "", 400),
            "register": _text(contract.get("emotional_register") or "", 200),
            "motion": _text(contract.get("motion_register") or "", 300),
        },
        "constraints": {
            "canvas": {"width": 1600, "height": 900},
            "formats": ["html", "pdf"],
            "language": project.get("language") or "zh",
            "must_not": ["不得编造数据、客户或业绩", "不得用图片暗示未证明的因果"],
        },
        "status": "ready_for_host" if cleaned else "pending_author",
        "boundary": "请求只定义要证明什么、用什么参考、走哪条路径；design_plan 是设计起点，不是审美结论，具体页面仍由宿主或共享 renderer 产出。",
    }
    data["digest"] = _sha({key: value for key, value in data.items() if key != "digest"})
    _write(project_id, REQUEST_FILE, data)
    projects.record_event(project_id, "design_request_built", {
        "path": data["path"], "references": len(cleaned), "status": data["status"]})
    return data


def _coverage_ids_for_page(page: Dict[str, Any]) -> List[str]:
    ids = [str(x) for x in page.get("coverage_ids") or [] if str(x)]
    if ids:
        return ids
    body = _norm(_page_text(page))
    hits = []
    for item in BP_COVERAGE:
        if _matches(body, item.get("keywords") or []):
            hits.append(item["id"])
    return hits


def check_design_result(project_id: str, result_path: str, measure: bool = False) -> Dict[str, Any]:
    request = projects.read_json(project_id, REQUEST_FILE, {}) or build_design_request(project_id)
    result = _read_json(result_path)
    if measure:
        html_path = str(result.get("html") or "")
        if not html_path:
            raise ValueError("--measure 需要结果里有 html 路径")
        result = apply_measurements(result, measure_html(html_path))
    findings: List[Dict[str, Any]] = []
    request_digest = str(request.get("digest") or "")
    actual_request_digest = _sha({key: value for key, value in request.items() if key != "digest"}) if request else ""
    if request_digest and request_digest != actual_request_digest:
        findings.append({"code": "design_request_changed", "severity": "error",
                         "detail": "design-request 在 check 前被修改；旧检查不再有效"})
    result_digest = str(result.get("design_request_digest") or "")
    if request_digest and result_digest and result_digest != request_digest:
        findings.append({"code": "design_request_digest_mismatch", "severity": "error",
                         "detail": "结果绑定的是另一版 design-request"})
    pages = [row for row in result.get("pages") or result.get("slides") or [] if isinstance(row, dict)]
    if not pages:
        review_path = str((result.get("deck_review") or {}).get("path") or "")
        if review_path:
            review = _read_json(review_path)
            pages = [row for row in (review.get("document") or {}).get("pages") or []
                     if isinstance(row, dict)]
            for page in pages:
                page.setdefault("intent", _intent_from_role(str(page.get("role") or "")))
                page.setdefault("takeaway", page.get("claim") or "")
                page.setdefault("coverage_ids", _coverage_ids_for_page(page))
    plan = request.get("design_plan") if isinstance(request.get("design_plan"), dict) else {}
    declared_theme = design_mod.normalize_theme(str(result.get("theme") or ""))
    planned_theme = design_mod.normalize_theme(str(plan.get("theme") or ""))
    if plan and declared_theme and declared_theme != planned_theme:
        findings.append({"code": "design_theme_mismatch", "severity": "warning",
                         "detail": "结果声明主题 %s，但 design_plan 选的是 %s" % (
                             declared_theme, planned_theme)})
    declared_primitives = [str(row) for row in result.get("design_primitives") or [] if str(row)]
    if plan and declared_primitives:
        planned = {str(row.get("id")) for row in plan.get("primitives") or [] if isinstance(row, dict)}
        unknown = [row for row in declared_primitives if row not in planned]
        if unknown:
            findings.append({"code": "design_primitive_unplanned", "severity": "warning",
                             "detail": "结果使用了计划外原语：%s" % ", ".join(unknown)})
    references = [row for row in result.get("references") or [] if isinstance(row, dict)]
    if not references:
        references = [row for row in request.get("references") or [] if isinstance(row, dict)]
    if len(references) < 3:
        findings.append({"code": "references_missing", "severity": "error",
                         "detail": "至少 3 条参考，当前 %d 条" % len(references)})
    weak = [row for row in references if not (row.get("analysis") or row.get("use") or row.get("extract"))]
    if weak:
        findings.append({"code": "reference_analysis_missing", "severity": "warning",
                         "detail": "%d 条参考只有来源，没有说明借用什么" % len(weak)})
    renderer = result.get("renderer")
    if not renderer:
        findings.append({"code": "renderer_missing", "severity": "error",
                         "detail": "结果没有记录 renderer 身份；无法复现或审计"})
    if not pages:
        findings.append({"code": "pages_missing", "severity": "error",
                         "detail": "结果没有 pages/slides"})
    intents = 0
    measured = 0
    covered_ids = set()
    for index, page in enumerate(pages, start=1):
        intent = str(page.get("intent") or page.get("page_intent") or "")
        if intent:
            intents += 1
        measurements = page.get("measurements") if isinstance(page.get("measurements"), dict) else {}
        body_font = page.get("body_font_px") or measurements.get("body_font_px")
        geometry = measurements.get("geometry") or page.get("geometry")
        fill = measurements.get("fill")
        if not fill and isinstance(geometry, dict):
            try:
                fill = float(geometry.get("h"))
            except (TypeError, ValueError):
                fill = None
        footer_top = measurements.get("footer_top") if measurements else page.get("footer_top")
        if measurements or page.get("geometry") or body_font:
            measured += 1
        page_ids = _coverage_ids_for_page(page)
        covered_ids.update(page_ids)
        visual = page.get("visual") if isinstance(page.get("visual"), dict) else {}
        if visual:
            missing = [key for key in ("subject", "carries", "source") if not _text(visual.get(key))]
            if missing:
                findings.append({"code": "visual_without_basis", "severity": "error", "page": index,
                                 "detail": "配图/图表缺少 %s；必须说明主体、承担哪个业务论点、来源" % "/".join(missing)})
            carries = str(visual.get("carries") or "")
            if carries and page_ids and carries not in page_ids:
                findings.append({"code": "visual_coverage_mismatch", "severity": "warning", "page": index,
                                 "detail": "配图声称承担 %s，但本页覆盖项是 %s" % (carries, ", ".join(page_ids))})
        elif page.get("image") or page.get("chart") or intent == "data":
            findings.append({"code": "visual_contract_missing", "severity": "warning", "page": index,
                             "detail": "有图/图表/数据页，但没有声明 subject/carries/source；无法判断与业务是否相关"})
        if body_font is not None and float(body_font) < 18:
            findings.append({"code": "type_below_floor", "severity": "error", "page": index,
                             "detail": "本页正文约 %spx，低于 1600 画布 18px 下限" % body_font})
        if intent not in ("cover", "agenda", "transition", "appendix") and fill is not None:
            try:
                if float(fill) < 0.5:
                    findings.append({"code": "page_underfilled", "severity": "error", "page": index,
                                     "detail": "本页内容只占画布高度 %.0f%%，低于 50%%" % (float(fill) * 100)})
            except (TypeError, ValueError):
                pass
        if measurements.get("overflow") is True or page.get("overflow") is True:
            findings.append({"code": "page_overflow", "severity": "error", "page": index,
                             "detail": "页面内容溢出画布"})
        if footer_top is not None and isinstance(geometry, dict):
            try:
                bottom = float(geometry.get("y") or 0) + float(geometry.get("h") or 0)
                if bottom > float(footer_top) + 0.02:
                    findings.append({"code": "footer_overlap", "severity": "error", "page": index,
                                     "detail": "正文底部 %.2f 压到页脚 %.2f" % (bottom, float(footer_top))})
            except (TypeError, ValueError):
                pass
        if intent in ("argument", "data", "product", "architecture", "ask"):
            if not (page.get("takeaway") or page.get("claim")):
                findings.append({"code": "page_takeaway_missing", "severity": "warning",
                                 "page": index, "detail": "该页意图需要一句可带走的判断"})
    required_ids = [str(row.get("id")) for row in request.get("coverage", {}).get("items") or []
                    if isinstance(row, dict) and row.get("required")]
    missing_ids = [cid for cid in required_ids if cid not in covered_ids]
    if missing_ids:
        findings.append({"code": "coverage_unmapped", "severity": "error",
                         "detail": "结果没有映射这些覆盖项：%s" % ", ".join(missing_ids)})
    if not measured:
        findings.append({"code": "measurements_missing", "severity": "unchecked",
                         "detail": "没有页面测量；不能判 PASS，只能 UNCHECKED"})
    if request.get("path") == "freeform" and not (result.get("motion") or any(page.get("motion") for page in pages)):
        findings.append({"code": "motion_missing", "severity": "warning",
                         "detail": "自由创意路径没有记录动效实现；若任务要求动效，需补证据"})
    if measured and not (result.get("measurement_source") or {}).get("kind"):
        findings.append({"code": "measurement_source_missing", "severity": "error",
                         "detail": "有 measurements 但没有声明来源；必须由 browser 测量并绑定 HTML hash"})
    html_path = str(result.get("html") or "")
    expected_hash = str(result.get("html_sha256") or "")
    actual_hash = ""
    if html_path:
        artifact = Path(html_path).expanduser()
        if not artifact.exists():
            findings.append({"code": "artifact_missing", "severity": "error",
                             "detail": "结果声明了 HTML，但文件不存在：%s" % html_path})
        else:
            actual_hash = "sha256:" + hashlib.sha256(artifact.read_bytes()).hexdigest()
            if expected_hash and actual_hash != expected_hash:
                findings.append({"code": "artifact_hash_mismatch", "severity": "error",
                                 "detail": "HTML 哈希与结果声明不一致；测量可能来自另一份文件"})
    else:
        findings.append({"code": "artifact_unbound", "severity": "warning",
                         "detail": "结果没有绑定实际 HTML；测量无法验证来源"})
    deck_review = result.get("deck_review") if isinstance(result.get("deck_review"), dict) else {}
    deck_doc = result.get("deck_document")
    if isinstance(deck_doc, str):
        loaded = _read_json(deck_doc)
        deck_doc = loaded.get("document") if isinstance(loaded.get("document"), dict) else loaded
    own_review = {}
    if isinstance(deck_doc, dict) and deck_doc:
        try:
            from . import deck as deck_mod
            own_review = deck_mod.run_deck_review(deck_doc)
        except Exception as exc:  # noqa: BLE001
            findings.append({"code": "deck_review_error", "severity": "error",
                             "detail": "共享 deck 审查无法运行：%s" % exc})
        else:
            doc_hash = str(deck_doc.get("html_sha256") or "")
            if doc_hash and actual_hash and doc_hash != actual_hash:
                findings.append({"code": "artifact_hash_mismatch", "severity": "error",
                                 "detail": "deck 文档绑定的 HTML 哈希与结果不一致"})
            if own_review.get("verdict") == "FAIL":
                findings.append({"code": "deck_review_failed", "severity": "error",
                                 "detail": "产品自己重跑 deck 审查为 FAIL：%s" % (own_review.get("counts") or {})})
            elif own_review.get("verdict") in ("UNCHECKED", "INDETERMINATE"):
                findings.append({"code": "deck_review_unchecked", "severity": "error",
                                 "detail": "deck 审查未完成：%s" % own_review.get("verdict")})
    elif deck_review.get("verdict") == "FAIL":
        findings.append({"code": "deck_review_failed", "severity": "error",
                         "detail": "宿主提交的机械审查为 FAIL：%s" % (deck_review.get("counts") or {})})
    else:
        findings.append({"code": "deck_review_missing", "severity": "error",
                         "detail": "没有可复核的 deck 文档；不能只交 verdict 或只交 HTML"})
    errors = [f for f in findings if f["severity"] == "error"]
    unchecked = [f for f in findings if f["severity"] == "unchecked"]
    verdict = "blocked" if errors else ("unchecked" if unchecked else "ready")
    data = {
        "schema": RESULT_CHECK_SCHEMA,
        "project_id": project_id,
        "result": str(Path(result_path).expanduser()),
        "request": str(_project_path(project_id, REQUEST_FILE)),
        "findings": findings,
        "summary": {
            "pages": len(pages),
            "intents": intents,
            "measured": measured,
            "references": len(references),
            "coverage_required": len(required_ids),
            "coverage_mapped": len(required_ids) - len(missing_ids),
        },
        "verdict": verdict,
        "deck_review": {"verdict": own_review.get("verdict"),
                        "counts": own_review.get("counts"),
                        "unchecked": own_review.get("unchecked") or []},
        "measurement_source": result.get("measurement_source") or {},
        "artifact": {
            "html": html_path,
            "html_sha256": actual_hash or expected_hash,
            "source": str(Path(result_path).expanduser()),
            "source_sha256": _file_sha256(result_path),
        },
        "request_digest": request_digest,
        "source_digest": _content_revision(project_id),
        "boundary": "只检查合同与测量；deck 审查由产品自己重跑，不信任宿主提交的 verdict；不判断构图、品牌或审美。",
    }
    _write(project_id, CHECK_FILE, data)
    projects.record_event(project_id, "design_result_checked", {
        "verdict": verdict, "pages": len(pages), "findings": len(findings)})
    return data


def delivery_state(project_id: str) -> Dict[str, Any]:
    data = projects.read_json(project_id, DELIVERY_FILE, {})
    if not isinstance(data, dict) or not data:
        data = {
            "schema": DELIVERY_SCHEMA,
            "project_id": project_id,
            "state": "draft",
            "required": delivery_required(project_id),
            "ready": None,
            "acceptance": None,
            "false_ready": False,
            "history": [],
        }
    elif data.get("state") in ("ready", "accepted") and (data.get("ready") or data["state"] == "ready"):
        stale = _ready_freshness(project_id, data)
        if stale:
            data["state"] += "_stale"
            data["stale_reasons"] = stale
    return data


def _save_delivery(project_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    data["updated_at"] = iso(now_utc())
    _write(project_id, DELIVERY_FILE, data)
    return data


def mark_ready(project_id: str, design_check_path: str = "") -> Dict[str, Any]:
    coverage_check = projects.read_json(project_id, COVERAGE_CHECK_FILE, {}) or {}
    design_check = (_read_json(design_check_path) if design_check_path
                    else projects.read_json(project_id, CHECK_FILE, {}) or {})
    data = delivery_state(project_id)
    previous = str(data.get("state") or "draft")
    now = iso(now_utc())
    content_revision = _content_revision(project_id)
    blockers = []
    if not coverage_check:
        blockers.append("没有 coverage_check；不能证明核心信息覆盖")
    elif coverage_check.get("verdict") != "PASS" or coverage_check.get("missing_ids") or coverage_check.get("partial_ids"):
        gaps = list(coverage_check.get("missing_ids") or []) + list(coverage_check.get("partial_ids") or [])
        blockers.append("coverage 未全部覆盖：%s" % ", ".join(gaps))
    pdf_check = projects.read_json(project_id, PDF_CHECK_FILE, {}) or {}
    if pdf_check and pdf_check.get("verdict") != "PASS":
        blockers.append("PDF 检查未通过：%s" % (pdf_check.get("findings") or pdf_check.get("reason") or pdf_check.get("verdict")))
    if not design_check:
        blockers.append("没有 design_check；不能证明参考、映射和测量")
    elif design_check.get("verdict") != "ready":
        blockers.append("design_check 不是 ready：%s" % design_check.get("verdict"))
    # A Ready must bind the checks, the content version and the delivered bytes.
    if coverage_check:
        bound = str(coverage_check.get("source_digest") or "")
        if bound and bound != content_revision:
            blockers.append("coverage_check 绑定的是旧内容版本；重新运行 coverage-check")
    request = projects.read_json(project_id, REQUEST_FILE, {}) or {}
    request_digest = str(request.get("digest") or "")
    if request_digest and _sha({key: value for key, value in request.items()
                                if key != "digest"}) != request_digest:
        blockers.append("design_request 在检查后被修改；旧检查不再有效")
    artifact = design_check.get("artifact") or {} if design_check else {}
    html_path = str(artifact.get("html") or "")
    html_hash = str(artifact.get("html_sha256") or "")
    if design_check:
        if not html_path or not html_hash:
            blockers.append("design_check 没有绑定实际 HTML 与哈希；重新运行 check")
        elif _file_sha256(html_path) != html_hash:
            blockers.append("HTML 在 design_check 之后发生变化；重新运行 check")
        design_source = str(design_check.get("source_digest") or "")
        if design_source and design_source != content_revision:
            blockers.append("design_check 绑定的是旧内容版本；重新运行 check")
        design_request = str(design_check.get("request_digest") or "")
        if request_digest and design_request and design_request != request_digest:
            blockers.append("design_check 绑定的是另一版 design_request")
    formats = _required_formats(project_id)
    pdf_snapshot = None
    if "pdf" in formats:
        if not pdf_check:
            blockers.append("项目要求 PDF 交付，但没有 pdf_check")
        elif pdf_check.get("verdict") != "PASS":
            blockers.append("项目要求 PDF 交付，但 pdf_check 未通过")
        else:
            pdf_path = str(pdf_check.get("pdf") or "")
            pdf_hash = _file_sha256(pdf_path)
            if not pdf_path or not pdf_hash:
                blockers.append("项目要求 PDF 交付，但 PDF 文件不存在或为空")
            else:
                pdf_snapshot = {"path": pdf_path, "sha256": pdf_hash}
    if blockers:
        data["state"] = "blocked"
        data["blockers"] = blockers
        _save_delivery(project_id, data)
        projects.append_jsonl(project_id, EVENTS_FILE, {
            "schema": "folovo.delivery-event/1", "project_id": project_id,
            "from": previous, "to": "blocked", "actor": "folovo",
            "reason": "; ".join(blockers)[:400], "at": now,
        })
        projects.record_event(project_id, "delivery_blocked", {"blockers": blockers})
        ovo_telemetry.emit(
            "capability.blocked", task_id=projects.content_task_id(project_id),
            run_id=projects.content_task_id(project_id), status="blocked",
            error_code="delivery_blocked", product_event="content.delivery.blocked",
            details={"stage_id": "delivery", "reason_code": "delivery_blocked"})
        return {"ok": False, "state": "blocked", "blockers": blockers, "delivery": data}
    coverage_path = str(_project_path(project_id, COVERAGE_CHECK_FILE))
    design_path = str(Path(design_check_path).expanduser()) if design_check_path else str(_project_path(project_id, CHECK_FILE))
    project = projects.load_project(project_id)
    snapshot = {
        "project_id": project_id,
        "at": now,
        "project_revision": int(project.get("host_context_revision") or 0),
        "content_revision": content_revision,
        "coverage": {
            "path": coverage_path,
            "sha256": _file_sha256(coverage_path),
            "verdict": coverage_check.get("verdict"),
            "source_digest": str(coverage_check.get("source_digest") or ""),
        },
        "design": {
            "path": design_path,
            "sha256": _file_sha256(design_path),
            "verdict": design_check.get("verdict"),
            "artifact_sha256": html_hash,
            "request_digest": request_digest,
        },
        "html": {"path": html_path, "sha256": html_hash},
        "pdf": pdf_snapshot,
        "required_formats": formats,
        "acceptance": None,
    }
    data["state"] = "ready"
    data["blockers"] = []
    data["ready"] = {
        "at": now,
        "coverage_check": coverage_path,
        "design_check": design_path,
        "coverage_rate": (coverage_check.get("summary") or {}).get("coverage_rate"),
        "design_verdict": design_check.get("verdict"),
        "snapshot": snapshot,
    }
    data["history"] = list(data.get("history") or []) + [{"state": "ready", "at": now}]
    _save_delivery(project_id, data)
    projects.append_jsonl(project_id, EVENTS_FILE, {
        "schema": "folovo.delivery-event/1", "project_id": project_id,
        "from": previous, "to": "ready", "actor": "folovo",
        "reason": "coverage PASS + design ready; delivery snapshot bound",
        "artifact": html_path, "artifact_sha256": html_hash, "at": now,
        "snapshot": snapshot,
    })
    projects.record_event(project_id, "delivery_ready", data["ready"])
    ovo_telemetry.emit(
        "delivery.ready", task_id=projects.content_task_id(project_id),
        run_id=projects.content_task_id(project_id), status="pending",
        product_status="ready", product_event="content.delivery.ready",
        details={"stage_id": "delivery", "artifact_type": "deck",
                 "artifact_format": (formats[0] if formats else "html")})
    return {"ok": True, "state": "ready", "delivery": data}


def record_acceptance(project_id: str, accepted: bool, actor: str,
                      reason: str = "", artifact: str = "",
                      modified: bool = False,
                      allow_exception: bool = False) -> Dict[str, Any]:
    if not actor.strip():
        raise ValueError("actor 不能为空：Ready 是产品判断，Accepted 必须有真实的人或使用记录")
    data = delivery_state(project_id)
    previous = str(data.get("state") or "draft")
    snapshot = ((data.get("ready") or {}).get("snapshot") or {})
    expected_hash = str((snapshot.get("html") or {}).get("sha256") or "")
    artifact_hash = _file_sha256(artifact) if artifact else ""
    blockers: List[str] = []
    if accepted and previous != "ready":
        blockers.append("not_ready:%s" % previous)
    if accepted and artifact and expected_hash and artifact_hash != expected_hash:
        blockers.append("artifact_changed_since_ready")
    if blockers and not allow_exception:
        return {"ok": False, "state": previous, "blockers": blockers,
                "hint": "人工例外采用必须显式 allow_exception 并写 reason；不会记为专业质量通过"}
    if blockers and not reason.strip():
        raise ValueError("人工例外接受必须写 reason")
    now = iso(now_utc())
    event = {
        "schema": "folovo.delivery-event/1",
        "project_id": project_id,
        "from": previous,
        "to": "accepted" if accepted else "rejected",
        "actor": actor.strip(),
        "reason": _text(reason, 400),
        "artifact": str(Path(artifact).expanduser()) if artifact else "",
        "artifact_sha256": artifact_hash or expected_hash,
        "snapshot_sha256": _sha(snapshot) if snapshot else "",
        "exception": bool(blockers),
        "exception_reasons": blockers,
        "direct": bool(accepted and not modified and not blockers and previous == "ready"),
        "at": now,
    }
    projects.append_jsonl(project_id, EVENTS_FILE, event)
    data["state"] = event["to"]
    data["acceptance"] = event
    data["false_ready"] = bool(not accepted and previous == "ready")
    if snapshot:
        ready = dict(data.get("ready") or {})
        ready["acceptance"] = {
            "actor": event["actor"], "at": now,
            "artifact_sha256": event["artifact_sha256"],
            "direct": event["direct"],
        }
        data["ready"] = ready
    data["history"] = list(data.get("history") or []) + [{"state": event["to"], "at": now}]
    _save_delivery(project_id, data)
    projects.record_event(project_id, "delivery_" + event["to"], event)
    ovo_telemetry.emit(
        "delivery.accepted" if accepted else "delivery.rejected",
        task_id=projects.content_task_id(project_id),
        run_id=projects.content_task_id(project_id), status="completed",
        product_status="accepted" if accepted else "rejected",
        product_event="content.delivery." + event["to"],
        details={"stage_id": "acceptance", "artifact_type": "deck",
                 "rejection_category": "user_rejected" if not accepted else "accepted"})
    return {"ok": True, "state": data["state"], "false_ready": data["false_ready"],
            "exception": event["exception"], "direct": event["direct"], "delivery": data}


def false_ready_summary() -> Dict[str, Any]:
    rows = []
    direct_total = 0
    for project in projects.list_projects():
        pid = str(project.get("id") or "")
        events = projects.read_jsonl(pid, EVENTS_FILE)
        ready = [e for e in events if e.get("to") == "ready"]
        rejected = [e for e in events if e.get("to") == "rejected"]
        accepted = [e for e in events if e.get("to") == "accepted"]
        false_ready = [e for e in rejected if e.get("from") == "ready"]
        direct = [e for e in accepted if e.get("direct") is True]
        direct_total += len(direct)
        reviewed = len(rejected) + len(accepted)
        pending = max(0, len(ready) - reviewed)
        rows.append({
            "project_id": pid, "ready": len(ready), "rejected": len(rejected),
            "accepted": len(accepted),
            "false_ready": len(false_ready), "false_ready_events": false_ready,
            "pending": pending,
            "pending_rate": round(pending / len(ready), 3) if ready else None,
            "reviewed_error_rate": round(len(false_ready) / reviewed, 3) if reviewed else None,
            "direct_adoption_rate": round(len(direct) / len(accepted), 3) if accepted else None,
        })
    total_ready = sum(row["ready"] for row in rows)
    total_false = sum(row["false_ready"] for row in rows)
    total_rejected = sum(row["rejected"] for row in rows)
    total_accepted = sum(row["accepted"] for row in rows)
    total_reviewed = total_rejected + total_accepted
    total_pending = max(0, total_ready - total_reviewed)
    return {
        "schema": "folovo.false-ready/1",
        "projects": rows,
        "summary": {
            "ready": total_ready,
            "rejected": total_rejected,
            "accepted": total_accepted,
            "false_ready": total_false,
            "rate": round(total_false / total_reviewed, 3) if total_reviewed else 0.0,
            "reviewed_error_rate": round(total_false / total_reviewed, 3) if total_reviewed else None,
            "pending": total_pending,
            "pending_rate": round(total_pending / total_ready, 3) if total_ready else None,
            "direct_adoption_rate": round(direct_total / total_accepted, 3) if total_accepted else None,
        },
        "boundary": "只统计用户明确评价过的 Ready；没有用户反馈不计为正确交付，直接采用率只认已接受记录。",
    }
