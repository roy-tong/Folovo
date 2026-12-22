"""Product-side design planning for Folovo delivery.

Why this module exists
----------------------
My Taste already owns the tokens, themes and renderer. Folovo owns the task
contract: what is being delivered, to whom, and which design mechanisms are
appropriate. Without that contract the host has to choose a theme and a pile
of effects from memory, which is how a deck ends up with ten unrelated ideas.

This module does not render and does not judge taste. It selects a small,
reviewable set of design primitives from ``design_primitives.json`` and hands
them to the host or renderer. The plan is a starting point; visual QA and human
acceptance still decide whether the result is good.

Four questions (Folovo AGENTS.md):
- Host alone: it can write CSS, but not a stable product-side design contract.
- Existing tool: My Taste has tokens/components, not a task-to-primitive plan.
- Open source: no standard planner for this product's delivery vocabulary.
- Differentiation: the mapping from task type to proof/process primitives is
  Folovo's own judgment; keep it in the product, not in each prompt.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import editorial_policy, knowledge

PLAN_SCHEMA = "folovo.design-plan/1"
REGISTRY_SCHEMA = "folovo.design-primitives/1"
REGISTRY_FILE = Path(__file__).with_name("design_primitives.json")

def _load_shared_themes() -> tuple:
    mod = knowledge._load("design_systems")
    if mod is not None and hasattr(mod, "DESIGN_SYSTEMS"):
        return tuple(mod.DESIGN_SYSTEMS.keys())
    return (
        "gallery-monolith", "runway-monochrome", "maison-oxblood",
        "cloud-teal", "mocha-lacquer", "obsidian-signal", "future-dusk",
        "terracotta-atelier", "klein-editorial", "executive-editorial",
        "venture-narrative", "product-minimalism", "technical-precision",
        "research-intelligence", "brand-keynote", "cyber-mint",
        "matcha-coral", "butter-cobalt", "acid-noir",
    )


THEMES = _load_shared_themes()


def _load_shared_aliases() -> Dict[str, str]:
    base = {
        "light": "executive-editorial", "dark": "brand-keynote", "swiss": "klein-editorial",
        "luxury": "mocha-lacquer", "hardware": "obsidian-signal", "dusk": "future-dusk",
        "warm": "terracotta-atelier", "teal": "cloud-teal", "mint": "cyber-mint",
        "cyber": "cyber-mint", "optical": "cyber-mint", "matcha": "matcha-coral",
        "coral": "matcha-coral", "consumer": "matcha-coral", "butter": "butter-cobalt",
        "cobalt": "butter-cobalt", "saas": "butter-cobalt", "acid": "acid-noir",
        "agent": "acid-noir", "crypto": "acid-noir", "vc": "venture-narrative",
        "board": "executive-editorial",
        "monolith": "gallery-monolith", "gallery": "gallery-monolith",
        "runway": "runway-monochrome", "monochrome": "runway-monochrome",
        "maison": "maison-oxblood", "oxblood": "maison-oxblood",
    }
    mod = knowledge._load("design_systems")
    if mod is not None and hasattr(mod, "THEME_ALIASES"):
        base.update(mod.THEME_ALIASES)
    return base


THEME_ALIASES = _load_shared_aliases()


def normalize_theme(value: str) -> str:
    raw = str(value or "").strip().lower()
    return THEME_ALIASES.get(raw, raw)


THEME_BY_TASK = {
    "editorial": "executive-editorial",
    "business": "venture-narrative",
    "product": "product-minimalism",
    "technical": "technical-precision",
    "research": "research-intelligence",
    "brand": "brand-keynote",
    "luxury": "mocha-lacquer",
    "hardware": "obsidian-signal",
    "ai_frontier": "future-dusk",
    "humanities": "terracotta-atelier",
    "swiss": "klein-editorial",
    "bio_tech": "cloud-teal",
    "monograph": "gallery-monolith",
    "exhibition": "runway-monochrome",
    "atelier": "maison-oxblood",
}

#: Base primitives that every substantial deliverable can use.
BASE = (
    "type.display-scale",
    "layout.editorial-split",
    "narrative.proof-sequence",
    "data.metric-register",
    "motion.reveal-stagger",
)

ADD_BY_TASK = {
    "editorial": (),
    "business": ("layout.bento-proof", "narrative.process-flow"),
    "product": ("visual.material-frame", "visual.ambient-light", "motion.tab-morph"),
    "technical": ("narrative.process-flow", "visual.hairline-grid"),
    "research": ("visual.hairline-grid", "layout.bento-proof"),
    "brand": ("visual.ambient-light", "motion.scroll-pin"),
    "luxury": ("visual.material-frame", "layout.bento-proof"),
    "hardware": ("visual.material-frame", "visual.hairline-grid", "motion.tab-morph"),
    "ai_frontier": ("visual.ambient-light", "visual.hairline-grid", "narrative.process-flow"),
    "humanities": ("layout.bento-proof",),
    "swiss": ("visual.hairline-grid", "layout.bento-proof"),
    "bio_tech": ("visual.hairline-grid", "layout.bento-proof"),
    "monograph": ("visual.hairline-grid",),
    "exhibition": ("visual.hairline-grid",),
    "atelier": ("visual.hairline-grid",),
}

MOTION_PREFIX = "motion."
VISUAL_PREFIX = "visual."
WEB_ONLY = {"motion.scroll-pin"}
MAX_PRIMITIVES = 8
MIN_PRIMITIVES = 4

MONOGRAPH_WORDS = (
    "画册", "展陈", "美术馆", "建筑", "静奢", "策展",
    "monograph", "lookbook", "the row", "celine", "kinfolk", "cereal",
)
EXHIBITION_WORDS = (
    "先锋", "时装", "走秀", "解构", "海报", "粗野", "时装周", "杂志版式",
    "runway", "avant-garde", "margiela", "acne", "032c", "brutalist", "poster", "awwwards",
)
LUXURY_WORDS = (
    "高定", "奢品", "奢侈品", "珠宝", "卡地亚", "爱马仕", "波尔多", "家族办公室",
    "couture", "luxury",
)
ATELIER_WORDS = (
    "工坊", "手作", "酒红", "匠人", "定制工坊", "atelier", "maison", "oxblood", "bespoke",
)
HUMANITIES_WORDS = (
    "人文", "出版", "书籍", "画廊", "油画", "艺术", "美学",
)
HARDWARE_WORDS = (
    "硬件", "芯片", "传感器", "摄像头", "360", "光学", "无人机", "可穿戴",
    "hardware", "silicon", "chip", "sensor", "camera", "lidar",
)
AI_FRONTIER_WORDS = (
    "大模型", "多模态", "前沿ai", "前沿模型", "agi", "llm", "foundation model",
    "ai frontier", "reasoning model", "scaling law",
)
SWISS_WORDS = (
    "瑞士", "网格系统", "包豪斯", "国际主义", "克莱因蓝",
    "swiss", "bauhaus", "klein", "typographic grid",
)
BIO_TECH_WORDS = (
    "生物", "医药", "医疗", "基因", "临床", "生命科学",
    "biotech", "bio-tech", "genomics", "clinical", "pharma", "healthcare",
)
PRODUCT_WORDS = (
    "汽车", "机器人", "具身", "设备", "耳机", "软件产品", "saas",
    "robot", "device", "electric vehicle", "product launch",
)
BRAND_WORDS = (
    "发布", "品牌", "launch", "brand", "keynote", "campaign", "发布会",
)
TECHNICAL_WORDS = (
    "架构", "工作流", "协议", "infra", "agent", "技术方案", "系统设计",
    "architecture", "workflow", "protocol",
)


def load_registry(path: Optional[str] = None) -> Dict[str, Any]:
    """Load and structurally validate the primitive registry."""
    source = Path(path).expanduser() if path else REGISTRY_FILE
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("design primitive registry unavailable: %s" % exc)
    if not isinstance(data, dict) or data.get("schema") != REGISTRY_SCHEMA:
        raise ValueError("design primitive registry has unexpected schema")
    primitives = data.get("primitives")
    if not isinstance(primitives, list) or not primitives:
        raise ValueError("design primitive registry has no primitives")
    seen = set()
    for row in primitives:
        if not isinstance(row, dict) or not row.get("id"):
            raise ValueError("design primitive without id")
        if row["id"] in seen:
            raise ValueError("duplicate design primitive: %s" % row["id"])
        seen.add(row["id"])
    return data


def _index(registry: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {str(row["id"]): row for row in registry.get("primitives") or []}


def normalize_format(value: str) -> str:
    raw = str(value or "").strip().lower()
    if raw in ("bp", "bp-deck", "deck", "pitch", "slides", "investor-bp"):
        return "html-deck"
    if raw in ("html", "landing", "web", "design"):
        return "html"
    if raw in ("pptx", "ppt"):
        return "pptx"
    if raw in ("doc", "docx", "word"):
        return "docx"
    if raw in ("pdf", "report", "analysis"):
        return "pdf"
    return "html-deck"


def infer_task_type(project: Dict[str, Any], signals: Optional[Sequence[str]] = None) -> str:
    """Infer the delivery scene, not the topic. Unknown falls back to editorial."""
    project = project if isinstance(project, dict) else {}
    signals = [str(row).lower() for row in (signals or [])]
    plan = project.get("production_plan") if isinstance(project.get("production_plan"), dict) else {}
    intent = str(plan.get("intent") or "").strip().lower()
    platform = str(project.get("primary_platform") or "").strip().lower()
    constraints = project.get("constraints") if isinstance(project.get("constraints"), dict) else {}
    format_name = str(constraints.get("format") or "").strip().lower()
    hint = str(constraints.get("angle_hint") or "").strip().lower()
    seed = project.get("seed") if isinstance(project.get("seed"), dict) else {}
    text = " ".join([
        str(project.get("title") or ""),
        str(seed.get("text") or ""),
        hint,
    ]).lower()

    if any(word in text for word in MONOGRAPH_WORDS):
        return "monograph"
    if any(word in text for word in EXHIBITION_WORDS):
        return "exhibition"
    if any(word in text for word in ATELIER_WORDS):
        return "atelier"
    if any(word in text for word in LUXURY_WORDS):
        return "luxury"
    if any(word in text for word in SWISS_WORDS):
        return "swiss"
    if any(word in text for word in BIO_TECH_WORDS):
        return "bio_tech"
    if any(word in text for word in HARDWARE_WORDS):
        return "hardware"
    if any(word in text for word in AI_FRONTIER_WORDS):
        return "ai_frontier"
    if any(word in text for word in PRODUCT_WORDS):
        return "product"
    if any(word in text for word in BRAND_WORDS):
        return "brand"
    if any(word in text for word in HUMANITIES_WORDS):
        return "humanities"
    if intent == "report" or platform == "report":
        return "research"
    if intent == "deck" or platform in ("bp-deck", "pitch", "investor-bp"):
        return "business"
    if any(word in text for word in TECHNICAL_WORDS):
        return "technical"
    if format_name in ("landing", "design") or "format:landing" in signals:
        return "product"
    return "editorial"


def choose_theme(task_type: str, requested: str = "") -> str:
    raw = normalize_theme(requested)
    if raw in THEMES:
        return raw
    return THEME_BY_TASK.get(str(task_type or "").lower(), "executive-editorial")


def theme_spec(theme: str) -> Dict[str, Any]:
    """Return full curated visual system (palette, typography, motif, chart series)."""
    chosen = normalize_theme(theme) or "cloud-teal"
    mod = knowledge._load("design_systems")
    if mod is not None:
        return mod.get_theme(chosen)
    return {"id": chosen, "name": chosen, "polarity": "light", "motif": "optical-axis",
            "colors": {"bg": "#F0EEE9", "surface": "#FAF9F5", "ink": "#152326",
                       "muted": "#4C5E61", "accent": "#1F5F63", "accent_2": "#B86B43", "line": "#D3D6D0"}}


def list_themes() -> List[Dict[str, Any]]:
    mod = knowledge._load("design_systems")
    if mod is not None:
        return mod.list_themes()
    return [theme_spec(name) for name in THEMES]


def recommend_design(
    *,
    industry: str = "",
    purpose: str = "",
    audience: str = "",
    text: str = "",
    requested_theme: str = "",
) -> Dict[str, Any]:
    """Recommend palette, dual-polarity rhythm & alternatives by industry and purpose."""
    mod = knowledge._load("design_systems")
    if mod is not None and hasattr(mod, "recommend_design_system"):
        return mod.recommend_design_system(
            industry=industry,
            purpose=purpose,
            audience=audience,
            text=text,
            requested_theme=requested_theme,
        )
    chosen = choose_theme("business", requested_theme)
    return {
        "industry_detected": "general",
        "purpose": purpose or "deck",
        "theme": chosen,
        "hero_theme": chosen,
        "content_theme": chosen,
        "rhythm": "editorial-contrast",
        "alternatives": [],
        "rationale": "fallback theme selection",
        "spec": theme_spec(chosen),
    }


def _supports(primitive: Dict[str, Any], renderer_key: str) -> bool:
    value = str((primitive.get("renderers") or {}).get(renderer_key, "none")).lower()
    return bool(value) and value != "none"


def _ordered_ids(task_type: str, format_name: str, signals: Sequence[str]) -> List[str]:
    ids = list(BASE) + list(ADD_BY_TASK.get(task_type, ()))
    lowered = [str(row).lower() for row in signals]
    if task_type in ("business", "technical") or any(row in ("process", "multi-step", "workflow") for row in lowered):
        if "narrative.process-flow" not in ids:
            ids.append("narrative.process-flow")
    if "motion.scroll-pin" in ids and format_name != "html":
        ids.remove("motion.scroll-pin")
    deduped: List[str] = []
    for item in ids:
        if item not in deduped:
            deduped.append(item)
    return deduped


def _plan_constraints() -> Dict[str, Any]:
    return {
        "one_display_statement": True,
        "max_visual_primitives": 2,
        "max_motion_primitives": 2,
        "motion_total_ms": 700,
        "no_scroll_lock": True,
        "no_auto_advance": True,
        "pin_max_viewports": 1.5,
        "content_visible_without_js": True,
        "reduced_motion_shows_final_state": True,
    }


def validate_plan(plan: Dict[str, Any], registry: Optional[Dict[str, Any]] = None) -> List[str]:
    """Check the plan against the registry and the delivery constraints."""
    registry = registry or load_registry()
    index = _index(registry)
    problems: List[str] = []
    if plan.get("schema") != PLAN_SCHEMA:
        problems.append("schema must be %s" % PLAN_SCHEMA)
    if plan.get("theme") not in THEMES:
        problems.append("theme is not a named My Taste theme: %s" % plan.get("theme"))
    rows = plan.get("primitives")
    if not isinstance(rows, list) or not (MIN_PRIMITIVES <= len(rows) <= MAX_PRIMITIVES):
        problems.append("primitives must contain %s-%s entries" % (MIN_PRIMITIVES, MAX_PRIMITIVES))
        return problems
    ids = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            problems.append("primitive entry without id")
            continue
        pid = str(row["id"])
        ids.append(pid)
        if pid not in index:
            problems.append("unknown primitive: %s" % pid)
    motion = [pid for pid in ids if pid.startswith(MOTION_PREFIX)]
    visual = [pid for pid in ids if pid.startswith(VISUAL_PREFIX)]
    if len(motion) > 2:
        problems.append("more than 2 motion primitives: %s" % ", ".join(motion))
    if len(visual) > 2:
        problems.append("more than 2 visual primitives: %s" % ", ".join(visual))
    renderer_key = str(plan.get("renderer") or "")
    if renderer_key in ("docx", "pdf") and motion:
        problems.append("motion primitives cannot be required for %s" % renderer_key)
    for pid in ids:
        if pid in WEB_ONLY and renderer_key != "html":
            problems.append("%s is web-only" % pid)
        row = index.get(pid) or {}
        if renderer_key and not _supports(row, renderer_key):
            problems.append("%s does not support %s" % (pid, renderer_key))
    return problems


def plan_design(
    *,
    task_type: str = "editorial",
    format_name: str = "html-deck",
    audience: str = "",
    signals: Optional[Sequence[str]] = None,
    theme: str = "",
    max_primitives: int = MAX_PRIMITIVES,
    registry: Optional[Dict[str, Any]] = None,
    constraints: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a small design plan from task type, format and signals."""
    registry = registry or load_registry()
    index = _index(registry)
    task = str(task_type or "editorial").lower()
    if task not in THEME_BY_TASK:
        task = "editorial"
    renderer_key = normalize_format(format_name)
    selected: List[Dict[str, Any]] = []
    for pid in _ordered_ids(task, renderer_key, signals or []):
        row = index.get(pid)
        if not row:
            continue
        if not _supports(row, renderer_key):
            continue
        if pid in WEB_ONLY and renderer_key != "html":
            continue
        selected.append({
            "id": pid,
            "role": "base" if pid in BASE else "task",
            "why": str(row.get("intent") or "").strip()[:240],
        })
        if len(selected) >= max(1, int(max_primitives)):
            break
    if len(selected) < MIN_PRIMITIVES:
        for pid, row in index.items():
            if any(item["id"] == pid for item in selected):
                continue
            if not _supports(row, renderer_key):
                continue
            if pid in WEB_ONLY and renderer_key != "html":
                continue
            selected.append({
                "id": pid,
                "role": "fallback",
                "why": str(row.get("intent") or "").strip()[:240],
            })
            if len(selected) >= MIN_PRIMITIVES:
                break
    chosen_theme = choose_theme(task, theme)
    visual_system = theme_spec(chosen_theme)
    editorial = editorial_policy.directives_for(
        {"audience": audience, "constraints": constraints or {}, "intent": "deck" if "deck" in renderer_key else "report"},
        stage="deck" if "deck" in renderer_key else "draft",
        kind="deck" if "deck" in renderer_key else "report",
    )
    plan = {
        "schema": PLAN_SCHEMA,
        "task_type": task,
        "format": renderer_key,
        "theme": chosen_theme,
        "theme_reason": "任务类型 %s 的默认主题；显式主题优先" % task,
        "visual_system": visual_system,
        "audience": str(audience or ""),
        "renderer": renderer_key,
        "primitives": selected,
        "constraints": _plan_constraints(),
        "expression_rules": editorial["rules"],
        "renderer_notes": {
            "html": "完整实现；允许 1.5 屏以内的 sticky，不做滚动锁定",
            "html-deck": "完整实现；每页一个主张，动效总时长不超过 700ms",
            "pptx": "动效用 appear/step 代替滚动；一页一个状态，不塞多步",
            "docx": "动效降级为静态图或最终态；保留来源和口径",
            "pdf": "动效降级为静态图或最终态；保留来源和口径",
        }.get(renderer_key, ""),
        "boundary": "计划是设计起点，不是审美结论；宿主仍需实际渲染、视觉 QA 和具名验收。",
    }
    problems = validate_plan(plan, registry)
    if problems:
        raise ValueError("invalid design plan: %s" % "; ".join(problems))
    return plan


def plan_for_project(project: Dict[str, Any], format_name: str = "", theme: str = "") -> Dict[str, Any]:
    """Read a project's intent/constraints and return a design plan."""
    project = project if isinstance(project, dict) else {}
    constraints = project.get("constraints") if isinstance(project.get("constraints"), dict) else {}
    plan = project.get("production_plan") if isinstance(project.get("production_plan"), dict) else {}
    signals = []
    intent = str(plan.get("intent") or "").strip()
    if intent:
        signals.append("intent:" + intent)
    platform = str(project.get("primary_platform") or "").strip()
    if platform:
        signals.append("platform:" + platform)
    if platform in ("bp-deck", "deck", "pitch", "investor-bp"):
        fmt = "html-deck"
    else:
        fmt = str(format_name or constraints.get("format") or platform or "html-deck")
    task_type = infer_task_type(project, signals)
    return plan_design(
        task_type=task_type,
        format_name=fmt,
        audience=str(project.get("audience") or ""),
        signals=signals,
        theme=theme,
        constraints=constraints,
    )


DEFAULT_EDITORIAL_THEME = "gallery-monolith"


def load_learned_taste_preferences(store_dir: Optional[str | Path] = None) -> Optional[Dict[str, Any]]:
    """Read local ``my-taste-learned.json`` overlay if present (non-blocking)."""
    candidates: List[Path] = []
    if store_dir and str(store_dir).strip():
        candidates.append(Path(store_dir).expanduser().resolve() / "my-taste-learned.json")
    env_dir = str(os.environ.get("FOLOVO_PREFERENCES_DIR") or "").strip()
    if env_dir:
        candidates.append(Path(env_dir).expanduser().resolve() / "my-taste-learned.json")
    candidates.append((Path.cwd() / ".folovo" / "preferences" / "my-taste-learned.json").resolve())
    for path in candidates:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and int(data.get("event_count") or 0) > 0:
                    return data
            except (OSError, ValueError):
                continue
    return None


def resolve_default_theme(
    project: Optional[Dict[str, Any]] = None,
    *,
    requested: str = "",
    fallback: str = DEFAULT_EDITORIAL_THEME,
    preferences: Optional[Dict[str, Any]] = None,
) -> str:
    """Resolve a theme dynamically from project signals + learned taste instead of hardcoding executive-editorial."""
    req = normalize_theme(requested)
    if req in THEMES:
        return req
    prefs = preferences if preferences is not None else load_learned_taste_preferences()
    if isinstance(project, dict) and project:
        task_type = infer_task_type(project)
        if task_type in ("monograph", "exhibition", "luxury", "humanities"):
            return choose_theme(task_type)
        mod = knowledge._load("art_director")
        if mod is not None and hasattr(mod, "direct_deck"):
            seed = project.get("seed") if isinstance(project.get("seed"), dict) else {}
            plan = mod.direct_deck(
                {
                    "title": str(project.get("title") or ""),
                    "industry": str(seed.get("text") or ""),
                    "audience": str(project.get("audience") or ""),
                    "slides": [],
                },
                preferences=prefs,
            )
            picked = str((plan.get("stage_2_palette") or {}).get("theme") or "")
            if picked in THEMES and picked not in ("pine-amber", "executive-editorial"):
                return picked
    return normalize_theme(fallback) if normalize_theme(fallback) in THEMES else DEFAULT_EDITORIAL_THEME


def propose_directions(
    context: Optional[Dict[str, Any]] = None,
    *,
    preferences: Optional[Dict[str, Any]] = None,
    store_dir: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Return 3 fashion/architecture/exhibition visual directions that avoid generic AI tropes."""
    prefs = preferences if preferences is not None else load_learned_taste_preferences(store_dir)
    mod = knowledge._load("art_director")
    if mod is not None and hasattr(mod, "propose_visual_directions"):
        try:
            return mod.propose_visual_directions(context, preferences=prefs)
        except TypeError:
            return mod.propose_visual_directions(context)
    return {
        "schema": "ovo.visual-directions/1",
        "topic": str((context or {}).get("title") or ""),
        "anti_ai_bans": [
            "禁用松针绿编辑风 vs 曜石霓虹青暗房风二选一",
            "禁用圆角套娃卡片、满屏 999px 胶囊标签、毛玻璃与蓝紫渐变",
        ],
        "directions": [
            {"id": "architectural-monograph:gallery-monolith", "style": "architectural-monograph", "theme": "gallery-monolith", "frameless": True},
            {"id": "avant-garde-exhibition:runway-monochrome", "style": "avant-garde-exhibition", "theme": "runway-monochrome", "frameless": True},
            {"id": "haute-couture-magazine:maison-oxblood", "style": "haute-couture-magazine", "theme": "maison-oxblood", "frameless": True},
        ],
    }


def direct_deck(
    spec: Dict[str, Any],
    *,
    preferences: Optional[Dict[str, Any]] = None,
    store_dir: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run Folovo's 3-Stage Creative Director: Content -> Style -> Palette -> Page Routes."""
    try:
        from ovo_content import art_director
    except ImportError as exc:
        raise RuntimeError("direct_deck requires ovo-lab>=1.4.0") from exc
    prefs = preferences if preferences is not None else load_learned_taste_preferences(store_dir)
    try:
        return art_director.direct_deck(spec, preferences=prefs)
    except TypeError:
        return art_director.direct_deck(spec)
