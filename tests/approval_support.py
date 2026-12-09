from __future__ import annotations

from typing import Any, Dict

from folovo import approval, review


def approve(project: str, draft_id: str = "D1", *, actor: str = "tester",
            allow_unchecked: bool = False, exception_reason: str = "",
            note: str = "") -> Dict[str, Any]:
    preview = review.approval_preview(project, draft_id)
    token = approval.issue_confirmation(
        project, draft_id, preview["review"], actor,
        allow_unchecked=allow_unchecked, exception_reason=exception_reason)
    return review.approve_draft(
        project, draft_id, actor=actor, confirmation_token=token,
        allow_unchecked=allow_unchecked, exception_reason=exception_reason, note=note)
