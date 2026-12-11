"""Folovo deck facade.

Brief construction lives in :mod:`folovo.slide_plan`, the shared review in
:mod:`folovo.deck_audit` and rendering/publication in
:mod:`folovo.deck_render`. This module keeps the public names stable.
"""
from __future__ import annotations

# Compatibility imports: tests and callers patch ``folovo.deck.subprocess.run``
# and friends; keep the module objects reachable from this facade.
import fcntl  # noqa: F401
import hashlib  # noqa: F401
import json  # noqa: F401
import shutil  # noqa: F401
import subprocess  # noqa: F401
import tempfile  # noqa: F401

from .deck_audit import (
    _local_discharge,
    _local_text_collisions,
    _stable_finding_id,
    _stabilize_findings,
    enforce_deck_review,
    run_deck_review,
)
from .deck_render import (
    _creative_brief_for_renderer,
    _creative_shell,
    _creative_text,
    _executable_change_error,
    _note_render,
    _publish_render_output,
    _render_creative_with_mytaste,
    _render_publication_lock,
    _validate_render_output,
    _write_notes,
    apply_creative,
    export_deck,
    render_builtin_deck,
)
from .slide_plan import (
    BRIEF_SCHEMA,
    CREATIVE_ACCEPTANCE,
    DECK_SCHEMA,
    DECK_TIERS,
    DRAFT_TIER,
    REVIEW_SCHEMA,
    SLOT_BUDGET,
    TIER_NOTES,
    _agenda_page,
    _appendix_page,
    _apply_measurements,
    _approved_platform_variant,
    _brief_role,
    _brief_slide_title,
    _brief_spine,
    _brief_text_chars,
    _brief_visible_text,
    _discover_direction,
    _fact_rows,
    _gap_text,
    _metrics_from_rows,
    _outline_steps,
    _platform_name,
    _preferred_ids,
    _review_for,
    _rows_from_facts,
    _section_pages,
    _slot_texts,
    _topic_for,
    _variant_count,
    _VisibleText,
    audit_brief,
    build_brief,
    build_review_document,
    creative_direction,
    design_system,
    document_renderer,
    mytaste_home,
    normalize_tier,
    plan_from_brief,
    renderer_identity,
)

__all__ = [
    "BRIEF_SCHEMA",
    "CREATIVE_ACCEPTANCE",
    "DECK_SCHEMA",
    "DECK_TIERS",
    "DRAFT_TIER",
    "REVIEW_SCHEMA",
    "SLOT_BUDGET",
    "TIER_NOTES",
    "apply_creative",
    "audit_brief",
    "build_brief",
    "build_review_document",
    "creative_direction",
    "design_system",
    "document_renderer",
    "enforce_deck_review",
    "export_deck",
    "mytaste_home",
    "normalize_tier",
    "plan_from_brief",
    "render_builtin_deck",
    "renderer_identity",
    "run_deck_review",
]
