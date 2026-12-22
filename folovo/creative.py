"""F-01：把 My Taste 的 Creative Direction 真正接进 Folovo 的创意档。

模块声明的输入是 business_goal / audience / fact_pack / visual_references，
输出是 creative_contract / art_direction / scene_plan / visual_qa_contract。
Folovo 能把前三个输入从项目数据里如实取到，也能把 scene_plan 从**既有页序**推出来；
概念、母题、艺术指导和视觉参考必须由宿主按模块指令撰写——机器不代填，也不自判审美通过。

所以这里的「调用」是：读模块清单与它的验收评分表，生成一份带来源的创意规划，
把还需人写的字段逐条列出来（`pending`），宿主提交时按同一份规划校验。
模块不在时调用方照旧降到专业版并如实报告，本模块不参与降级判断。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

SCHEMA = "folovo.creative-plan/1"

MODULE = "creative_direction"

#: 模块 contract 规定的最少/最多视觉参考数（assets/contracts/creative-direction.md §3）
REFERENCE_MIN = 3
REFERENCE_MAX = 5

BOUNDARY = (
    "创意规划只填有来源的字段；概念、母题、艺术指导、视觉参考由宿主按模块指令撰写，"
    "机器不代填，也不因为功能测试通过就宣布审美通过"
)

#: 模块 contract §1/§2 里必须有人写、Folovo 不能替写的字段
AUTHORED_FIELDS = (
    "decision",
    "single_minded_proposition",
    "desired_belief",
    "creative_concept",
    "visual_motif",
    "emotional_register",
    "art_direction",
    "density_curve",
    "motion_register",
)

#: 模块声明的输出（规划里各自的落地位置）
OUTPUTS = {
    "creative_contract": "contract",
    "art_direction": "contract",
    "scene_plan": "scene_plan",
    "visual_qa_contract": "visual_qa_contract",
}

SCORECARD = Path("assets") / "qa-scorecard.md"
VISUAL_QA_REFERENCE = Path("references") / "deck-visual-qa.md"


def _text(value: Any, limit: int = 160) -> str:
    got = re.sub(r"\s+", " ", str(value or "")).strip()
    return got[:limit]


def _read(home: Optional[str], relative: Path) -> str:
    if not home:
        return ""
    path = Path(str(home)) / relative
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def hard_failures(home: Optional[str]) -> Dict[str, Any]:
    """读模块评分表的「硬失败」清单——验收条目来自模块，不由 Folovo 自己发明。"""
    text = _read(home, SCORECARD)
    items: List[str] = []
    if text:
        blocked = False
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("## "):
                blocked = "硬失败" in stripped
                continue
            if blocked and stripped.startswith("- ["):
                body = re.sub(r"^- \[[^\]]*\]\s*", "", stripped)
                body = _text(body, 200)
                if body:
                    items.append(body)
    reason = "" if items else "读不到 My Taste 的 qa-scorecard.md 硬失败清单"
    return {"source": str(SCORECARD), "items": items, "reason": reason}


def visual_qa_contract(home: Optional[str]) -> Dict[str, Any]:
    """视觉验收合同：条目来自模块评分表，一律 unchecked；功能测试不产生审美结论。"""
    found = hard_failures(home)
    items = [{"id": "hard-%02d" % index, "criterion": text, "status": "unchecked"}
             for index, text in enumerate(found["items"], start=1)]
    reference = _read(home, VISUAL_QA_REFERENCE)
    return {
        "source": found["source"],
        "reference_read": bool(reference),
        "items": items,
        "mechanical": [{
            "check": "numbers_traceable",
            "covers": "硬失败里的「无编造数据」只做数字比对；来源真实性仍需人工复核",
            "status": "pending",
        }],
        "status": "unchecked",
        "reason": found["reason"],
        "note": "功能测试只能做机械比对；审美、连续性和演示体验必须按模块要求看实际渲染后人工签核",
    }


def _slide_title(slide: Dict[str, Any]) -> str:
    data = slide.get("data") or {}
    return _text(data.get("title") or data.get("statement") or slide.get("component"), 60)


def scenes(slides: Sequence[Dict[str, Any]],
           outline: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """把既有页序切成 Scene：按业务节次分，不按「背景/分析/结论」分。

    分镜规则要求每个 Scene 2–4 页；这里不改页序来凑数，切不出来就写进 warnings。
    """
    sections = [row for row in (outline or {}).get("sections") or [] if isinstance(row, dict)][:6]
    headings = [_text(row.get("heading"), 40) for row in sections]
    groups: List[List[Dict[str, Any]]] = []
    current: List[Dict[str, Any]] = []
    for index, slide in enumerate(slides, start=1):
        eyebrow = str((slide.get("data") or {}).get("eyebrow") or "")
        if eyebrow.startswith("论证 ") and current:
            groups.append(current)
            current = []
        current.append({"index": index, "slide": slide})
        if len(current) >= 4:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    # 收尾只剩一页时并回上一场：一页不构成 Scene
    if len(groups) > 1 and len(groups[-1]) == 1:
        groups[-2].extend(groups.pop())

    plan: List[Dict[str, Any]] = []
    warnings: List[str] = []
    for number, group in enumerate(groups, start=1):
        titles = [_slide_title(row["slide"]) for row in group]
        matched = [heading for heading in headings if heading and heading in titles]
        evidence: List[str] = []
        for row in group:
            for fact in (row["slide"].get("data") or {}).get("facts") or []:
                fact_id = str(fact.get("id") or "")
                if fact_id and fact_id != "—" and fact_id not in evidence:
                    evidence.append(fact_id)
        size = len(group)
        if size < 2 or size > 4:
            warnings.append("S%d 有 %d 页，超出分镜 2–4 页要求" % (number, size))
        plan.append({
            "scene": "S%d" % number,
            "pages": titles,
            "slide_range": [group[0]["index"], group[-1]["index"]],
            "entry_question": (matched[0] if matched else _text(titles[0], 40)),
            "sections": matched,
            "evidence_ids": evidence,
            "landing": {"value": "", "status": "pending_author",
                        "why": "每场要落到一个判断；判断由宿主按证据写，规划不代填"},
        })
    return {"scenes": plan, "warnings": warnings, "slide_count": len(slides)}


def build_plan(
    *,
    home: Optional[str] = None,
    module: Optional[Dict[str, Any]] = None,
    business_goal: str = "",
    audience: str = "",
    facts: Optional[Sequence[Dict[str, Any]]] = None,
    gaps: Optional[Sequence[str]] = None,
    slides: Optional[Sequence[Dict[str, Any]]] = None,
    outline: Optional[Dict[str, Any]] = None,
    closing_statement: str = "",
) -> Dict[str, Any]:
    """按模块声明的输入/输出生成创意规划：能填的填来源，填不了的标 pending_author。"""
    fact_rows = [row for row in facts or [] if isinstance(row, dict)]
    fact_ids = [str(row.get("fact_id") or row.get("id") or "")
                for row in fact_rows if str(row.get("fact_id") or row.get("id") or "")]
    plan_slides = list(slides or [])
    scene_body = scenes(plan_slides, outline)

    contract: Dict[str, Any] = {
        "business_objective": {"value": _text(business_goal), "status": "filled",
                               "source": "项目标题 / 本次材料要推动的结果"},
        "audience": {"value": _text(audience), "status": "filled" if _text(audience) else "pending_author",
                     "source": "项目记录的读者与场景"},
        "proof_gaps": {"value": [_text(row, 120) for row in gaps or []], "status": "filled",
                       "source": "coverage.json 的未覆盖缺口；不补假证据"},
        "visual_references": {"value": [], "status": "pending_author",
                             "source": "宿主查到的真实视觉参考",
                             "requirement": "至少 %d 个、最多 %d 个，写明来源、类型、使用边界和要提取的部分"
                                            % (REFERENCE_MIN, REFERENCE_MAX)},
    }
    for name in AUTHORED_FIELDS:
        contract[name] = {"value": "", "status": "pending_author",
                          "source": "按模块 %s 的指令撰写" % MODULE}

    pending = [name for name, row in contract.items() if row["status"] != "filled"]

    return {
        "schema": SCHEMA,
        "module": {
            "name": MODULE,
            "version": _text((module or {}).get("module_version") or (module or {}).get("version"), 40),
            "manifest_version": _text((module or {}).get("manifest_version"), 40),
            "module_version": _text((module or {}).get("module_version") or (module or {}).get("version"), 40),
            "entry": str((module or {}).get("entry") or ""),
            "inputs": list((module or {}).get("inputs") or []),
            "outputs": list((module or {}).get("outputs") or []),
            "manifest_sha256": str((module or {}).get("manifest_sha256") or ""),
            "entry_sha256": str((module or {}).get("entry_sha256") or ""),
            "executables": [dict(row) for row in (module or {}).get("executables") or []
                            if isinstance(row, dict)],
        },
        "inputs": {
            "business_goal": {"value": _text(business_goal), "status": "filled"},
            "audience": {"value": _text(audience), "status": "filled" if _text(audience) else "pending_author"},
            "fact_pack": {"value": len(fact_rows), "ids": fact_ids[:40], "status": "filled",
                          "source": "facts.jsonl；事实与引语原样带出"},
            "visual_references": contract["visual_references"],
        },
        "contract": contract,
        "scene_plan": {
            "scenes": scene_body["scenes"],
            "warnings": scene_body["warnings"],
            "slide_count": scene_body["slide_count"],
            "note": "分镜从既有页序推出，不改页序；每场落地判断仍由宿主写；证据边界只放最后一页",
        },
        "closing": {"value": _text(closing_statement), "status": "filled" if _text(closing_statement) else "pending_author"},
        # 页面合同先于设计交给宿主：缺页标人对不上页，缺文字块判不出压字，
        # 缺 metric 读者读不懂数字。这里是要求，不是待作者填的字段。
        "page_contract": {
            "schema": "ovo.deck-review/1",
            "required_per_page": ["label", "metrics", "blocks"],
            "label": "页面右下角实际印出的页标；评审用它报页码，不用数组下标",
            "metrics": "每个醒目数字一条：value + unit（数的量）、label（数的是什么）、"
                       "scope（总体/分母与时间范围）、source",
            "blocks": "浏览器实测的文字块位置（0–1 归一化坐标，含 parent 与字号）；"
                      "Folovo 测量运行时会写入 window.__deckLayout",
            "measured_by": "delivery measure / delivery audit / 浏览器读取 data-deck-layout",
            "visual_assets": "优先嵌入真实产品照片、实拍样例帧、图表与结构图；避免连续 3 页纯文字排布",
            "disclosure_redline": "对外/Pre-NDA 材料需先定保密红线词表（料号/成本/未公开客户/内部编号），导出后跑 delivery audit --redline",
            "executive_hygiene": "决策汇报保持单一主口径；风险与止损只放收尾 1 页（已有解法 + 需决策方支持），不连铺多页风险",
            "tracks": "多赛道商务 deck 可在页面声明 track（如 common/film/embodied/llm），内置壳自动提供切赛道抽页与导出当前 PDF",
            "design_systems": "优先使用 3 套时尚/建筑/展陈反 AI 味体系（gallery-monolith / runway-monochrome / maison-oxblood，0px 锐角 + 1px 裁切线 + 无框交互器），总计内置 39 套跨界美学体系、8 大风格原型与 11 种建筑级页面路线（含 gallery_spread / exhibition_grid）",
            "anti_ai_slop": "禁止向用户给出「松针绿+象牙白+琥珀金 vs 曜石黑+霓虹青暗房」二选一；禁用圆角套娃卡片、满屏 999px 胶囊标签、毛玻璃、暗场径向光晕与 AI 蓝紫渐变",
            "failure_modes": {
                "label": "人和机器各说一套页码，返工先花在对页上",
                "blocks": "两块文字叠在左下角，整页并集仍然看着正常",
                "metrics": "「5,000 万次」「98%」没有说清数的是什么",
                "redline": "对外 deck 残留料号、BOM 或内部编号（如 MTG-01/N58）",
                "risk_overuse": "末尾连铺多页风险与止损门，分散高管对核心决策的注意力",
                "ai_slop": "套用松针绿编辑风/曜石霓虹暗房风、圆角套娃卡片或带阴影胶囊交互器，缺乏时尚与建筑设计辨识度",
            },
        },
        "visual_qa_contract": visual_qa_contract(home),
        "pending": pending,
        "status": "pending_author" if pending else "ready_for_host",
        "boundary": BOUNDARY,
    }


def check_response(plan: Dict[str, Any], response: Dict[str, Any]) -> Dict[str, Any]:
    """按同一份规划校验宿主提交：缺什么就报什么，不补默认值。"""
    if not isinstance(response, dict):
        raise ValueError("creative response must be an object")
    contract = plan.get("contract") or {}
    filled: Dict[str, Any] = {}
    for name in AUTHORED_FIELDS:
        value = _text(response.get(name), 240)
        if value:
            filled[name] = value
    concept = filled.get("creative_concept") or _text(response.get("concept"), 240)
    if not concept:
        raise ValueError("creative response needs a concept（contract.creative_concept）")
    references = [row for row in response.get("visual_references") or [] if isinstance(row, dict)]
    if len(references) < REFERENCE_MIN or len(references) > REFERENCE_MAX:
        raise ValueError("creative response needs %d–%d visual references（模块 contract §3 的边界）"
                         % (REFERENCE_MIN, REFERENCE_MAX))
    clean_refs = []
    for index, row in enumerate(references, start=1):
        source = _text(row.get("source"), 200)
        if not source:
            raise ValueError("visual reference #%d 缺少来源" % index)
        use = _text(row.get("use") or row.get("extract"), 200)
        if not use:
            raise ValueError("visual reference #%d 缺少「要提取什么」" % index)
        clean_refs.append({"source": source, "use": use,
                           "type": _text(row.get("type"), 40),
                           "license": _text(row.get("license"), 60)})
    slides = [row for row in response.get("slides") or [] if isinstance(row, dict)]
    if not slides or any(not str(row.get("html") or "").strip() for row in slides):
        raise ValueError("creative response needs non-empty free-form slides")
    open_fields = [name for name in plan.get("pending") or [] if name not in filled]
    return {"concept": concept, "filled": filled, "visual_references": clean_refs,
            "open_fields": open_fields, "contract": contract}
