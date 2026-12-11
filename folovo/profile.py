"""Installation profiles: what this Folovo install can actually do.

Three profiles, one package:

* ``core`` — content production with the standard library; no shared quality
  review and no renderer.
* ``professional`` — core + ``ovo-lab`` (``ovo_content.deck`` and the other
  shared reviewers).
* ``creative`` — professional + the shared HTML renderer and My Taste assets.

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
    renderer = knowledge._load("slide_renderer")
    taste_home = deck.mytaste_home()
    creative_direction = knowledge.load_voice_module("creative_direction")
    has_taste = taste_home is not None and creative_direction.get("available", False)
    if shared is not None and renderer is not None and has_taste:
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
            "capability": "shared-html-renderer",
            "install": 'python3 -m pip install "folovo[creative]"',
            "detail": "ovo_content.slide_renderer 不可导入",
        })
    if not has_taste:
        missing.append({
            "capability": "my-taste-assets",
            "install": "安装 My Taste，或设置 FOLOVO_MYTASTE_HOME 指向含 manifest.json 的目录",
            "detail": "创意版需要 My Taste 的创意方向和设计资产",
        })
    return {
        "schema": "folovo.install-profile/1",
        "profile": profile,
        "profiles": list(PROFILES),
        "folovo_version": _version("folovo"),
        "shared_version": _version("ovo-lab"),
        "shared_review": shared is not None,
        "shared_renderer": renderer is not None,
        "my_taste_home": str(taste_home) if taste_home else None,
        "missing": missing,
        "boundary": "Profile detection reports installed capabilities. Visual acceptance requires a reviewed artifact.",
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
