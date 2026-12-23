"""Folovo Studio Deck composer — high-aesthetic, industry-adaptive 16:9 HTML/PDF decks.

Product-side facade over ``ovo_content.deck_studio`` and ``folovo.deck_workbench``.
Lets founders and host agents compose multimodal slides (16 curated 2026 palettes,
dual-polarity rhythm, 12 anti-void layout archetypes, 32 inline SVG icons, 9 SVG
chart/architecture diagrams, and auto-inlined local photography) and optionally
audit + export vector PDF + per-slide PNGs in one call.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Union

from . import deck_workbench, design as design_mod, knowledge


def _require_studio():
    mod = knowledge._load("deck_studio")
    if mod is None:
        raise RuntimeError(
            "共享内容层 ovo_content.deck_studio 不可用；请确认 ovo-lab 已安装或设置 OVO_LAB_HOME"
        )
    return mod


def studio_catalog() -> Dict[str, Any]:
    """List all 39 design systems, 8 styles, 11 architectural routes, 4 interactive widgets, delivery modes, 27 SVG types and 32 icons."""
    return _require_studio().studio_catalog()


def presentation_policy() -> Dict[str, Any]:
    """Return Folovo's presentation delivery modes and stage-keynote choreography policy."""
    cat = studio_catalog()
    return {
        "delivery_modes": cat.get("delivery_modes") or {},
        "presentation_policy": cat.get("presentation_policy") or {},
        "interactive_widgets": cat.get("interactive_widgets") or [],
    }


def propose_directions(
    context: Optional[Dict[str, Any]] = None,
    *,
    preferences: Optional[Dict[str, Any]] = None,
    store_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """Return 3 distinct fashion/architecture/exhibition visual directions (anti-AI-slop)."""
    return design_mod.propose_directions(context, preferences=preferences, store_dir=store_dir)


def recommend_design(
    *,
    industry: str = "",
    purpose: str = "",
    audience: str = "",
    text: str = "",
    theme: str = "",
) -> Dict[str, Any]:
    """Recommend palette, dual-polarity rhythm & alternatives for a deck's industry/purpose."""
    return design_mod.recommend_design(
        industry=industry, purpose=purpose, audience=audience, text=text, requested_theme=theme,
    )


def compose_deck(
    spec_or_path: Union[Dict[str, Any], str, Path],
    out_dir: Union[str, Path] = "",
    *,
    theme: str = "",
    style: str = "",
    rhythm: str = "",
    frameless: Optional[bool] = None,
    pdf: bool = False,
    pptx: bool = False,
    animate_pptx: bool = False,
    png_dir: str = "",
    audit: bool = False,
    redline_path: str = "",
    chrome: str = "",
    media_binding: Optional[Union[Dict[str, Any], str, Path]] = None,
) -> Dict[str, Any]:
    """Render a declarative ``ovo.deck-studio/1`` spec into 16:9 HTML (+ optional interactive widgets/audit/PDF/PNG)."""
    studio = _require_studio()
    base_dir: Optional[Path] = None
    if isinstance(spec_or_path, (str, Path)):
        src_path = Path(spec_or_path).expanduser().resolve()
        if not src_path.is_file():
            raise FileNotFoundError(f"studio spec 文件不存在：{src_path}")
        spec = json.loads(src_path.read_text(encoding="utf-8"))
        base_dir = src_path.parent
    elif isinstance(spec_or_path, dict):
        spec = dict(spec_or_path)
    else:
        raise ValueError("spec_or_path must be a dict or JSON file path")

    if media_binding:
        if isinstance(media_binding, (str, Path)):
            mb_path = Path(media_binding).expanduser().resolve()
            if not mb_path.is_file():
                raise FileNotFoundError(f"media_binding 文件不存在：{mb_path}")
            spec["media_binding"] = json.loads(mb_path.read_text(encoding="utf-8"))
            if base_dir is None:
                base_dir = mb_path.parent
        elif isinstance(media_binding, dict):
            spec["media_binding"] = dict(media_binding)

    if theme:
        spec["theme"] = theme
    if style:
        spec["style"] = style
    if rhythm:
        spec["rhythm"] = rhythm
    if frameless is not None:
        spec["frameless"] = bool(frameless)
    if "preferences" not in spec:
        learned = design_mod.load_learned_taste_preferences()
        if learned:
            spec["preferences"] = learned

    target_dir = Path(out_dir).expanduser().resolve() if out_dir else (
        (base_dir or Path.cwd()) / "studio-deck"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    html_path = target_dir / "deck.html"

    rendered = studio.render_studio_deck(spec, out_path=html_path, base_dir=base_dir)
    binding_ok = True
    if isinstance(rendered.get("media_binding"), dict):
        binding_ok = bool(rendered["media_binding"].get("ok", False))
    result: Dict[str, Any] = {
        "ok": binding_ok,
        "schema": rendered["schema"],
        "renderer": "folovo-studio",
        "title": rendered["title"],
        "slides": rendered["slides"],
        "html": str(html_path),
        "design_direction": rendered["design_direction"],
        "interactive": rendered.get("interactive") or {"enabled": False, "widget_count": 0, "widgets": []},
        "safety": rendered["safety"],
    }
    if "media_binding" in rendered:
        result["media_binding"] = rendered["media_binding"]
    if rendered.get("preview_path"):
        result["preview_html"] = rendered["preview_path"]
    if not binding_ok:
        return result

    if pptx:
        from .renderers.studio_pptx import render_studio_pptx
        result["pptx"] = render_studio_pptx(
            spec, target_dir / "deck.pptx", base_dir=base_dir,
            animate=bool(animate_pptx), chrome=chrome,
        )

    pdf_out = str(target_dir / "deck.pdf") if pdf else ""
    if audit or pdf_out or png_dir:
        audited = deck_workbench.audit_deck_file(
            str(html_path),
            mode="creative",
            redline_path=redline_path,
            pdf_out=pdf_out,
            png_dir=png_dir,
            chrome=chrome,
        )
        result["audit"] = {
            "ok": audited["ok"],
            "verdict": audited["verdict"],
            "counts": (audited.get("review") or {}).get("counts"),
            "findings": (audited.get("review") or {}).get("findings"),
            "redline_raw_hits": audited.get("redline_raw_hits") or [],
        }
        if audited.get("pdf"):
            result["pdf"] = audited["pdf"]
            result["pdf_check"] = audited.get("pdf_check")
        if audited.get("pngs"):
            result["pngs"] = audited["pngs"]
        result["ok"] = bool(result["ok"] and audited["ok"])
    return result


def render_builtin_studio_slides(plan: Any, brief: Dict[str, Any], theme: str, html_path: Path) -> Optional[Dict[str, Any]]:
    """Render standard component pages via Studio HTML; returns None when not applicable."""
    studio_mod = knowledge._load("deck_studio")
    slide_renderer = knowledge._load("slide_renderer")
    ds_mod = knowledge._load("design_systems")
    if studio_mod is None or slide_renderer is None or not any(p.component for p in plan.pages):
        return None
    pair = (
        ds_mod.paired_themes(theme)
        if (ds_mod is not None and hasattr(ds_mod, "paired_themes"))
        else {"hero": theme, "content": theme}
    )
    brand = str(brief.get("brand") or (plan.title or "FOLOVO").split("·")[0].strip()[:22] or "FOLOVO")
    total_pages = len(plan.pages)
    fragments = []
    for page in plan.pages:
        p_theme = pair["hero"] if page.index == 1 else pair["content"]
        frag_html = studio_mod.render_component_studio_html(
            page.component, page.data, theme=p_theme, brand=brand,
            index=page.index, total=total_pages,
        )
        fragments.append({
            "label": page.label or f"{page.index:02d}",
            "title": page.title,
            "role": page.role,
            "theme": p_theme,
            "track": page.track,
            "html": frag_html,
        })
    html_doc, _safety = slide_renderer.render_measured_deck_with_report(
        plan.title or str(brief.get("title") or "Folovo Deck"),
        studio_mod.STUDIO_CSS,
        fragments,
        plan.canvas,
        theme=theme,
        deck_mode="studio",
        trusted_html=True,
        source="folovo.deck_render",
        source_version="1.2.0",
    )
    html_path.write_text(html_doc, encoding="utf-8")
    return {
        "rendered_manifest": {
            "schema": slide_renderer.SCHEMA,
            "theme": theme,
            "slide_count": len(fragments),
            "renderer": "builtin-studio",
        },
        "renderer_identity": {"name": "folovo-builtin-studio", "version": "1.2.0"},
    }


def register_cli_args(deck_parser: Any) -> None:
    """Attach Folovo Deck Studio flags to the existing ``folovo deck`` subparser."""
    deck_parser.add_argument("--studio", default="", help="按 ovo.deck-studio/1 JSON 规格生成高审美多模态 HTML/PDF Deck")
    deck_parser.add_argument("--studio-catalog", action="store_true", help="列出 39 套配色、8 大风格、11 种建筑路线、4 类交互组件与矢量图标")
    deck_parser.add_argument("--studio-directions", action="store_true", help="输出 3 套跳出大众 AI 味的时尚/建筑/展陈视觉方向建议")
    deck_parser.add_argument("--topic", default="", help="配合 --studio-directions 按题材/行业从 23 套时尚与高定色系中动态推荐")
    deck_parser.add_argument("--style", default="", help="风格原型（如 architectural-monograph / avant-garde-exhibition / haute-couture-magazine）")
    deck_parser.add_argument("--frameless", action="store_true", help="强制开启无框建筑网格模式（禁用圆角套娃卡片与发光边框）")
    deck_parser.add_argument("--rhythm", default="", help="极性节奏：unified / editorial-contrast / darkroom-keynote / gallery-light")
    deck_parser.add_argument("--pdf", action="store_true", help="同步导出 16:9 矢量 PDF（仅 --studio 模式）")
    deck_parser.add_argument("--pptx", action="store_true", help="同步导出可编辑高保真 16:9 PPTX（含矢量图/动图，仅 --studio 模式）")
    deck_parser.add_argument("--animate-pptx", action="store_true", help="PPTX 中的 SVG 图表以循环动图 GIF 嵌入（需 Pillow）")
    deck_parser.add_argument("--png-dir", default="", help="同步导出逐页 PNG 视觉抽检图目录（仅 --studio 模式）")
    deck_parser.add_argument("--audit", action="store_true", help="同步运行无头 Chrome 版式/空洞/字号/红线审计")
    deck_parser.add_argument("--redline", default="", help="保密红线词表路径（仅 --studio --audit）")
    deck_parser.add_argument("--media-binding", default="", help="可选 ovo.media-binding/1 资产绑定清单路径（构建期核验真实文件 SHA-256）")


def handle_cli(args: Any) -> Optional[int]:
    """Execute ``folovo deck --studio*`` modes; return None to fall through to standard deck."""
    if getattr(args, "studio_directions", False):
        topic = str(getattr(args, "topic", "") or "").strip()
        proposal = propose_directions({"title": topic} if topic else None)
        if getattr(args, "json", False):
            print(json.dumps(proposal, ensure_ascii=False, indent=2))
        else:
            print("反大众 AI 味视觉方向（3 套来自时尚圈 / 建筑与展陈圈）：")
            for idx, item in enumerate(proposal.get("directions") or [], start=1):
                print(f"{idx}. {item.get('label')}  [style={item.get('style')} | theme={item.get('theme')}]")
                print(f"   视觉语法：{item.get('visual_grammar')}")
        return 0
    if getattr(args, "studio_catalog", False):
        cat = studio_catalog()
        if getattr(args, "json", False):
            print(json.dumps(cat, ensure_ascii=False, indent=2))
        else:
            print(f"配色体系（{len(cat['themes'])} 套）：" + ", ".join(t["id"] for t in cat["themes"]))
            if cat.get("styles"):
                print(f"风格原型（{len(cat['styles'])} 种）：" + ", ".join(s["id"] for s in cat["styles"]))
            if cat.get("routes"):
                print(f"建筑路线（{len(cat['routes'])} 种）：" + ", ".join(cat["routes"]))
            print(f"页面结构（{len(cat['layouts'])} 种）：" + ", ".join(cat["layouts"]))
            print(f"矢量图表（{len(cat['visuals'])} 种）：" + ", ".join(cat["visuals"]))
            if cat.get("interactive_widgets"):
                print(f"交互组件（{len(cat['interactive_widgets'])} 种）：" + ", ".join(cat["interactive_widgets"]))
            print(f"内置图标（{len(cat['icons'])} 个）：" + ", ".join(cat["icons"]))
        return 0
    spec_path = str(getattr(args, "studio", "") or "").strip()
    if not spec_path:
        return None
    res = compose_deck(
        spec_path,
        out_dir=getattr(args, "out", "") or "",
        theme=getattr(args, "theme", "") or "",
        style=getattr(args, "style", "") or "",
        rhythm=getattr(args, "rhythm", "") or "",
        frameless=True if getattr(args, "frameless", False) else None,
        pdf=bool(getattr(args, "pdf", False)),
        pptx=bool(getattr(args, "pptx", False)),
        animate_pptx=bool(getattr(args, "animate_pptx", False)),
        png_dir=getattr(args, "png_dir", "") or "",
        audit=bool(getattr(args, "audit", False)),
        redline_path=getattr(args, "redline", "") or "",
        media_binding=getattr(args, "media_binding", "") or None,
    )
    if getattr(args, "json", False):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        dd = res["design_direction"]
        inter = res.get("interactive") or {}
        inter_tag = f"｜交互组件={inter.get('widget_count', 0)}" if inter.get("enabled") else ""
        print(f"Studio Deck：{res['html']}（{res['slides']} 页｜theme={dd['theme']}｜rhythm={dd['rhythm']}{inter_tag}）")
        print(f"美学策略：{dd['rationale']}")
        if res.get("media_binding"):
            mb = res["media_binding"]
            print(f"资产绑定：{mb.get('verdict')}（{mb.get('binding_count', 0)} 条绑定｜{mb.get('file_verification', 'declared_only')}）")
        if res.get("pdf"):
            print(f"矢量 PDF：{res['pdf']['pdf']}（{res['pdf']['pages']} 页）")
        if res.get("pptx"):
            print(f"可编辑 PPTX：{res['pptx']['pptx']}（{res['pptx']['slides']} 页，嵌入视觉 {res['pptx']['embedded_visuals']} 处）")
        if res.get("audit"):
            cnt = res["audit"].get("counts") or {}
            print(f"交付审计：{res['audit']['verdict']}（{cnt.get('error', 0)} error / {cnt.get('warning', 0)} warning）")
    return 0 if res.get("ok") else 1
