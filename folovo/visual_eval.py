"""End-to-end visual quality & editability evaluator for Folovo Studio outputs (FOL-03).

Validates Art Director 3-stage coherence, real PPTX OOXML editability/legibility/title
parity (stdlib ``zipfile`` + ``xml.etree.ElementTree``), and HTML deck review into a
unified ``folovo.visual-eval/1`` report using ``ovo_acceptance.verdicts.aggregate()``.
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import deck_workbench, design as design_mod, risk_delivery

SCHEMA = "folovo.visual-eval/1"
_NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}
_SLIDE_PATH_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
_TAG_RE = re.compile(r"<[^>]+>")
_CONTENT_KEYS = (
    "lead", "subtitle", "kpis", "cards", "chapters", "table", "visual", "interactive", "left_visual", "right_visual",
    "bullets", "columns", "items", "steps", "milestones", "callout", "quote", "body", "boundary", "hero_card",
)
_MIN_READABLE_PT = 10.0
_HARD_MIN_PT = 6.0
_OVERFLOW_CHAR_THRESHOLD = 600


def _aggregate_verdict(errors: int = 0, unchecked: int = 0, warnings: int = 0) -> Tuple[str, str]:
    vmod = risk_delivery._load_ovo_acceptance("verdicts")
    if vmod is not None:
        raw = vmod.aggregate(errors=errors, unchecked=unchecked, warnings=warnings)
        return raw, vmod.to_canonical(raw)
    raw = "FAIL" if errors else ("UNCHECKED" if unchecked else ("PASS_WITH_GAP" if warnings else "PASS"))
    return raw, {"UNCHECKED": "UNPROVEN", "INDETERMINATE": "UNPROVEN"}.get(raw, raw)


def _finding(fid: str, severity: str, detail: str, *, slide: Optional[int] = None) -> Dict[str, Any]:
    row: Dict[str, Any] = {"id": fid, "severity": severity, "detail": detail}
    if slide is not None:
        row["slide"] = slide
    return row


def _norm_text(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", str(text or "").lower())


def _summarize(findings: Sequence[Mapping[str, Any]], *, unchecked: int = 0) -> Dict[str, Any]:
    errors = sum(1 for f in findings if f.get("severity") == "error")
    warnings = sum(1 for f in findings if f.get("severity") == "warning")
    raw_v, canon_v = _aggregate_verdict(errors=errors, unchecked=unchecked, warnings=warnings)
    return {
        "verdict": raw_v, "canonical_verdict": canon_v, "ok": errors == 0 and unchecked == 0,
        "counts": {"error": errors, "warning": warnings, "unchecked": unchecked},
    }


def _slide_has_content(slide: Mapping[str, Any]) -> bool:
    return any(slide.get(k) not in (None, "", [], {}) for k in _CONTENT_KEYS)


def evaluate_art_direction(deck_spec_or_plan: Any) -> Dict[str, Any]:
    """Validate 3-stage Art Director coherence, single-tone discipline, route diversity, and non-empty slides."""
    if isinstance(deck_spec_or_plan, (str, Path)):
        data = json.loads(Path(deck_spec_or_plan).expanduser().resolve().read_text(encoding="utf-8"))
    elif isinstance(deck_spec_or_plan, Mapping):
        data = dict(deck_spec_or_plan)
    else:
        raise ValueError("deck_spec_or_plan must be a mapping or JSON path")

    findings: List[Dict[str, Any]] = []
    unchecked = 0
    slides = [s for s in (data.get("slides") or []) if isinstance(s, dict)]
    plan: Dict[str, Any] = {}
    if any(k in data for k in ("stage_1_style", "stage_2_palette", "stage_3_page_routes")):
        plan = data
    elif isinstance(data.get("design_direction"), Mapping):
        plan = dict(data["design_direction"])
    else:
        try:
            plan = design_mod.direct_deck(data)
        except Exception as exc:
            unchecked += 1
            findings.append(_finding("art_director_unavailable", "warning", f"3-stage Art Director unavailable ({exc})."))

    if "slides" in data:
        if not slides:
            findings.append(_finding("empty_deck", "error", "Deck spec contains zero slides."))
        delivery_mode = str(
            data.get("delivery_mode") or plan.get("delivery_mode") or "executive_read"
        ).strip().lower()
        s3_plan = plan.get("stage_3_page_routes") if isinstance(plan.get("stage_3_page_routes"), list) else []
        for idx, slide in enumerate(slides, start=1):
            title, has_body = str(slide.get("title") or "").strip(), _slide_has_content(slide)
            planned_route = (
                str(s3_plan[idx - 1].get("route") or "").strip().lower()
                if idx - 1 < len(s3_plan) and isinstance(s3_plan[idx - 1], Mapping)
                else ""
            )
            if not title and not has_body:
                findings.append(_finding("empty_slide", "error", f"Slide {idx} is completely empty.", slide=idx))
            elif not title:
                findings.append(_finding("missing_slide_title", "error", f"Slide {idx} has no title.", slide=idx))
            elif not has_body:
                findings.append(_finding("sparse_slide", "warning", f"Slide {idx} ('{title[:24]}') has title only.", slide=idx))
            # Stage Keynote discipline: avoid simulation-lab slider clutter & crowded motion stages
            widget = slide.get("interactive") if isinstance(slide.get("interactive"), Mapping) else (
                slide.get("visual") if isinstance(slide.get("visual"), Mapping) else None
            )
            w_kind = str((widget or {}).get("kind") or (widget or {}).get("type") or "").strip().lower()
            if w_kind in ("param_simulator", "interactive_simulator", "sandbox"):
                ctrls = [c for c in ((widget or {}).get("controls") or []) if isinstance(c, Mapping)]
                if len(ctrls) >= 3 and delivery_mode != "qa_sandbox":
                    findings.append(_finding(
                        "simulation_lab_on_stage",
                        "warning",
                        f"Slide {idx} places {len(ctrls)} manual sliders on stage (simulation-lab anti-pattern); "
                        "prefer zero-slider scenario_morph with automatic rolling numbers unless delivery_mode='qa_sandbox'.",
                        slide=idx,
                    ))
            if w_kind in (
                "before_after_slider", "before_after_compare", "compare_slider", "auto_wipe",
                "scenario_morph", "metric_morph", "keynote_scenarios",
                "frame_scrubber", "sequence_scrubber", "cinema_reel", "panorama_viewer", "angle_scrubber",
            ):
                cards_list = [c for c in (slide.get("cards") or []) if isinstance(c, Mapping)]
                slide_route = str(slide.get("route") or planned_route or "").strip().lower()
                is_editorial_spread = slide_route in ("lookbook_bleed", "gallery_spread") or (
                    delivery_mode != "stage_keynote" and slide_route not in ("keynote_motion",) and str(slide.get("layout") or "").strip().lower() != "keynote_motion"
                )
                crowd_limit = 3 if is_editorial_spread else 2
                if len(cards_list) >= crowd_limit:
                    findings.append(_finding(
                        "interactive_stage_crowding",
                        "warning",
                        f"Slide {idx} crowds motion widget '{w_kind}' with {len(cards_list)} cards; "
                        "use layout='keynote_motion' (34/66 minimal narrative + full visual stage).",
                        slide=idx,
                    ))
                if delivery_mode == "stage_keynote" and (
                    (widget or {}).get("autoplay") is False or (widget or {}).get("minimal") is False
                ):
                    findings.append(_finding(
                        "manual_controls_on_stage",
                        "warning",
                        f"Slide {idx} disables autoplay/minimal mode in stage_keynote; "
                        "prefer automatic single-click choreography on stage.",
                        slide=idx,
                    ))

    s1 = plan.get("stage_1_style") if isinstance(plan.get("stage_1_style"), Mapping) else {}
    s2 = plan.get("stage_2_palette") if isinstance(plan.get("stage_2_palette"), Mapping) else {}
    s3 = plan.get("stage_3_page_routes") if isinstance(plan.get("stage_3_page_routes"), list) else []
    routes: List[str] = []
    adjacent_repeats: List[int] = []

    if plan:
        if not s1.get("style"):
            findings.append(_finding("missing_stage1_style", "error", "Missing stage_1_style.style."))
        if not s2.get("theme"):
            findings.append(_finding("missing_stage2_palette", "error", "Missing stage_2_palette.theme."))
        if not s3:
            findings.append(_finding("missing_stage3_routes", "error", "Missing stage_3_page_routes."))
        elif slides and len(s3) != len(slides):
            findings.append(_finding("route_slide_count_mismatch", "error",
                                     f"stage_3_page_routes has {len(s3)} entries for {len(slides)} slides."))
        hero_t = str(plan.get("hero_theme") or s2.get("theme") or "")
        content_t = str(plan.get("content_theme") or s2.get("theme") or "")
        if hero_t and content_t and hero_t != content_t:
            findings.append(_finding("multi_theme_drift", "error",
                                     f"Single-tone violation: hero_theme={hero_t!r} != content_theme={content_t!r}."))
        slide_themes = {str(s.get("theme") or "").strip() for s in slides if str(s.get("theme") or "").strip()}
        if len(slide_themes) > 1:
            findings.append(_finding("per_slide_theme_drift", "warning",
                                     f"Slides override multiple themes: {', '.join(sorted(slide_themes))}."))
        polarities = {str(r.get("polarity") or "").strip() for r in s3 if isinstance(r, Mapping) and r.get("polarity")}
        if len(polarities) > 1:
            findings.append(_finding("polarity_flip", "warning",
                                     f"Multiple polarities across page routes: {', '.join(sorted(polarities))}."))

        routes = [str(r.get("route") or "") for r in s3 if isinstance(r, Mapping)]
        is_keynote_sequence = bool(routes) and all(r == "keynote_motion" for r in routes)
        if not is_keynote_sequence:
            for idx in range(1, len(routes)):
                if routes[idx] and routes[idx] == routes[idx - 1]:
                    adjacent_repeats.append(idx + 1)
                    findings.append(_finding("adjacent_route_repetition", "warning",
                                             f"Slide {idx + 1} repeats adjacent route {routes[idx]!r}.", slide=idx + 1))
            if len(routes) >= 3 and len(set(routes)) == 1:
                findings.append(_finding("zero_route_diversity", "error",
                                         f"All {len(routes)} slides share identical route {routes[0]!r}."))

    return {
        "schema": SCHEMA, "section": "art_direction", **_summarize(findings, unchecked=unchecked),
        "style": s1.get("style") or "", "palette": s2.get("theme") or "", "polarity": s2.get("polarity") or "",
        "rhythm": plan.get("rhythm") or ("unified" if s2.get("theme") else ""),
        "slide_count": len(slides) or len(s3), "unique_routes": len({r for r in routes if r}),
        "adjacent_repeat_slides": adjacent_repeats, "findings": findings,
    }


def _extract_slide_metrics(xml_bytes: bytes, slide_num: int) -> Dict[str, Any]:
    root = ET.fromstring(xml_bytes)
    text_runs: List[str] = []
    text_shapes = table_shapes = 0
    picture_shapes = len(root.findall(".//p:pic", _NS))
    for sp in root.findall(".//p:sp", _NS):
        texts = [t.text.strip() for t in sp.findall(".//a:t", _NS) if t.text and t.text.strip()]
        if texts:
            text_shapes += 1
            text_runs.extend(texts)
    for tbl in root.findall(".//a:tbl", _NS):
        texts = [t.text.strip() for t in tbl.findall(".//a:t", _NS) if t.text and t.text.strip()]
        if texts:
            table_shapes += 1
            text_runs.extend(texts)
    font_pts = [round(int(el.attrib["sz"]) / 100.0, 2) for el in root.findall(".//a:rPr", _NS)
                if el.attrib.get("sz", "").isdigit()]
    if not font_pts:
        font_pts = [round(int(el.attrib["sz"]) / 100.0, 2) for el in root.findall(".//a:defRPr", _NS)
                    if el.attrib.get("sz", "").isdigit()]
    combined = " ".join(text_runs)
    editable_shapes = text_shapes + table_shapes
    return {
        "slide": slide_num, "text_shapes": text_shapes, "table_shapes": table_shapes,
        "editable_text_shapes": editable_shapes, "picture_shapes": picture_shapes,
        "text_run_count": len(text_runs), "char_count": len(re.sub(r"\s+", "", combined)),
        "has_editable_text": len(text_runs) > 0 and editable_shapes > 0,
        "is_image_flattened": picture_shapes > 0 and len(text_runs) == 0,
        "is_empty": len(text_runs) == 0 and picture_shapes == 0,
        "min_font_pt": min(font_pts) if font_pts else None, "max_font_pt": max(font_pts) if font_pts else None,
        "small_font_count": sum(1 for pt in font_pts if pt < _MIN_READABLE_PT),
        "hard_small_font_count": sum(1 for pt in font_pts if pt < _HARD_MIN_PT),
        "text_preview": combined[:180], "full_text": combined,
    }


def evaluate_pptx_artifact(
    pptx_path: str | Path,
    *,
    expected_slide_count: Optional[int] = None,
    expected_titles: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Inspect a real ``.pptx`` ZIP/XML archive for editability, font floor, overflow, and title parity."""
    path = Path(pptx_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"PPTX artifact not found: {path}")

    findings: List[Dict[str, Any]] = []
    slides_info: List[Dict[str, Any]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            entries = sorted(
                [(int(m.group(1)), name) for name in zf.namelist() for m in [_SLIDE_PATH_RE.match(name)] if m],
                key=lambda pair: pair[0],
            )
            for slide_num, member in entries:
                slides_info.append(_extract_slide_metrics(zf.read(member), slide_num))
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        findings.append(_finding("corrupt_pptx", "error", f"Failed to parse PPTX OOXML: {exc}"))
        return {"schema": SCHEMA, "section": "pptx", "pptx": str(path), **_summarize(findings),
                "slide_count": 0, "slides": [], "findings": findings}

    total = len(slides_info)
    if total == 0:
        findings.append(_finding("zero_slides", "error", "PPTX archive contains zero slides."))
    if expected_slide_count is not None and total != int(expected_slide_count):
        findings.append(_finding("slide_count_mismatch", "error",
                                 f"Expected {expected_slide_count} slides, found {total}."))

    editable_slides = flattened_slides = empty_slides = 0
    for row in slides_info:
        snum = row["slide"]
        editable_slides += int(row["has_editable_text"])
        if row["is_empty"]:
            empty_slides += 1
            findings.append(_finding("empty_pptx_slide", "error", f"Slide {snum} is blank.", slide=snum))
        elif row["is_image_flattened"]:
            flattened_slides += 1
            findings.append(_finding("image_flattened_slide", "error",
                                     f"Slide {snum} has pictures but zero editable <a:t> text runs.", slide=snum))
        if row["hard_small_font_count"] > 0:
            findings.append(_finding("unreadable_micro_font", "error",
                                     f"Slide {snum} has {row['hard_small_font_count']} run(s) below {_HARD_MIN_PT}pt (min {row['min_font_pt']}pt).", slide=snum))
        elif row["small_font_count"] > 0:
            findings.append(_finding("small_font_size", "warning",
                                     f"Slide {snum} has {row['small_font_count']} run(s) below {_MIN_READABLE_PT}pt (min {row['min_font_pt']}pt).", slide=snum))
        if row["char_count"] > _OVERFLOW_CHAR_THRESHOLD:
            findings.append(_finding("text_overflow_risk", "warning",
                                     f"Slide {snum} has {row['char_count']} chars (>{_OVERFLOW_CHAR_THRESHOLD} budget).", slide=snum))

    title_matches = title_checked = 0
    for idx, exp_title in enumerate(expected_titles or (), start=1):
        exp_clean = _norm_text(exp_title)
        if not exp_clean:
            continue
        title_checked += 1
        if idx <= total and exp_clean in _norm_text(slides_info[idx - 1]["full_text"]):
            title_matches += 1
        else:
            findings.append(_finding("title_parity_mismatch", "error",
                                     f"Slide {idx} PPTX text missing expected title {exp_title!r}.", slide=idx))

    return {
        "schema": SCHEMA, "section": "pptx", "pptx": str(path), **_summarize(findings),
        "slide_count": total, "editable_slide_count": editable_slides, "flattened_slide_count": flattened_slides,
        "empty_slide_count": empty_slides,
        "non_image_flattened_ratio": round(editable_slides / float(total), 3) if total else 0.0,
        "title_parity_ratio": round(title_matches / float(title_checked), 3) if title_checked else None,
        "total_text_runs": sum(r["text_run_count"] for r in slides_info),
        "slides": [{k: v for k, v in r.items() if k != "full_text"} for r in slides_info],
        "findings": findings,
    }


def _inspect_html_fallback(html_path: Path) -> Dict[str, Any]:
    raw = html_path.read_text(encoding="utf-8")
    sections = re.findall(r"<section\b[^>]*class=[\"'][^\"']*slide[^\"']*[\"'][^>]*>", raw, flags=re.I)
    headings = [h for h in (html_lib.unescape(_TAG_RE.sub("", m)).strip()
                            for m in re.findall(r"<h[12]\b[^>]*>(.*?)</h[12]>", raw, flags=re.I | re.S)) if h]
    findings = []
    if not raw.strip():
        findings.append(_finding("empty_html", "error", "HTML deck file is empty."))
    if not sections:
        findings.append(_finding("no_slide_sections", "warning", "No <section class='slide'> elements detected."))
    return {**_summarize(findings, unchecked=1), "source": str(html_path), "slide_count": len(sections),
            "extracted_titles": headings, "browser_measured": False, "findings": findings}


def evaluate_studio_delivery(
    html_path: Optional[str | Path] = None,
    pptx_path: Optional[str | Path] = None,
    deck_spec: Optional[Any] = None,
    *,
    expected_titles: Optional[Sequence[str]] = None,
    run_html_audit: bool = True,
) -> Dict[str, Any]:
    """Combine Art Director, HTML deck review, and real PPTX inspection into ``folovo.visual-eval/1``."""
    spec_obj: Optional[Dict[str, Any]] = None
    if isinstance(deck_spec, (str, Path)):
        spec_obj = json.loads(Path(deck_spec).expanduser().resolve().read_text(encoding="utf-8"))
    elif isinstance(deck_spec, Mapping):
        spec_obj = dict(deck_spec)

    art_eval = html_eval = pptx_eval = None
    all_findings: List[Dict[str, Any]] = []
    unchecked = 0
    inferred_titles = list(expected_titles or ())
    inferred_count: Optional[int] = None

    if spec_obj is not None:
        art_eval = evaluate_art_direction(spec_obj)
        all_findings.extend(dict(f, layer="art_direction") for f in art_eval.get("findings") or [])
        unchecked += int((art_eval.get("counts") or {}).get("unchecked") or 0)
        if isinstance(spec_obj.get("slides"), list):
            inferred_count = len(spec_obj["slides"])
            if not inferred_titles:
                inferred_titles = [str(s.get("title") or "") for s in spec_obj["slides"] if isinstance(s, Mapping)]

    if html_path is not None and str(html_path).strip():
        hp = Path(html_path).expanduser().resolve()
        if not hp.is_file():
            raise FileNotFoundError(f"HTML deck not found: {hp}")
        audited = None
        if run_html_audit:
            try:
                audited = deck_workbench.audit_deck_file(str(hp), mode="creative")
            except Exception:
                audited = None
        if isinstance(audited, dict):
            rev = audited.get("review") or {}
            rev_verdict = str(audited.get("verdict") or rev.get("verdict") or "UNCHECKED")
            if rev_verdict == "UNCHECKED":
                unchecked += 1
            html_eval = {
                "source": str(hp), "ok": bool(audited.get("ok")), "verdict": rev_verdict,
                "slide_count": int(audited.get("slide_count") or 0),
                "browser_measured": rev_verdict != "UNCHECKED",
                "counts": rev.get("counts") or {}, "findings": list(rev.get("findings") or []),
            }
            for f in html_eval["findings"]:
                sev = str(f.get("severity") or "warning").lower()
                if sev in ("error", "warning"):
                    all_findings.append(dict(_finding(
                        str(f.get("id") or f.get("code") or "html_finding"), sev,
                        str(f.get("message") or f.get("detail") or "HTML finding"), slide=f.get("page"),
                    ), layer="html"))
            inferred_count = inferred_count or html_eval["slide_count"] or None
        else:
            html_eval = _inspect_html_fallback(hp)
            unchecked += 1
            all_findings.extend(dict(f, layer="html") for f in html_eval.get("findings") or [])
            inferred_titles = inferred_titles or list(html_eval.get("extracted_titles") or [])
            inferred_count = inferred_count or html_eval.get("slide_count") or None

    if pptx_path is not None and str(pptx_path).strip():
        pptx_eval = evaluate_pptx_artifact(
            pptx_path, expected_slide_count=inferred_count, expected_titles=inferred_titles or None,
        )
        all_findings.extend(dict(f, layer="pptx") for f in pptx_eval.get("findings") or [])

    if art_eval is None and html_eval is None and pptx_eval is None:
        unchecked += 1
        all_findings.append(_finding("no_artifacts_provided", "warning", "No deck_spec, html_path, or pptx_path provided."))

    return {
        "schema": SCHEMA, **_summarize(all_findings, unchecked=unchecked),
        "art_direction": art_eval, "html_review": html_eval, "pptx_eval": pptx_eval,
        "findings": all_findings,
        "boundary": "Mechanical visual & editability evaluation; human aesthetic signoff remains separate.",
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m folovo.visual_eval")
    parser.add_argument("--spec", default="")
    parser.add_argument("--html", default="")
    parser.add_argument("--pptx", default="")
    parser.add_argument("--no-html-audit", action="store_true")
    args = parser.parse_args(argv)
    report = evaluate_studio_delivery(
        html_path=args.html or None, pptx_path=args.pptx or None,
        deck_spec=args.spec or None, run_html_audit=not args.no_html_audit,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["verdict"] in ("PASS", "PASS_WITH_GAP") else 1


if __name__ == "__main__":
    raise SystemExit(main())
