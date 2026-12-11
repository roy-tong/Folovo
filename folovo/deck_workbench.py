"""Standalone deck audit, diff, PDF export and PNG visual-QA workbench.

Thin product-side facade over ``ovo_content.deck_inspect`` and
``ovo_content.deck_hygiene``. Allows auditing or diffing any existing
``.html`` or ``.pptx`` deck directly — without running a full article project
from scratch — while enforcing the same ``ovo.deck-review/1``, red-line
confidentiality, business-language, and executive hygiene gates.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import delivery, knowledge


def _require_shared(name: str):
    mod = knowledge._load(name)
    if mod is None:
        raise RuntimeError(
            "共享内容层 ovo_content.%s 不可用；请确认 ovo-lab 已安装或设置 OVO_LAB_HOME" % name
        )
    return mod


def load_redline(redline_path: str = "", terms: Optional[Sequence[str]] = None) -> List[str]:
    items: List[str] = []
    if redline_path:
        hygiene = _require_shared("deck_hygiene")
        items.extend(hygiene.load_redline_policy(redline_path))
    for term in terms or []:
        clean = str(term or "").strip()
        if clean:
            items.append(clean)
    return list(dict.fromkeys(items))


def audit_deck_file(
    path: str,
    *,
    mode: str = "auto",
    redline_path: str = "",
    redline_terms: Optional[Sequence[str]] = None,
    pdf_out: str = "",
    png_dir: str = "",
    expect_pages: int = 0,
    chrome: str = "",
    out: str = "",
) -> Dict[str, Any]:
    """Audit any ``.html``, ``.pptx`` or ``.json`` deck in one product-side call."""
    inspector = _require_shared("deck_inspect")
    redline = load_redline(redline_path, redline_terms)
    result = inspector.inspect_deck(
        path,
        mode=mode,
        redline=redline or None,
        chrome=chrome,
    )
    pdf_info: Optional[Dict[str, Any]] = None
    pdf_check: Optional[Dict[str, Any]] = None
    pngs: List[str] = []
    pages = (result.get("document") or {}).get("pages") or []
    if result.get("kind") == "html":
        if pdf_out:
            pdf_info = inspector.export_html_pdf(result["source"], pdf_out, chrome=chrome)
            expected = int(expect_pages or len(pages))
            pdf_check = delivery.check_pdf(pdf_info["pdf"], expect_pages=expected)
        if png_dir:
            pngs = inspector.render_html_pngs(result["source"], png_dir, len(pages), chrome=chrome)

    review = result.get("review") or {}
    pdf_ok = True if not pdf_check else pdf_check.get("verdict") in ("PASS", "UNCHECKED")
    ok = bool(review.get("ok")) and pdf_ok and not (result.get("redline_raw_hits") or [])
    payload: Dict[str, Any] = {
        "ok": ok,
        "verdict": "FAIL" if not ok and review.get("verdict") != "UNCHECKED" else review.get("verdict"),
        "source": result.get("source"),
        "kind": result.get("kind"),
        "sha256": result.get("sha256"),
        "slide_count": len(pages),
        "redline_checked": len(redline),
        "redline_raw_hits": result.get("redline_raw_hits") or [],
        "review": review,
        "document": result.get("document"),
        "pdf": pdf_info,
        "pdf_check": pdf_check,
        "pngs": pngs,
        "boundary": "机械检查覆盖版式、字号、文字预算、保密红线、内部痕迹与风险页堆积；视觉审美与事实真伪仍需人工核对。",
    }
    if out:
        out_path = Path(out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["report_path"] = str(out_path)
    return payload


def diff_deck_files(old_path: str, new_path: str, *, chrome: str = "") -> Dict[str, Any]:
    """Compare two ``.pptx``, ``.html`` or ``.json`` decks (pages + review regressions)."""
    inspector = _require_shared("deck_inspect")
    return inspector.diff_decks(old_path, new_path, chrome=chrome)
