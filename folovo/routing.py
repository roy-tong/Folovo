"""按意图给内容任务分轻重：润色/观点/热点/深度文章/报告/BP。

为什么单独一层
--------------
同一套七步流程套在「顺手润色一段话」和「写一份调研报告」上，重的那头会被
轻活拖慢，轻的那头会被重活的证据门槛卡死。这一层只回答两件事：**这是什么
活**、**这类活至少要做到什么**。

边界
----
路由给的是下限和默认档位，不是质量结论。它可以被显式 ``--intent`` 覆盖；
覆盖后仍然走同一套质量门，不因为「反正是热点」就放过未证实的断言。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

SCHEMA = "folovo.production-plan/1"
DEFAULT_INTENT = "article"

BOUNDARY = "路由只决定下限与默认档位；是否可发布仍由质量门和人工审批决定"

# 六类生产意图。evidence 是「开工下限」，不是「够了就算好」。
PLANS: Dict[str, Dict[str, Any]] = {
    "polish": {
        "label": "润色改写",
        "weight": "light",
        "summary": "已有原文，只改表达：不改事实、不改结论、不新增观点。",
        "evidence": {"min_external_items": 0, "min_independent_sources": 0,
                     "official_required": False},
        "required_stages": ["intake", "draft", "review", "export"],
        "optional_stages": ["research", "topics", "outline", "deck"],
        "deck_tier": "structural-draft",
        "effort": "小时级",
        "notes": "没有原文就先要原文；不接受「凭印象润色」。",
    },
    "take": {
        "label": "观点评论",
        "weight": "light",
        "summary": "一个有立场的判断，配最少但真实的依据。",
        "evidence": {"min_external_items": 2, "min_independent_sources": 2,
                     "official_required": False},
        "required_stages": ["intake", "topics", "draft", "review", "export"],
        "optional_stages": ["research", "outline", "deck"],
        "deck_tier": "structural-draft",
        "effort": "半天级",
        "notes": "观点可以强，事实不能软；每条断言都要能落到证据编号。",
    },
    "news": {
        "label": "热点快评",
        "weight": "light",
        "summary": "先把发生了什么说准，再给判断；时效优先，证据够用就发。",
        "evidence": {"min_external_items": 2, "min_independent_sources": 1,
                     "official_required": False},
        "required_stages": ["intake", "draft", "review", "export"],
        "optional_stages": ["research", "topics", "outline", "deck"],
        "deck_tier": "structural-draft",
        "effort": "小时级",
        "notes": "热点容易只剩情绪；把「已证实 / 未证实」分开写。",
    },
    "article": {
        "label": "深度文章",
        "weight": "standard",
        "summary": "默认档：证据账本 → 选题 → 大纲 → 成稿 → 质量门。",
        "evidence": {"min_external_items": 4, "min_independent_sources": 3,
                     "official_required": "by_seed_type"},
        "required_stages": ["intake", "research", "topics", "outline", "draft",
                            "review", "export"],
        "optional_stages": ["deck"],
        "deck_tier": "structural-draft",
        "effort": "天级",
        "notes": "这是当前默认口径；改它等于改所有未声明意图的项目。",
    },
    "report": {
        "label": "调研报告",
        "weight": "heavy",
        "summary": "要有覆盖度：来源结构、缺口和反方观点都得交代。",
        "evidence": {"min_external_items": 8, "min_independent_sources": 5,
                     "official_required": True},
        "required_stages": ["intake", "research", "topics", "outline", "draft",
                            "review", "export", "deck"],
        "optional_stages": [],
        "deck_tier": "professional",
        "effort": "周级",
        "notes": "报告的价值在覆盖度和缺口说明；没有官方来源就写明缺口，不要绕过。",
    },
    "deck": {
        "label": "方案 / BP",
        "weight": "heavy",
        "summary": "先有证据，再有叙事；演示稿与成稿同一套事实。",
        "evidence": {"min_external_items": 6, "min_independent_sources": 4,
                     "official_required": True},
        "required_stages": ["intake", "research", "topics", "outline", "draft",
                            "review", "export", "deck"],
        "optional_stages": [],
        "deck_tier": "professional",
        "effort": "周级",
        "notes": "对外方案默认走专业版演示稿；创意版要 My Taste Creative Direction 并人工签核。",
    },
}

# 关键词是下限识别，不是分类器；拿不准就落到默认档（深度文章）。
CUES: List[Dict[str, Any]] = [
    {"intent": "polish", "weight": 3,
     "words": ("润色", "改写", "改一下", "帮我改", "顺一顺", "校对", "措辞", "polish", "rephrase")},
    {"intent": "deck", "weight": 3,
     "words": ("bp", "商业计划", "路演", "提案", "方案", "演示", "ppt", "pitch", "slides", "deck")},
    {"intent": "report", "weight": 3,
     "words": ("报告", "调研", "白皮书", "盘点", "行业研究", "report", "survey")},
    # 新闻类只认「时间压力」信号；「发布会/翻车」是题材，归 seed_type 管，不算意图。
    {"intent": "news", "weight": 2,
     "words": ("热点", "突发", "刚刚", "刷屏", "热搜", "时效", "trending", "breaking")},
    {"intent": "take", "weight": 2,
     "words": ("观点", "我觉得", "我的看法", "评论", "评价一下", "立场", "take")},
]


def plan(intent: str = DEFAULT_INTENT) -> Dict[str, Any]:
    """取一类意图的生产计划；认不出的按默认档，并标明回落。"""
    key = str(intent or "").strip().lower()
    fallback = key not in PLANS
    body = dict(PLANS[DEFAULT_INTENT if fallback else key])
    body["intent"] = DEFAULT_INTENT if fallback else key
    body["schema"] = SCHEMA
    if fallback:
        body["fallback_from"] = key
    body["boundary"] = BOUNDARY
    return body


def classify(text: str, seed_type: str = "", goal: str = "") -> Dict[str, Any]:
    """按关键词给一个意图；拿不准就返回默认档并说明为什么没定。"""
    haystack = " ".join(str(part or "") for part in (text, goal)).lower()
    scores: Dict[str, int] = {}
    hits: Dict[str, List[str]] = {}
    for cue in CUES:
        for word in cue["words"]:
            if word and word in haystack:
                scores[cue["intent"]] = scores.get(cue["intent"], 0) + int(cue["weight"])
                hits.setdefault(cue["intent"], []).append(word)
    if not scores:
        return {"intent": DEFAULT_INTENT, "label": PLANS[DEFAULT_INTENT]["label"],
                "weight": PLANS[DEFAULT_INTENT]["weight"], "confidence": "low",
                "reasons": ["没有命中任何意图关键词；按默认档（深度文章）走"],
                "seed_type": seed_type or "unknown"}
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    intent = ranked[0][0]
    tied = [name for name, score in ranked if score == ranked[0][1]]
    confidence = "low" if len(tied) > 1 else ("high" if ranked[0][1] >= 3 else "medium")
    reasons = [f"命中「{word}」→ {PLANS[intent]['label']}" for word in hits.get(intent, [])[:3]]
    if len(tied) > 1:
        reasons.append("多个意图同分：" + " / ".join(PLANS[name]["label"] for name in tied)
                       + "；按名称排序取第一个，请显式 --intent 确认")
    return {"intent": intent, "label": PLANS[intent]["label"],
            "weight": PLANS[intent]["weight"], "confidence": confidence,
            "reasons": reasons, "seed_type": seed_type or "unknown"}


def for_project(project: Dict[str, Any]) -> Dict[str, Any]:
    """项目当前按哪一类意图生产；没声明就用默认档，不猜。"""
    declared = str(project.get("intent") or "").strip().lower()
    if declared in PLANS:
        body = plan(declared)
        body["declared"] = True
        return body
    body = plan(DEFAULT_INTENT)
    body["declared"] = False
    return body


def apply(project: Dict[str, Any], intent: Optional[str] = None) -> Dict[str, Any]:
    """把意图与生产计划写进项目；显式意图优先，其次按种子内容识别。"""
    if intent and str(intent).strip().lower() in PLANS:
        chosen = plan(intent)
        decision = {"intent": chosen["intent"], "label": chosen["label"],
                    "weight": chosen["weight"], "confidence": "declared",
                    "reasons": ["用户显式指定意图"], "seed_type": project.get("seed_type", "")}
    else:
        decision = classify(
            str((project.get("seed") or {}).get("text") or ""),
            seed_type=str(project.get("seed_type") or ""),
            goal=str(project.get("audience") or ""),
        )
        chosen = plan(decision["intent"])
    project["intent"] = chosen["intent"]
    project["intent_decision"] = decision
    project["production_plan"] = chosen
    return chosen


def thresholds(project: Dict[str, Any]) -> Dict[str, Any]:
    """证据门槛：按意图取，向下兼容 seed_type 的官方来源要求。"""
    body = for_project(project)
    evidence = body.get("evidence") or {}
    official = evidence.get("official_required")
    if official == "by_seed_type":
        from .research import OFFICIAL_REQUIRED_TYPES  # 延迟导入，避免循环
        official = str(project.get("seed_type") or "") in OFFICIAL_REQUIRED_TYPES
    return {
        "intent": body["intent"],
        "label": body.get("label", ""),
        "min_external_items": int(evidence.get("min_external_items") or 0),
        "min_independent_sources": int(evidence.get("min_independent_sources") or 0),
        "official_required": bool(official),
        "boundary": BOUNDARY,
    }


def summary(project: Dict[str, Any]) -> Dict[str, Any]:
    """给宿主看的紧凑视图：意图、下限、必做阶段、默认演示稿档位。"""
    body = for_project(project)
    return {
        "schema": SCHEMA,
        "intent": body["intent"],
        "label": body.get("label", ""),
        "weight": body.get("weight", ""),
        "declared": bool(body.get("declared")),
        "summary": body.get("summary", ""),
        "required_stages": list(body.get("required_stages") or []),
        "optional_stages": list(body.get("optional_stages") or []),
        "deck_tier": body.get("deck_tier", "structural-draft"),
        "effort": body.get("effort", ""),
        "notes": body.get("notes", ""),
        "thresholds": thresholds(project),
        "decision": project.get("intent_decision") or {},
        "boundary": BOUNDARY,
    }


def normalize(value: str) -> str:
    key = str(value or "").strip().lower()
    return key if key in PLANS else ""


def intents() -> List[str]:
    return list(PLANS)
