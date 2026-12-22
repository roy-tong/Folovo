"""Studio-grade editable 16:9 PowerPoint (.pptx) exporter for ``ovo.deck-studio/1``.

Shares the exact 16 curated design systems, dual-polarity rhythm, 12 layout
archetypes, and SVG visuals with HTML Studio Decks:
- All text, KPI cards, comparison tables and callouts are native editable
  PowerPoint shapes (never flat page screenshots).
- Inline SVG charts/diagrams (isometric stacks, mockups, pipelines, radar,
  funnels, bars, donuts, timelines) are rasterized via ``ovo_content.svg_media``
  to 2x Retina PNG (or looping animated GIF when ``animate=True``) and embedded
  cleanly into their layout frames.
"""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .. import knowledge

DEFAULT_FONT = "PingFang SC"


def _hex(value: str, fallback: str = "#14181D") -> str:
    raw = str(value or fallback).strip()
    if raw.startswith("#") and len(raw) == 7:
        return raw[1:].upper()
    return fallback[1:].upper()


def _pt(px: float):
    from pptx.util import Pt
    return Pt(0.6 * float(px))


def _rgb(value: str, fallback: str = "#14181D"):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(_hex(value, fallback))


def _add_rect(slide, x: float, y: float, w: float, h: float, *, fill: str = "", line: str = "", line_pt: float = 0.75, rounded: bool = False):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Pt
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, _pt(x), _pt(y), _pt(w), _pt(h))
    if rounded and hasattr(shp, "adjustments") and len(shp.adjustments) > 0:
        shp.adjustments[0] = 0.06
    if fill:
        shp.fill.solid()
        shp.fill.fore_color.rgb = _rgb(fill)
    else:
        shp.fill.background()
    if line:
        shp.line.color.rgb = _rgb(line)
        shp.line.width = Pt(line_pt)
    else:
        shp.line.fill.background()
    return shp


def _add_text(slide, x: float, y: float, w: float, h: float, text: str, *,
              size: float = 18, color: str = "#14181D", bold: bool = False,
              align: str = "left", font: str = DEFAULT_FONT):
    from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
    tb = slide.shapes.add_textbox(_pt(x), _pt(y), _pt(w), _pt(h))
    tf = tb.text_frame
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    align_map = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}
    lines = str(text or "").splitlines() or [""]
    for i, line_txt in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align_map.get(align, PP_ALIGN.LEFT)
        run = p.add_run()
        run.text = line_txt
        run.font.name = font
        run.font.size = _pt(size)
        run.font.bold = bool(bold)
        run.font.color.rgb = _rgb(color)
    return tb


def _fit_picture(slide, img_path: Path, x: float, y: float, max_w: float, max_h: float) -> None:
    if not img_path.is_file():
        return
    iw, ih = max_w, max_h
    try:
        from PIL import Image
        with Image.open(img_path) as im:
            iw, ih = im.size
    except Exception:
        pass
    ratio = min(max_w / float(max(1, iw)), max_h / float(max(1, ih)))
    dw, dh = iw * ratio, ih * ratio
    ox = x + (max_w - dw) / 2.0
    oy = y + (max_h - dh) / 2.0
    slide.shapes.add_picture(str(img_path), _pt(ox), _pt(oy), width=_pt(dw), height=_pt(dh))


def _resolve_media_asset(
    visual: Optional[Dict[str, Any]],
    theme_id: str,
    colors: Dict[str, str],
    tmp_dir: Path,
    tag: str,
    *,
    base_dir: Optional[Path] = None,
    animate: bool = False,
    chrome: str = "",
) -> Optional[Path]:
    if not isinstance(visual, dict):
        return None
    src = str(visual.get("src") or visual.get("image") or "").strip()
    if src and not src.startswith(("http://", "https://", "data:")):
        cand = Path(src).expanduser()
        if not cand.is_absolute() and base_dir is not None:
            cand = (base_dir / src).resolve()
        if cand.is_file() and cand.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif"):
            return cand
    svg_media = knowledge._load("svg_media")
    if svg_media is None:
        return None
    use_gif = bool(animate or visual.get("animate_pptx"))
    fmt = "gif" if use_gif else "png"
    out_file = tmp_dir / f"{tag}.{fmt}"
    try:
        svg_media.render_visual_spec_to_asset(
            visual, out_file, fmt=fmt, theme=theme_id, bg=colors.get("surface", ""), chrome=chrome,
        )
        return out_file if out_file.is_file() else None
    except Exception:
        if use_gif:
            # Graceful fallback to crisp 2x PNG if GIF dependency (Pillow) is unavailable.
            fallback = tmp_dir / f"{tag}.png"
            try:
                svg_media.render_visual_spec_to_asset(
                    visual, fallback, fmt="png", theme=theme_id, bg=colors.get("surface", ""), chrome=chrome,
                )
                return fallback if fallback.is_file() else None
            except Exception:
                return None
        return None


def _draw_card(slide, x: float, y: float, w: float, h: float, card: Dict[str, Any], colors: Dict[str, str], *, stripe: str = "top", sharp: bool = False) -> None:
    _add_rect(slide, x, y, w, h, fill=("" if sharp else colors["surface"]), line=colors["line"], rounded=not sharp)
    accent = colors["accent_2"] if (card.get("accent_alt") or card.get("gold")) else colors["accent"]
    if stripe == "left":
        _add_rect(slide, x, y + (0 if sharp else 6), 3 if sharp else 5, h - (0 if sharp else 12), fill=accent)
    else:
        _add_rect(slide, x + (0 if sharp else 6), y, w - (0 if sharp else 12), 2.5 if sharp else 4, fill=accent)
    cy = y + 16
    kicker = str(card.get("kicker") or card.get("tag") or "").strip()
    title = str(card.get("title") or card.get("label") or "").strip()
    metric = str(card.get("metric") or card.get("value") or "").strip()
    desc = str(card.get("desc") or card.get("text") or "").strip()
    bullets = [f"• {str(b)}" for b in (card.get("bullets") or []) if str(b).strip()]
    foot = str(card.get("foot") or card.get("source") or "").strip()
    if kicker:
        _add_text(slide, x + 18, cy, w - 34, 22, kicker, size=13, color=accent, bold=True)
        cy += 24
    if metric:
        _add_text(slide, x + 18, cy, w - 34, 42, metric, size=32, color=accent, bold=True)
        cy += 44
    if title:
        _add_text(slide, x + 18, cy, w - 34, 30, title, size=19, color=colors["ink"], bold=True)
        cy += 32
    body = desc or "\n".join(bullets[:3])
    if body:
        _add_text(slide, x + 18, cy, w - 34, max(36, h - (cy - y) - (34 if foot else 14)), body, size=16.5, color=colors["muted"])
    if foot:
        _add_text(slide, x + 18, y + h - 30, w - 34, 22, foot, size=13, color=accent, bold=True)


def _draw_table(slide, x: float, y: float, w: float, h: float, table: Dict[str, Any], colors: Dict[str, str]) -> None:
    headers = [str(v) for v in (table.get("headers") or [])]
    rows = [r for r in (table.get("rows") or []) if isinstance(r, (list, tuple))]
    if not headers and not rows:
        return
    hi_col = table.get("highlight_col")
    n_rows = (1 if headers else 0) + len(rows)
    n_cols = max(len(headers), max((len(r) for r in rows), default=1))
    tbl_shape = slide.shapes.add_table(n_rows, n_cols, _pt(x), _pt(y), _pt(w), _pt(h))
    tbl = tbl_shape.table
    all_rows = ([headers] if headers else []) + rows
    for r_idx, row in enumerate(all_rows):
        is_head = bool(headers) and r_idx == 0
        for c_idx in range(n_cols):
            cell = tbl.cell(r_idx, c_idx)
            is_hi = hi_col is not None and c_idx == int(hi_col)
            cell.fill.solid()
            if is_head:
                cell.fill.fore_color.rgb = _rgb(colors["accent"] if is_hi else colors["surface_2"])
            else:
                cell.fill.fore_color.rgb = _rgb(colors["surface_2"] if is_hi else colors["surface"])
            txt = str(row[c_idx]) if c_idx < len(row) else ""
            p = cell.text_frame.paragraphs[0]
            run = p.add_run()
            run.text = txt
            run.font.name = DEFAULT_FONT
            run.font.size = _pt(15.5 if is_head else 15)
            run.font.bold = bool(is_head or is_hi or c_idx == 0)
            if is_head and is_hi:
                run.font.color.rgb = _rgb(colors["bg"])
            else:
                run.font.color.rgb = _rgb(colors["accent"] if is_hi else (colors["ink"] if (is_head or c_idx == 0) else colors["muted"]))


def _draw_callout(slide, x: float, y: float, w: float, callout: Any, colors: Dict[str, str], *, sharp: bool = False) -> None:
    if not callout:
        return
    badge = str(callout.get("badge") or callout.get("label") or "").strip() if isinstance(callout, dict) else ""
    text = str(callout.get("text") or "").strip() if isinstance(callout, dict) else str(callout)
    _add_rect(slide, x, y, w, 54, fill=("" if sharp else colors["surface_2"]), line=colors["line"], rounded=not sharp)
    _add_rect(slide, x, y, 3 if sharp else 5, 54, fill=colors["accent"])
    tx = x + 20
    if badge:
        bw = min(160, max(96, len(badge) * 18 + 24))
        _add_rect(slide, tx, y + 11, bw, 32, fill=colors["accent"], rounded=not sharp)
        _add_text(slide, tx, y + 15, bw, 24, badge, size=13.5, color=colors["bg"], bold=True, align="center")
        tx += bw + 14
    _add_text(slide, tx, y + 14, w - (tx - x) - 16, 32, text, size=16.5, color=colors["ink"], bold=True)


def render_studio_pptx(
    spec: Dict[str, Any],
    out_pptx: Any,
    *,
    base_dir: Optional[Path] = None,
    animate: bool = False,
    chrome: str = "",
) -> Dict[str, Any]:
    """Compile an ``ovo.deck-studio/1`` spec into an editable 16:9 PowerPoint file."""
    try:
        from pptx import Presentation
    except ImportError as exc:
        raise ValueError("Studio PPTX 导出需要安装 python-pptx（pip install 'folovo[editions]' 或使用 .venv）") from exc
    ds = knowledge._load("design_systems")
    ad = knowledge._load("art_director")
    if ds is None:
        raise RuntimeError("缺少共享设计体系模块 ovo_content.design_systems")

    raw_slides = [s for s in (spec.get("slides") or []) if isinstance(s, dict)]
    if not raw_slides:
        raise ValueError("studio spec 至少需要一页 slide")
    title = str(spec.get("title") or "Folovo Studio Deck")
    brand = str(spec.get("brand") or title.split("·")[0].strip()[:24] or "FOLOVO")
    if ad is not None:
        from .. import design as _design_mod
        prefs = spec.get("preferences") if isinstance(spec.get("preferences"), dict) else _design_mod.load_learned_taste_preferences()
        direction = ad.direct_deck(spec, preferences=prefs or None)
        unified_theme = direction["stage_2_palette"]["theme"]
        tonal = direction["stage_2_palette"]["tonal"]
        routes_plan = [r["route"] for r in direction["stage_3_page_routes"]]
        sharp_mode = str(direction.get("stage_1_style", {}).get("radius") or "") == "0px"
    else:
        rec = ds.recommend_design_system(
            industry=str(spec.get("industry") or ""), purpose=str(spec.get("purpose") or ""),
            audience=str(spec.get("audience") or ""), text=title, requested_theme=str(spec.get("theme") or ""),
        )
        unified_theme = rec["theme"]
        c_tmp = ds.get_theme(unified_theme)["colors"]
        tonal = {
            "band_bg": c_tmp["surface_2"], "band_ink": c_tmp["ink"], "band_muted": c_tmp["muted"],
            "band_accent": c_tmp["accent"], "band_line": c_tmp["line"], "wash_bg": c_tmp["surface"],
        }
        routes_plan = ["split_band_cover"] + ["frameless_stage"] * max(0, len(raw_slides) - 2) + (["manifesto_closer"] if len(raw_slides) > 1 else [])
        sharp_mode = False
    footer_default = str(spec.get("footer") or f"{brand} · {title[:40]}")

    prs = Presentation()
    prs.slide_width, prs.slide_height = _pt(1600), _pt(900)
    blank = prs.slide_layouts[6]
    embedded_visuals = 0

    with tempfile.TemporaryDirectory(prefix="folovo_studio_pptx_") as tmp:
        tmp_dir = Path(tmp)
        total = len(raw_slides)
        for idx, s in enumerate(raw_slides, start=1):
            layout = str(s.get("layout") or ("hero_bento" if idx == 1 else "icon_pillars")).strip().lower()
            route = routes_plan[idx - 1] if idx - 1 < len(routes_plan) else "big_stat_canvas"
            s_theme = unified_theme
            colors = ds.get_theme(s_theme)["colors"]
            slide = prs.slides.add_slide(blank)
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = _rgb(colors["bg"])
            if s.get("notes"):
                slide.notes_slide.notes_text_frame.text = str(s["notes"])

            stitle = str(s.get("title") or "")
            slead = str(s.get("lead") or s.get("subtitle") or "")
            cards = [c for c in (s.get("cards") or []) if isinstance(c, dict)]
            kpis = [k for k in (s.get("kpis") or []) if isinstance(k, dict)]
            visual = s.get("visual") if isinstance(s.get("visual"), dict) else None
            table = s.get("table") if isinstance(s.get("table"), dict) else None
            callout = s.get("callout")
            eyebrow = str(s.get("eyebrow") or f"{idx:02d}")
            src_txt = str(s.get("source") or footer_default)

            # Full-bleed asymmetric tonal left band routes (mirrors HTML 3-stage Art Director)
            if route in ("split_band_cover", "color_band_thesis", "manifesto_closer"):
                bw = 720 if route == "split_band_cover" else (608 if route == "color_band_thesis" else 672)
                _add_rect(slide, 0, 0, bw, 900, fill=tonal["band_bg"])
                _add_rect(slide, bw - 3, 0, 3, 900, fill=tonal["band_accent"])
                _add_text(slide, 54, 38, bw - 96, 24, f"{brand}  ·  {eyebrow}", size=12.5, color=tonal["band_accent"], bold=True)
                _add_text(slide, 54, 80, bw - 96, 136 if route == "split_band_cover" else 112, stitle,
                          size=42 if route == "split_band_cover" else 34, color=tonal["band_ink"], bold=True)
                if slead:
                    _add_text(slide, 54, 224 if route == "split_band_cover" else 198, bw - 96, 92, slead,
                              size=18, color=tonal["band_muted"])
                if route == "split_band_cover" and kpis:
                    _add_rect(slide, 54, 466, bw - 108, 1.2, fill=tonal["band_line"])
                    col_w = (bw - 132) / 2.0
                    for ki, k in enumerate(kpis[:4]):
                        r_i, c_i = divmod(ki, 2)
                        kx, ky = 54 + c_i * (col_w + 24), 488 + r_i * 150
                        _add_rect(slide, kx, ky, col_w, 2.2, fill=tonal["band_accent"])
                        _add_text(slide, kx, ky + 10, col_w, 42, str(k.get("value") or ""), size=32, color=tonal["band_accent"], bold=True)
                        _add_text(slide, kx, ky + 56, col_w, 28, str(k.get("label") or ""), size=16, color=tonal["band_ink"], bold=True)
                        if k.get("sub"):
                            _add_text(slide, kx, ky + 84, col_w, 26, str(k.get("sub") or ""), size=14, color=tonal["band_muted"])
                elif route == "color_band_thesis" and cards:
                    iy = 308
                    for ci, c in enumerate(cards[:3]):
                        if ci > 0:
                            _add_rect(slide, 54, iy - 8, bw - 108, 1, fill=tonal["band_line"])
                        _add_text(slide, 54, iy, bw - 108, 20, str(c.get("kicker") or f"0{ci + 1}"), size=12, color=tonal["band_accent"], bold=True)
                        _add_text(slide, 54, iy + 22, bw - 108, 28, str(c.get("title") or ""), size=19, color=tonal["band_ink"], bold=True)
                        _add_text(slide, 54, iy + 52, bw - 108, 72, str(c.get("desc") or c.get("text") or ""), size=16.5, color=tonal["band_muted"])
                        iy += 144
                elif route == "manifesto_closer" and s.get("boundary"):
                    _add_rect(slide, 54, 610, 4, 108, fill=tonal["band_accent"])
                    _add_text(slide, 70, 616, bw - 124, 96, f"证据边界：{s['boundary']}", size=16.5, color=tonal["band_ink"])
                _add_rect(slide, 54, 836, bw - 108, 1, fill=tonal["band_line"])
                _add_text(slide, 54, 846, bw - 108, 24, src_txt, size=12, color=tonal["band_muted"])

                # Right canvas: frameless SVG / verification table
                rx, rw = bw + 44, 1600 - bw - 96
                if s.get("tag"):
                    _add_rect(slide, 1340, 24, 196, 30, fill=colors["surface_2"], rounded=True)
                    _add_text(slide, 1340, 29, 196, 22, str(s["tag"])[:16], size=12.5, color=colors["accent"], bold=True, align="center")
                _add_rect(slide, rx, 62, rw, 1, fill=colors["line"])
                _add_rect(slide, rx, 836, rw, 1, fill=colors["line"])
                _add_text(slide, rx + rw - 160, 846, 160, 24, f"{idx:02d} / {total:02d}", size=13, color=colors["ink"], bold=True, align="right")
                img = _resolve_media_asset(visual, s_theme, {**colors, "surface": colors["bg"]}, tmp_dir, f"s{idx:02d}_band", base_dir=base_dir, animate=animate, chrome=chrome)
                if route == "manifesto_closer" and table:
                    _draw_table(slide, rx, 86, rw, 310, table, colors)
                    if img:
                        _fit_picture(slide, img, rx, 418, rw, 396)
                        embedded_visuals += 1
                elif img:
                    _fit_picture(slide, img, rx, 94, rw, 718)
                    embedded_visuals += 1
                continue

            # Chrome header & footer for standard canvas routes
            _add_text(slide, 64, 30, 1080, 24, f"{brand}  ·  {eyebrow}", size=13, color=colors["accent"], bold=True)
            if s.get("tag"):
                _add_rect(slide, 1340, 24, 196, 30, fill=("" if sharp_mode else colors["surface_2"]), line=(colors["line"] if sharp_mode else ""), rounded=not sharp_mode)
                _add_text(slide, 1340, 29, 196, 22, str(s["tag"])[:16], size=12.5, color=colors["accent"], bold=True, align="center")
            _add_rect(slide, 64, 62, 1472, 1.5, fill=colors["line"])
            _add_rect(slide, 64, 836, 1472, 1.5, fill=colors["line"])
            _add_text(slide, 64, 846, 1200, 24, src_txt, size=12.5, color=colors["muted"])
            _add_text(slide, 1360, 846, 176, 24, f"{idx:02d} / {total:02d}", size=13, color=colors["ink"], bold=True, align="right")

            # Native editable support for new avant-garde routes (TOC / Monolith Stat / Timeline / Colophon)
            if route == "editorial_index_toc" or isinstance(s.get("chapters"), list):
                _add_text(slide, 64, 96, 480, 112, stitle, size=40, color=colors["ink"], bold=True)
                if slead:
                    _add_text(slide, 64, 218, 480, 110, slead, size=18, color=colors["muted"])
                _add_rect(slide, 576, 86, 1.5, 728, fill=colors["line"])
                chaps = [c for c in (s.get("chapters") or cards) if isinstance(c, dict)][:6]
                row_h = max(84, min(116, int(700 / max(1, len(chaps)))))
                for ci, ch in enumerate(chaps, start=1):
                    ry = 96 + (ci - 1) * row_h
                    if ci > 1:
                        _add_rect(slide, 616, ry - 10, 920, 1, fill=colors["line"])
                    _add_text(slide, 616, ry, 64, 30, f"{ci:02d}", size=16, color=colors["accent"], bold=True)
                    _add_text(slide, 686, ry, 680, 32, str(ch.get("title") or ch.get("name") or ""), size=21, color=colors["ink"], bold=True)
                    if ch.get("desc") or ch.get("scope"):
                        _add_text(slide, 686, ry + 34, 680, 36, str(ch.get("desc") or ch.get("scope") or ""), size=16.5, color=colors["muted"])
                    _add_text(slide, 1380, ry, 156, 30, str(ch.get("page") or f"P.{ci + 1:02d}"), size=15, color=colors["ink"], bold=True, align="right")
                continue

            if route == "monolith_stat_hero" and (kpis or cards):
                hk = kpis[0] if kpis else {"value": cards[0].get("metric") or "", "label": cards[0].get("title") or "", "sub": cards[0].get("desc") or ""}
                _add_text(slide, 64, 112, 760, 156, str(hk.get("value") or ""), size=96, color=colors["accent"], bold=True)
                _add_text(slide, 64, 286, 760, 92, stitle, size=32, color=colors["ink"], bold=True)
                _add_rect(slide, 864, 108, 1.5, 340, fill=colors["line"])
                _add_text(slide, 896, 112, 640, 26, str(hk.get("label") or "METRIC SCOPE"), size=14, color=colors["accent"], bold=True)
                if slead:
                    _add_text(slide, 896, 148, 640, 180, slead, size=18.5, color=colors["muted"])
                _add_rect(slide, 64, 486, 1472, 1.5, fill=colors["line"])
                sup = cards[:3] if (cards and kpis) else [
                    {"metric": k.get("value"), "title": k.get("label"), "desc": k.get("sub")} for k in kpis[1:4]
                ]
                if sup:
                    cw = (1472 - 20 * (len(sup) - 1)) / float(len(sup))
                    for ci, c in enumerate(sup):
                        _draw_card(slide, 64 + ci * (cw + 20), 516, cw, 280, c, colors, stripe="top", sharp=sharp_mode)
                continue

            if route == "editorial_timeline_spine" and (s.get("milestones") or cards):
                _add_text(slide, 64, 82, 820, 96, stitle, size=36, color=colors["ink"], bold=True)
                if slead:
                    _add_text(slide, 916, 90, 620, 90, slead, size=17.5, color=colors["muted"])
                _add_rect(slide, 64, 232, 1472, 2, fill=colors["ink"])
                ms = [m for m in (s.get("milestones") or cards) if isinstance(m, dict)][:5]
                cw = (1472 - 18 * (max(1, len(ms)) - 1)) / float(max(1, len(ms)))
                for ci, m in enumerate(ms):
                    mx = 64 + ci * (cw + 18)
                    is_act = str(m.get("status") or "").lower() in ("active", "done") or ci == 0
                    _add_rect(slide, mx, 226, 12, 12, fill=(colors["accent"] if is_act else colors["bg"]), line=colors["ink"])
                    card_m = {
                        "kicker": m.get("phase") or m.get("kicker") or f"PHASE {ci + 1:02d}",
                        "title": m.get("name") or m.get("title") or "",
                        "desc": m.get("desc") or "",
                        "foot": m.get("evidence") or m.get("foot") or "",
                    }
                    _draw_card(slide, mx, 260 + (32 if ci % 2 == 1 else 0), cw, 430, card_m, colors, stripe="top", sharp=sharp_mode)
                if callout:
                    _draw_callout(slide, 64, 744, 1472, callout, colors, sharp=sharp_mode)
                continue

            if route == "colophon_poster":
                _add_text(slide, 64, 112, 920, 190, stitle, size=48, color=colors["ink"], bold=True)
                _add_rect(slide, 1016, 112, 1.5, 290, fill=colors["line"])
                if slead:
                    _add_text(slide, 1046, 136, 490, 220, slead, size=18.5, color=colors["muted"])
                _add_rect(slide, 64, 456, 1472, 1.5, fill=colors["ink"])
                cols_c = list(cards[:3])
                if s.get("boundary"):
                    cols_c.append({"kicker": "BOUNDARY // 证据边界", "title": "核验与人工目检", "desc": str(s["boundary"])})
                if cols_c:
                    cw = (1472 - 20 * (len(cols_c) - 1)) / float(len(cols_c))
                    for ci, c in enumerate(cols_c):
                        _draw_card(slide, 64 + ci * (cw + 20), 486, cw, 310, c, colors, stripe="top", sharp=sharp_mode)
                continue

            if layout in ("hero_split", "hero_bento"):
                _add_text(slide, 64, 210, 760, 140, stitle, size=44, color=colors["ink"], bold=True)
                if slead:
                    _add_text(slide, 64, 360, 750, 90, slead, size=18.5, color=colors["muted"])
                if layout == "hero_split":
                    if kpis:
                        kw = (760 - 16 * (min(3, len(kpis)) - 1)) / float(min(3, len(kpis)))
                        for ki, k in enumerate(kpis[:3]):
                            _draw_card(slide, 64 + ki * (kw + 16), 490, kw, 168,
                                       {"metric": k.get("value"), "title": k.get("label"), "desc": k.get("sub")}, colors, stripe="left")
                    img = _resolve_media_asset(visual, s_theme, colors, tmp_dir, f"s{idx:02d}_hero", base_dir=base_dir, animate=animate, chrome=chrome)
                    if img:
                        _add_rect(slide, 860, 200, 676, 460, fill=colors["surface"], line=colors["line"], rounded=True)
                        _fit_picture(slide, img, 874, 214, 648, 432)
                        embedded_visuals += 1
                else:
                    for ki, k in enumerate(kpis[:4]):
                        r, c = divmod(ki, 2)
                        _draw_card(slide, 860 + c * 346, 220 + r * 204, 330, 186,
                                   {"metric": k.get("value"), "title": k.get("label"), "desc": k.get("sub")}, colors, stripe="top")
                continue

            # Standard header for interior slides
            _add_text(slide, 64, 82, 1472, 54, stitle, size=34, color=colors["ink"], bold=True)
            if slead:
                _add_text(slide, 64, 140, 1472, 34, slead, size=17.5, color=colors["muted"])

            if layout == "cinema_dashboard":
                lv = visual or (s.get("left_visual") if isinstance(s.get("left_visual"), dict) else None)
                rv = s.get("right_visual") if isinstance(s.get("right_visual"), dict) else None
                top_y = 192 if stitle else 82
                box_h = 816 - top_y
                l_img = _resolve_media_asset(lv, s_theme, colors, tmp_dir, f"s{idx:02d}_cin_l", base_dir=base_dir, animate=animate, chrome=chrome)
                if l_img:
                    _add_rect(slide, 64, top_y, 900, box_h, fill=colors["surface"], line=colors["line"], rounded=True)
                    _fit_picture(slide, l_img, 74, top_y + 10, 880, box_h - 20)
                    embedded_visuals += 1
                r_img = _resolve_media_asset(rv, s_theme, colors, tmp_dir, f"s{idx:02d}_cin_r", base_dir=base_dir, animate=animate, chrome=chrome)
                if r_img:
                    _add_rect(slide, 984, top_y, 552, box_h, fill=colors["surface"], line=colors["line"], rounded=True)
                    _fit_picture(slide, r_img, 994, top_y + 10, 532, box_h - 20)
                    embedded_visuals += 1
            elif layout == "closing_cta":
                if cards:
                    cw = (1472 - 20 * (len(cards[:3]) - 1)) / float(len(cards[:3]))
                    for ci, c in enumerate(cards[:3]):
                        _draw_card(slide, 64 + ci * (cw + 20), 250, cw, 250, c, colors, stripe="left")
                if s.get("boundary"):
                    _draw_callout(slide, 64, 548, 1472, {"badge": "证据与边界", "text": str(s["boundary"])}, colors)
            elif layout in ("table_chart", "matrix_2x2", "split_media"):
                img = _resolve_media_asset(visual, s_theme, colors, tmp_dir, f"s{idx:02d}_vis", base_dir=base_dir, animate=animate, chrome=chrome)
                if layout == "table_chart":
                    if table:
                        _draw_table(slide, 64, 204, 810, 480, table, colors)
                    if img:
                        _add_rect(slide, 900, 204, 636, 400, fill=colors["surface"], line=colors["line"], rounded=True)
                        _fit_picture(slide, img, 912, 216, 612, 376)
                        embedded_visuals += 1
                    if callout:
                        _draw_callout(slide, 900, 622, 636, callout, colors)
                else:
                    if img:
                        _add_rect(slide, 64, 200, 770, 560, fill=colors["surface"], line=colors["line"], rounded=True)
                        _fit_picture(slide, img, 78, 214, 742, 532)
                        embedded_visuals += 1
                    side_y = 200
                    for ci, c in enumerate(cards[:3]):
                        _draw_card(slide, 860, side_y, 676, 154, c, colors, stripe="left")
                        side_y += 168
                    if callout:
                        _draw_callout(slide, 860, min(720, side_y + 4), 676, callout, colors)
            elif layout in ("arch_cards", "roadmap_track"):
                vis_spec = visual or ({"kind": "roadmap", "milestones": s.get("milestones")} if s.get("milestones") else None)
                img = _resolve_media_asset(vis_spec, s_theme, colors, tmp_dir, f"s{idx:02d}_flow", base_dir=base_dir, animate=animate, chrome=chrome)
                if img:
                    _add_rect(slide, 64, 196, 1472, 250, fill=colors["surface"], line=colors["line"], rounded=True)
                    _fit_picture(slide, img, 80, 206, 1440, 230)
                    embedded_visuals += 1
                if cards:
                    n_c = min(4, len(cards))
                    cw = (1472 - 18 * (n_c - 1)) / float(n_c)
                    for ci, c in enumerate(cards[:n_c]):
                        _draw_card(slide, 64 + ci * (cw + 18), 466, cw, 240, c, colors, stripe="top")
                if callout:
                    _draw_callout(slide, 64, 732, 1472, callout, colors)
            elif layout == "kpi_bento":
                hero_c = s.get("hero_card") if isinstance(s.get("hero_card"), dict) else (cards[0] if cards else {})
                rest = cards[1:] if (cards and hero_c is cards[0]) else cards
                _add_rect(slide, 64, 196, 780, 514, fill=colors["surface"], line=colors["line"], rounded=True)
                _add_rect(slide, 64, 202, 5, 502, fill=colors["accent"])
                _add_text(slide, 86, 214, 730, 24, str(hero_c.get("kicker") or ""), size=13, color=colors["accent"], bold=True)
                _add_text(slide, 86, 244, 730, 44, f"{hero_c.get('metric') or ''}  {hero_c.get('title') or ''}", size=26, color=colors["accent"], bold=True)
                if hero_c.get("desc"):
                    _add_text(slide, 86, 298, 730, 56, str(hero_c["desc"]), size=16.5, color=colors["muted"])
                img = _resolve_media_asset(visual, s_theme, colors, tmp_dir, f"s{idx:02d}_bento", base_dir=base_dir, animate=animate, chrome=chrome)
                if img:
                    _fit_picture(slide, img, 82, 362, 742, 332)
                    embedded_visuals += 1
                for ci, c in enumerate(rest[:3]):
                    _draw_card(slide, 868, 196 + ci * 176, 668, 162, c, colors, stripe="left")
                if callout:
                    _draw_callout(slide, 64, 734, 1472, callout, colors)
            else:
                # table_kpis / dual_showcase / icon_pillars fallback
                y_cur = 198
                if table:
                    _draw_table(slide, 64, y_cur, 1472, 260, table, colors)
                    y_cur += 282
                items_row = cards if cards else [{"metric": k.get("value"), "title": k.get("label"), "desc": k.get("sub")} for k in kpis]
                if items_row:
                    n_c = min(4, len(items_row))
                    cw = (1472 - 18 * (n_c - 1)) / float(n_c)
                    ch = 220 if table else 380
                    for ci, c in enumerate(items_row[:n_c]):
                        _draw_card(slide, 64 + ci * (cw + 18), y_cur, cw, ch, c, colors, stripe="top")
                if callout:
                    _draw_callout(slide, 64, 734, 1472, callout, colors)

    target = Path(out_pptx).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(target))
    raw = target.read_bytes()
    return {
        "ok": True,
        "pptx": str(target),
        "slides": len(raw_slides),
        "embedded_visuals": embedded_visuals,
        "animated_visuals": bool(animate),
        "bytes": len(raw),
        "sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
    }
