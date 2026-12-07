"""Installation profiles: what this Folovo install can actually do.

Three profiles, one package:

* ``core`` — content production with the standard library; no shared quality
  review and no renderer.
* ``professional`` — core + ``ovo-lab`` (``ovo_content.deck`` and the other
  shared reviewers).
* ``creative`` — professional + a local My Voice renderer.

The profile is detected, not configured. ``folovo profile --require
professional`` exits non-zero when the declared capability is missing, so a
clean install can be checked in CI instead of discovered while exporting.
"""
from __future__ import annotations

from typing import Any, Dict, List

from . import deck, knowledge

PROFILES = ("core", "professional", "creative")
_RANK = {name: index for index, name in enumerate(PROFILES)}


def _version(distribution: str):
    try:
        from importlib import metadata
        return metadata.version(distribution)
    except Exception:  # noqa: BLE001 - missing metadata is an unknown, not a crash
        return None


def detect() -> Dict[str, Any]:
    shared = knowledge.shared_deck()
    renderer = deck.myvoice_home()
    if shared is not None and renderer is not None:
        profile = "creative"
    elif shared is not None:
        profile = "professional"
    else:
        profile = "core"
    missing: List[Dict[str, str]] = []
    if shared is None:
        missing.append({
            "capability": "shared-deck-review",
            "install": 'python3 -m pip install "folovo[professional]"',
            "detail": "ovo_content.deck 不可导入；导出结果只能标 UNCHECKED",
        })
    if renderer is None:
        missing.append({
            "capability": "my-voice-renderer",
            "install": "安装 My Voice，或设置 FOLOVO_MYVOICE_HOME 指向含 registry/render_deck.py 的目录",
            "detail": "缺少渲染器时只生成 deck-brief.json，不产出静态 HTML",
        })
    return {
        "schema": "folovo.install-profile/1",
        "profile": profile,
        "profiles": list(PROFILES),
        "folovo_version": _version("folovo"),
        "shared_version": _version("ovo-lab"),
        "shared_review": shared is not None,
        "my_voice_renderer": str(renderer) if renderer else None,
        "missing": missing,
        "boundary": ("Profile detection only: professional means the shared reviewer imports, "
                     "not that a deck passed it; creative means a renderer exists, not that "
                     "visual acceptance was signed."),
    }


def meets(required: str, detected: Dict[str, Any] = None) -> bool:
    required = str(required or "core")
    if required not in _RANK:
        raise ValueError("unknown profile %r (expected %s)" % (required, ", ".join(PROFILES)))
    detected = detected or detect()
    return _RANK[detected["profile"]] >= _RANK[required]


def command(required: str = "core") -> List[str]:
    """The shortest install command that reaches a profile."""
    required = str(required or "core")
    if required not in _RANK:
        raise ValueError("unknown profile %r (expected %s)" % (required, ", ".join(PROFILES)))
    if required == "core":
        return ["python3", "-m", "pip", "install", "folovo"]
    if required == "professional":
        return ["python3", "-m", "pip", "install", 'folovo[professional]']
    return ["python3", "-m", "pip", "install", 'folovo[creative]']
