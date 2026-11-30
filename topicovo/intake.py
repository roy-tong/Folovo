from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional

from . import store
from .projects import (
    add_assumption,
    append_jsonl,
    load_project,
    read_json,
    save_project,
    set_status,
    write_json,
)
from .normalize import clean_text

PLATFORM_LABELS = {
    "wechat": "公众号",
    "xiaohongshu": "小红书",
    "zhihu": "知乎",
    "x": "X / Twitter",
    "blog": "博客/官网",
    "newsletter": "Newsletter",
    "linkedin": "LinkedIn",
    "video": "视频脚本",
}

DEFAULT_LENGTH = {
    "wechat": 3000,
    "xiaohongshu": 600,
    "zhihu": 2500,
    "x": 1200,
    "blog": 3000,
    "newsletter": 1200,
    "linkedin": 1200,
    "video": 1200,
}

QUESTIONS: Dict[str, Dict[str, Any]] = {
    "q_seed_type": {
        "id": "q_seed_type",
        "question": "我先确认一下：你给的是哪一类？",
        "why": "事件、产品、公司、文章和模糊想法的找料路径不同；类型不同，选题也会不同。",
        "type": "single_select",
        "options": [
            {"value": "event", "label": "一个事件", "hint": "发布会、事故、政策、比赛等"},
            {"value": "product", "label": "一个产品", "hint": "产品名、型号、功能"},
            {"value": "company", "label": "一家公司", "hint": "公司名、业务、融资"},
            {"value": "article", "label": "一篇文章/链接", "hint": "URL、文本、文件"},
            {"value": "text", "label": "一个想法/随机文本", "hint": "一段话、一个念头"},
        ],
        "default": "text",
        "allow_skip": False,
        "examples": ["你也可以直接说：这是一个发布会翻车事件"],
    },
    "q_platform": {
        "id": "q_platform",
        "question": "这篇主要发在哪？",
        "why": "平台决定长度、开头、结构和语气；公众号和小红书几乎是两种写法。",
        "type": "single_select",
        "options": [
            {"value": "wechat", "label": "公众号", "hint": "1500–4000 字，深度、结构、引用"},
            {"value": "xiaohongshu", "label": "小红书", "hint": "300–800 字，钩子、短段、标签"},
            {"value": "zhihu", "label": "知乎", "hint": "1500–4000 字，论证、反方、引用"},
            {"value": "x", "label": "X / Twitter", "hint": "5–12 条 thread"},
            {"value": "blog", "label": "博客/官网", "hint": "2000–5000 字，SEO"},
            {"value": "newsletter", "label": "Newsletter", "hint": "800–1500 字，摘要 + items"},
            {"value": "linkedin", "label": "LinkedIn", "hint": "800–1500 字，专业、克制"},
            {"value": "video", "label": "视频脚本", "hint": "3–5 分钟，口播 + 画面"},
        ],
        "default": "wechat",
        "allow_skip": True,
        "examples": ["不知道就先按公众号 3000 字走，后面可以再改小红书"],
    },
    "q_goal": {
        "id": "q_goal",
        "question": "你想写成什么？",
        "why": "分析、快讯、评测、观点和公司观察的结构不同；先定目标，选题才不会散。",
        "type": "single_select",
        "options": [
            {"value": "analysis", "label": "分析/深度解读", "hint": "为什么、机制、影响"},
            {"value": "brief", "label": "快讯/简报", "hint": "发生了什么、关键数字"},
            {"value": "review", "label": "产品评测/对比", "hint": "能力、价格、竞品"},
            {"value": "opinion", "label": "观点/评论", "hint": "一个判断 + 证据"},
            {"value": "profile", "label": "公司/人物观察", "hint": "业务、历史、竞争"},
        ],
        "default": "analysis",
        "allow_skip": True,
        "examples": ["默认按分析写；如果你只想发快讯，选 brief"],
    },
    "q_audience": {
        "id": "q_audience",
        "question": "你希望谁看完？",
        "why": "读者决定背景补多少、术语用多深、结论落到哪。",
        "type": "single_select",
        "options": [
            {"value": "AI 从业者与科技读者", "label": "AI 从业者/科技读者", "hint": "懂基础概念，想看判断"},
            {"value": "B 端决策者", "label": "B 端决策者", "hint": "关心取舍、成本、落地"},
            {"value": "投资者", "label": "投资者", "hint": "关心市场、竞争、财务"},
            {"value": "泛科技读者", "label": "泛科技读者", "hint": "需要更多背景"},
            {"value": "普通用户", "label": "普通用户", "hint": "少术语、多类比"},
        ],
        "default": "AI 从业者与科技读者",
        "allow_skip": True,
        "examples": ["如果是给老板看，选 B 端决策者"],
    },
    "q_length": {
        "id": "q_length",
        "question": "大概写多长？",
        "why": "长度影响研究深度和每节证据量；太短装不下论证，太长容易水。",
        "type": "single_select",
        "options": [
            {"value": "short", "label": "短", "hint": "约 800–1200 字"},
            {"value": "medium", "label": "中", "hint": "约 2000–3000 字"},
            {"value": "long", "label": "长", "hint": "约 4000–6000 字"},
        ],
        "default": "medium",
        "allow_skip": True,
        "examples": ["不知道就按平台默认"],
    },
    "q_angle": {
        "id": "q_angle",
        "question": "有没有你想切的角度？",
        "why": "同样的材料可以写成复盘、影响分析、对比或观点；你的角度会优先。",
        "type": "text",
        "options": [],
        "default": "",
        "allow_skip": True,
        "examples": ["比如：从预期管理角度写；或者：只写对中小团队的影响"],
    },
}

CORE_ORDER = ["q_seed_type", "q_platform", "q_goal", "q_audience", "q_length", "q_angle"]


def _answers(project: Dict[str, Any]) -> Dict[str, Any]:
    return project.setdefault("intake", {}).setdefault("answers", {})


def _is_answered(project: Dict[str, Any], qid: str) -> bool:
    answers = _answers(project)
    return qid in answers


def _missing(project: Dict[str, Any]) -> List[str]:
    missing = []
    if project.get("seed_type") in ("", "unknown", None):
        missing.append("q_seed_type")
    if not project.get("primary_platform"):
        missing.append("q_platform")
    constraints = project.get("constraints") or {}
    if not constraints.get("format"):
        missing.append("q_goal")
    if not project.get("audience"):
        missing.append("q_audience")
    if not constraints.get("length"):
        missing.append("q_length")
    if not constraints.get("angle_hint"):
        missing.append("q_angle")
    return missing


def next_questions(project: Dict[str, Any], limit: int = 3) -> List[Dict[str, Any]]:
    missing = [qid for qid in CORE_ORDER if qid in _missing(project) and not _is_answered(project, qid)]
    cards = []
    for qid in missing[:limit]:
        card = dict(QUESTIONS[qid])
        card["project_id"] = project["id"]
        card["status"] = "pending"
        cards.append(card)
    return cards


def _default_for(project: Dict[str, Any], qid: str) -> Any:
    card = QUESTIONS[qid]
    value = card.get("default", "")
    if qid == "q_length":
        platform = project.get("primary_platform") or "wechat"
        return DEFAULT_LENGTH.get(platform, 3000)
    return value


def _normalize_value(qid: str, raw: Any, project: Dict[str, Any]) -> Any:
    value = str(raw or "").strip()
    if value in ("随便", "你定", "都行", "any", "随便你", "default"):
        return _default_for(project, qid)
    if qid == "q_length":
        mapping = {"short": 1000, "medium": 2500, "long": 5000}
        if value in mapping:
            return mapping[value]
        try:
            return int(value)
        except ValueError:
            return _default_for(project, qid)
    if qid == "q_platform":
        value = value.lower()
        if value in ("twitter", "x/twitter"):
            value = "x"
    return value


def _apply_answer(project: Dict[str, Any], qid: str, value: Any, source: str = "user") -> None:
    if qid == "q_seed_type":
        project["seed_type"] = str(value)
    elif qid == "q_platform":
        platform = str(value)
        project["primary_platform"] = platform
        project["platforms"] = [platform]
        constraints = project.setdefault("constraints", {})
        if not constraints.get("length"):
            constraints["length"] = DEFAULT_LENGTH.get(platform, 3000)
    elif qid == "q_goal":
        project.setdefault("constraints", {})["format"] = str(value)
    elif qid == "q_audience":
        project["audience"] = str(value)
    elif qid == "q_length":
        project.setdefault("constraints", {})["length"] = int(value)
    elif qid == "q_angle":
        project.setdefault("constraints", {})["angle_hint"] = str(value)
    project.setdefault("intake", {})["questions_asked"] = int(project["intake"].get("questions_asked", 0)) + (1 if source == "user" else 0)


def record_answer(project_id: str, question_id: str, value: Any, source: str = "user") -> Dict[str, Any]:
    project = load_project(project_id)
    if question_id not in QUESTIONS:
        raise ValueError(f"unknown question: {question_id}")
    normalized = _normalize_value(question_id, value, project)
    used_default = str(value).strip() in ("随便", "你定", "都行", "any", "随便你", "default") or source == "default"
    _apply_answer(project, question_id, normalized, source)
    project.setdefault("intake", {}).setdefault("answers", {})[question_id] = normalized
    if used_default:
        add_assumption(project, f"{QUESTIONS[question_id]['question']} 采用默认：{normalized}", source="default")
    if not _missing(project):
        project["intake"]["status"] = "ready"
    save_project(project)
    append_jsonl(project_id, "conversation.jsonl", {"type": "answer", "question_id": question_id, "value": normalized, "source": source})
    conn = store.connect(None)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO content_questions (project_id, question_id, status, data) VALUES (?, ?, ?, ?)",
            (project_id, question_id, "answered", json.dumps(QUESTIONS[question_id], ensure_ascii=False)),
        )
        conn.execute(
            "INSERT OR REPLACE INTO content_answers (project_id, question_id, value, source, created_at) VALUES (?, ?, ?, ?, ?)",
            (project_id, question_id, str(normalized), source, project.get("updated_at", "")),
        )
        conn.commit()
    finally:
        conn.close()
    return {"project": project, "next_questions": next_questions(project), "task_card": build_task_card(project)}


def apply_defaults(project_id: str) -> Dict[str, Any]:
    project = load_project(project_id)
    defaults = {
        "q_seed_type": project.get("seed_type") if project.get("seed_type") not in ("", "unknown", None) else "text",
        "q_platform": project.get("primary_platform") or "wechat",
        "q_goal": (project.get("constraints") or {}).get("format") or "analysis",
        "q_audience": project.get("audience") or "AI 从业者与科技读者",
        "q_length": (project.get("constraints") or {}).get("length") or DEFAULT_LENGTH.get(project.get("primary_platform") or "wechat", 3000),
        "q_angle": (project.get("constraints") or {}).get("angle_hint") or "",
    }
    for qid, value in defaults.items():
        if not _is_answered(project, qid):
            project = record_answer(project_id, qid, value, source="default")["project"]
    project = load_project(project_id)
    project["intake"]["status"] = "ready"
    save_project(project)
    add_assumption(project, "使用默认任务参数；可在任务卡中修改。", source="default")
    return project


def build_task_card(project: Dict[str, Any]) -> Dict[str, Any]:
    constraints = project.get("constraints") or {}
    seed = project.get("seed") or {}
    summary = clean_text(seed.get("text") or project.get("title") or "", 160)
    missing = [qid for qid in _missing(project) if not _is_answered(project, qid)]
    return {
        "project_id": project["id"],
        "title": project.get("title", ""),
        "seed_type": project.get("seed_type", ""),
        "seed_summary": summary,
        "platform": project.get("primary_platform") or "wechat",
        "audience": project.get("audience") or "AI 从业者与科技读者",
        "length": int(constraints.get("length") or DEFAULT_LENGTH.get(project.get("primary_platform") or "wechat", 3000)),
        "format": constraints.get("format") or "analysis",
        "angle_hint": constraints.get("angle_hint") or "",
        "assumptions": (project.get("intake") or {}).get("assumptions", []),
        "missing": missing,
        "status": "ready" if not missing else "needs_answers",
        "next": "confirm_task" if not missing else "answer_questions",
    }


def confirm_task(project_id: str) -> Dict[str, Any]:
    project = load_project(project_id)
    missing = [qid for qid in _missing(project) if not _is_answered(project, qid)]
    if missing:
        raise ValueError("还有未回答的问题：" + ", ".join(missing))
    project.setdefault("intake", {})["status"] = "confirmed"
    if project.get("status") in ("created", "intake"):
        project["status"] = "researching"
    save_project(project)
    card = build_task_card(project)
    write_json(project_id, "task_card.json", card)
    return card


def task_card(project_id: str) -> Dict[str, Any]:
    project = load_project(project_id)
    card = build_task_card(project)
    write_json(project_id, "task_card.json", card)
    return card
