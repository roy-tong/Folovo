"""Optional bridge to the shared ``ovo_content`` platform knowledge pack.

Folovo stays installable on its own: nothing here is a hard dependency. When the
shared package is importable — installed as ``ovo-lab``, pointed at by
``OVO_LAB_HOME``, or found as a sibling checkout — platform profiles are built
from the versioned knowledge pack instead of the constants in
:mod:`folovo.platforms`. When it is not, the local constants keep working and
the fallback is recorded instead of being hidden.

The pack is data. It decides lengths, tone and required elements; it does not
decide whether a draft is good, and it does not grant a platform permission.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

INTENT = "editorial_insight"
PRODUCT_PREFIX = "folovo."
BOUNDARY = "知识包只提供平台口径；是否可发布仍由质量门与人工审批决定"

#: 本产品声明支持的共享知识包版本区间 ``[min, max_exclusive)``（日期版本）。
#: 升级知识包时先改这里，再改实现；包版本落在区间外不阻断生产，但要在
#: provenance 里如实报告 ``compatible: False``，而不是假装验过。
KNOWLEDGE_PACK_RANGE = {"min": "2026.11.30", "max_exclusive": "2027.06.01"}
COMPAT_BOUNDARY = "版本声明只说明本产品声明支持这一段包，不证明每条规则都被实现覆盖"

_modules: Dict[str, Any] = {}
_missing: set = set()
_last_report: Optional[Dict[str, Any]] = None


def _candidate_roots() -> list:
    roots = []
    env = os.environ.get("OVO_LAB_HOME")
    if env:
        roots.append(Path(env).expanduser())
    for parent in Path(__file__).resolve().parents:
        # 族级仓库改名前的目录名也要认：`临时工作区/<agent>/` 里还有改名前建的
        # 整套 checkout，旧 checkout 里的 Folovo 仍要能取到内容层。
        for name in ("ovo-lab", "ovo-acceptance"):
            candidate = parent / name
            if (candidate / "ovo_content" / "platforms.py").is_file():
                roots.append(candidate)
    return roots


def _load(module_name: str):
    """Import ``ovo_content.<module_name>`` from anywhere we can find it."""
    if module_name in _modules:
        return _modules[module_name]
    if module_name in _missing:
        return None
    try:
        module = importlib.import_module("ovo_content." + module_name)
        _modules[module_name] = module
        return module
    except ImportError:
        pass
    for root in _candidate_roots():
        text = str(root)
        added = text not in sys.path
        if added:
            sys.path.insert(0, text)
        try:
            module = importlib.import_module("ovo_content." + module_name)
            _modules[module_name] = module
            return module
        except ImportError:
            if added and text in sys.path:
                sys.path.remove(text)
    _missing.add(module_name)
    return None


def shared_platforms():
    """Return ``ovo_content.platforms`` when available, else ``None``."""
    return _load("platforms")


def shared_documents():
    return _load("documents")


def shared_artifacts():
    return _load("artifacts")


def shared_deck():
    """Return ``ovo_content.deck`` (the deterministic deck reviewer), else ``None``."""
    return _load("deck")


def shared_tables():
    """Return ``ovo_content.tables`` (organisation-table review), else ``None``."""
    return _load("tables")


def shared_acquisition():
    return _load("acquisition")


def shared_language():
    """Return ``ovo_content.language`` (business-language review), else ``None``."""
    return _load("language")


def shared_voice_modules():
    """Return ``ovo_content.voice_modules`` (capability discovery), else ``None``."""
    return _load("voice_modules")


def voice_identity(record: Dict[str, Any]) -> Dict[str, Any]:
    version = str(record.get("module_version") or record.get("version") or "")
    return {
        "name": str(record.get("name") or ""),
        "home": str(record.get("home") or ""),
        "manifest_version": str(record.get("manifest_version") or ""),
        "module_version": version,
        "version": version,
        "entry": str(record.get("entry") or ""),
        "inputs": list(record.get("inputs") or []),
        "outputs": list(record.get("outputs") or []),
        "manifest_sha256": str(record.get("manifest_sha256") or ""),
        "entry_sha256": str(record.get("entry_sha256") or ""),
        "executables": [dict(item) for item in record.get("executables") or []
                        if isinstance(item, dict)],
    }


MYTASTE_MANIFEST_SCHEMA = "my-taste.modules/1"
LEGACY_MYTASTE_MANIFEST_SCHEMA = "my-voice.modules/1"
#: My Voice owns language and writing behavior; My Taste owns visual direction
#: and document rendering. The combined manifest remains readable for
#: compatibility, but callers can now tell which capability they are using.
VOICE_MODULES = ("voice_profile", "writing_engine")
TASTE_MODULES = ("creative_direction", "document_renderer")
MYTASTE_MODULES = VOICE_MODULES + TASTE_MODULES
#: Optional independently released manifests. A split pack can ship one file
#: per capability without changing the combined compatibility manifest.
SPLIT_MANIFESTS = {
    "voice": ("my-voice.manifest.json", "voice-manifest.json", "manifest.voice.json"),
    "taste": ("my-taste.manifest.json", "taste-manifest.json", "manifest.taste.json"),
}


def module_kind(name: str) -> str:
    if name in VOICE_MODULES:
        return "voice"
    if name in TASTE_MODULES:
        return "taste"
    raise ValueError("unknown My Voice/My Taste module: %s" % name)


def _voice_home(selected_home: Optional[str], *, kind: Optional[str] = None) -> Optional[Path]:
    home = Path.home()
    if selected_home:
        path = Path(selected_home).expanduser()
        return path if path.is_dir() else None
    voice_dirs = (
        home / ".agents" / "skills" / "my-voice",
        home / ".config" / "ovo" / "my-voice",
        home / ".codex" / "skills" / "my-voice",
    )
    taste_dirs = (
        home / ".agents" / "skills" / "my-taste",
        home / ".config" / "ovo" / "my-taste",
        home / ".codex" / "skills" / "my-taste",
    )
    order = (*voice_dirs, *taste_dirs) if kind == "voice" else (*taste_dirs, *voice_dirs)
    for candidate in order:
        if candidate.is_dir():
            return candidate
    return None


def _declared_file(home: Path, value: Any, kind: str) -> Path:
    if not str(value or "").strip():
        raise ValueError("module %s is required" % kind)
    root = home.resolve()
    path = (home / str(value)).resolve()
    if root != path and root not in path.parents:
        raise ValueError("module %s must stay inside My Taste home" % kind)
    if not path.is_file():
        raise ValueError("module %s does not exist: %s" % (kind, value))
    return path


def _sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _split_manifest_paths(home: Path, name: str) -> List[Path]:
    return [home / filename for filename in SPLIT_MANIFESTS[module_kind(name)]]


def _manifest_for_module(home: Path, name: str):
    """Read the first manifest that declares ``name``.

    A split pack may ship a voice-only or taste-only manifest; the combined
    ``manifest.json`` remains the compatibility fallback. Never merge two
    versions of the same module silently.
    """
    candidates = _split_manifest_paths(home, name) + [home / "manifest.json"]
    seen = set()
    last_error = "module not declared"
    for manifest_path in candidates:
        if manifest_path in seen or not manifest_path.is_file():
            continue
        seen.add(manifest_path)
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
        if not isinstance(manifest, dict) or manifest.get("schema") not in (
                MYTASTE_MANIFEST_SCHEMA, LEGACY_MYTASTE_MANIFEST_SCHEMA):
            last_error = "My Taste manifest schema must be %s" % MYTASTE_MANIFEST_SCHEMA
            continue
        if not str(manifest.get("version") or "").strip():
            last_error = "My Taste manifest version is required"
            continue
        modules = manifest.get("modules")
        if not isinstance(modules, dict):
            last_error = "My Taste manifest modules must be an object"
            continue
        spec = modules.get(name)
        if not isinstance(spec, dict):
            last_error = "My Taste module %s is unavailable: not declared" % name
            continue
        return manifest_path, manifest_bytes, manifest, spec
    raise ValueError(last_error)


def _local_voice_record(name: str, home: Path) -> Dict[str, Any]:
    """Read one module directly when ``ovo_content`` is not installed.

    Same schema and path/hash checks as the shared reader, so a standalone
    Folovo install does not silently ignore a valid local My Taste manifest.
    """
    if name not in MYTASTE_MODULES:
        raise ValueError("unknown My Taste module: %s" % name)
    manifest_path, manifest_bytes, manifest, spec = _manifest_for_module(home, name)
    for key in ("version", "entry"):
        if not str(spec.get(key) or "").strip():
            raise ValueError("module %s is required" % key)
    for key in ("inputs", "outputs"):
        if not isinstance(spec.get(key), list):
            raise ValueError("module %s must be an array" % key)
    entry = _declared_file(home, spec["entry"], "entry")
    entry_bytes = entry.read_bytes()
    declarations = spec.get("executables") or []
    if not isinstance(declarations, list):
        raise ValueError("module executables must be an array")
    executables = []
    for declaration in declarations:
        path = _declared_file(home, declaration, "executable")
        executables.append({"path": str(path), "sha256": _sha256(path.read_bytes())})
    return {
        "name": name,
        "home": str(home.resolve()),
        "text": entry_bytes.decode("utf-8"),
        "manifest_path": str(manifest_path),
        "manifest_version": str(manifest["version"]),
        "manifest_kind": module_kind(name),
        "module_version": str(spec["version"]),
        "version": str(spec["version"]),
        "entry": str(entry),
        "inputs": list(spec["inputs"]),
        "outputs": list(spec["outputs"]),
        "manifest_sha256": _sha256(manifest_bytes),
        "entry_sha256": _sha256(entry_bytes),
        "executables": executables,
    }


def load_voice_module(name: str, home: Optional[str] = None) -> Dict[str, Any]:
    """Load actual module text and identity, routing voice vs taste homes by module_kind."""
    try:
        kind = module_kind(name)
    except ValueError:
        kind = "taste"
    if home:
        selected_home: Optional[str] = home
    elif kind == "voice":
        selected_home = (
            os.environ.get("FOLOVO_MYVOICE_HOME")
            or os.environ.get("OVO_MYVOICE_HOME")
            or os.environ.get("MYVOICE_HOME")
            or os.environ.get("FOLOVO_MYTASTE_HOME")
            or os.environ.get("OVO_MYTASTE_HOME")
            or os.environ.get("MYTASTE_HOME")
            or None
        )
    else:
        selected_home = (
            os.environ.get("FOLOVO_MYTASTE_HOME")
            or os.environ.get("OVO_MYTASTE_HOME")
            or os.environ.get("MYTASTE_HOME")
            or os.environ.get("FOLOVO_MYVOICE_HOME")
            or os.environ.get("OVO_MYVOICE_HOME")
            or os.environ.get("MYVOICE_HOME")
            or None
        )
    if selected_home and not Path(selected_home).expanduser().is_dir():
        return {"name": name, "home": selected_home, "text": "", "available": False,
                "reason": "configured My Taste home is not a directory: %s" % selected_home}
    module = shared_voice_modules()
    if module is None or getattr(module, "MANIFEST_SCHEMA", None) == LEGACY_MYTASTE_MANIFEST_SCHEMA:
        root = _voice_home(selected_home, kind=kind)
        if root is None:
            return {"name": name, "home": selected_home or "", "text": "",
                    "available": False, "reason": "My Taste home not found"}
        try:
            return dict(_local_voice_record(name, root), available=True)
        except (OSError, ValueError) as exc:
            return {"name": name, "home": str(root), "text": "", "available": False,
                    "reason": str(exc)}
    recorder = getattr(module, "load_module_record", None)
    if callable(recorder):
        try:
            record = recorder(name, home=selected_home)
        except (OSError, ValueError) as exc:
            return {"name": name, "home": selected_home or "", "text": "", "available": False,
                    "reason": str(exc)}
        if isinstance(record, dict) and isinstance(record.get("text"), str):
            return dict(record, available=True)
    try:
        found = module.discover(selected_home)
        declaration = dict((found.get("modules") or {}).get(name) or {})
        if not declaration and not (found.get("available") or {}).get(name):
            return {"name": name, "home": str(found.get("home") or ""), "text": "",
                    "available": False,
                    "reason": str(found.get("reason") or "module not declared")}
        text = module.load_module(name, home=selected_home)
    except (OSError, ValueError) as exc:
        return {"name": name, "home": selected_home or "", "text": "", "available": False,
                "reason": str(exc)}
    return dict(declaration, name=name, home=str(found.get("home") or ""), text=text,
                manifest_version=str(found.get("version") or ""),
                module_version=str(declaration.get("version") or ""),
                manifest_sha256="", entry_sha256="", executables=[], available=True)


def _topic(rule_id: str) -> str:
    parts = str(rule_id).split(".")
    return ".".join(parts[2:]) if len(parts) > 2 else str(rule_id)


def _apply(profile: Dict[str, Any], topic: str, value: Dict[str, Any]) -> bool:
    if topic == "limit.body":
        for key in ("min", "max", "default"):
            if key in value:
                profile[key] = value[key]
        return True
    if topic == "limit.title":
        if "max" in value:
            profile["title_max"] = value["max"]
    elif topic == "limit.paragraph":
        if "max" in value:
            profile["paragraph_max"] = value["max"]
    elif topic == "editorial.tone":
        if value.get("tone"):
            profile["tone"] = value["tone"]
    elif topic == "editorial.structure":
        if value.get("structure"):
            profile["structure"] = list(value["structure"])
    elif topic == "editorial.requires":
        if "requires" in value:
            profile["requires"] = list(value["requires"] or [])
    elif topic == "editorial.forbids":
        if "forbids" in value:
            profile["forbids"] = list(value["forbids"] or [])
    else:
        return False
    return True


def _compat(version: str) -> Dict[str, Any]:
    """比对当前包版本与本产品声明支持的区间；读不出来就说读不出来。"""
    module = _load("compat")
    if module is None:
        return {"state": "unknown", "version": str(version or ""),
                "reason": "ovo_content.compat not importable; 本次未比对包版本",
                "boundary": COMPAT_BOUNDARY}
    return module.compare(version, KNOWLEDGE_PACK_RANGE["min"],
                          KNOWLEDGE_PACK_RANGE["max_exclusive"])


def _note_usage(report: Dict[str, Any]) -> None:
    """把「这次用的是共享包还是本地常量」记进能力使用日志（不阻断生产）。"""
    from . import capability_log

    shared = report.get("source") == "shared"
    capability_log.record(
        "platform_knowledge_pack",
        status="ok" if shared else "fallback",
        fallback="" if shared else str(report.get("reason") or "shared pack unavailable"),
        detail=str(report.get("pack_version") or ""),
        once_key="knowledge:%s:%s:%s" % (report.get("source"),
                                         report.get("pack_version") or "",
                                         report.get("reason") or ""),
    )


def overlay(profiles: Dict[str, Dict[str, Any]], *, intent: str = INTENT) -> Dict[str, Any]:
    """Overlay shared editorial rules onto ``profiles`` in place.

    Returns the provenance report; the same report is available afterwards via
    :func:`last_report`. A missing pack is a reported fallback, never an error.
    """
    global _last_report
    module = shared_platforms()
    report: Dict[str, Any] = {
        "source": "local",
        "intent": intent,
        "pack_version": "",
        "digest": "",
        "platforms": [],
        "overridden": 0,
        "applied_rules": [],
        "official_gates": [],
        "boundary": BOUNDARY,
        "compatible": None,
        "compatibility": {"state": "unknown",
                          "reason": "未加载共享包，无从比对版本",
                          "boundary": COMPAT_BOUNDARY},
    }
    if module is None:
        report["reason"] = "ovo_content not importable; using local platform constants"
        _last_report = report
        _note_usage(report)
        return report
    try:
        pack = module.load_pack()
        compiler = _load("policy")
        if compiler is not None:
            rules = []
            official_gate_rules = []
            report["effective_policies"] = {}
            for platform in sorted(profiles):
                compiled = compiler.compile_policy({
                    "platform": platform, "artifact_type": "any", "intent": intent,
                }, pack)
                report["effective_policies"][platform] = {
                    "digest": compiled["digest"],
                    "unresolved": compiled.get("unresolved") or [],
                }
                for entry in compiled.get("applied") or []:
                    rid = str(entry.get("rule_id") or "")
                    if rid.startswith(PRODUCT_PREFIX):
                        rules.append(dict(entry, platform=platform))
                    elif str(entry.get("kind") or "") == "official" and _topic(rid).startswith("gate."):
                        official_gate_rules.append(dict(entry, platform=platform))
        else:
            raw_selected = module.select(pack, intent=intent,
                                         kinds=("hard", "official", "editorial_default"))
            rules = [r for r in raw_selected if str(r.get("rule_id") or "").startswith(PRODUCT_PREFIX)]
            official_gate_rules = [
                r for r in raw_selected
                if str(r.get("kind") or "") == "official" and _topic(str(r.get("rule_id") or "")).startswith("gate.")
            ]
            report["policy_fallback"] = "ovo_content.policy unavailable; selected raw rules"
    except Exception as exc:  # noqa: BLE001 知识包坏了不能把内容生产变成失败
        report["reason"] = "shared pack unreadable: %s" % exc
        _last_report = report
        _note_usage(report)
        return report
    registry = pack.get("registry") or {}
    report.update({
        "source": "shared",
        "pack_version": str(registry.get("pack_version") or ""),
        "digest": module.pack_digest(pack),
    })
    compatibility = _compat(report["pack_version"])
    report["compatibility"] = compatibility
    report["compatible"] = compatibility.get("state") == "compatible"
    for rule in rules:
        rule_id = str(rule.get("rule_id") or "")
        if not rule_id.startswith(PRODUCT_PREFIX):
            continue
        platform = str(rule.get("platform") or "")
        profile = profiles.get(platform)
        if profile is None:
            continue
        if not _apply(profile, _topic(rule_id), rule.get("value") or {}):
            continue
        report["overridden"] += 1
        if rule_id not in report["applied_rules"]:
            report["applied_rules"].append(rule_id)
        if platform not in report["platforms"]:
            report["platforms"].append(platform)
    for gate in official_gate_rules:
        rid = str(gate.get("rule_id") or "")
        platform = str(gate.get("platform") or "")
        profile = profiles.get(platform)
        if profile is None:
            continue
        val = gate.get("value") if isinstance(gate.get("value"), dict) else {}
        entry = {
            "rule_id": rid,
            "code": str(val.get("code") or _topic(rid).split(".", 1)[-1]),
            "level": str(val.get("level") or "warning"),
            "detector": val.get("detector"),
            "statement": str(val.get("statement") or ""),
            "fix": str(val.get("fix") or ""),
        }
        gates_list = profile.setdefault("official_gates", [])
        if not any(g.get("rule_id") == rid for g in gates_list):
            gates_list.append(entry)
        if rid not in report["official_gates"]:
            report["official_gates"].append(rid)
    _last_report = report
    _note_usage(report)
    return report


def last_report() -> Dict[str, Any]:
    report = _last_report or {
        "source": "local",
        "intent": INTENT,
        "pack_version": "",
        "digest": "",
        "platforms": [],
        "overridden": 0,
        "applied_rules": [],
        "official_gates": [],
        "boundary": BOUNDARY,
        "reason": "knowledge pack not resolved yet",
    }
    return dict(report)


def provenance() -> Dict[str, Any]:
    """Compact provenance for project/deck records: which knowledge was used."""
    report = last_report()
    compatibility = report.get("compatibility") or {}
    return {
        "source": report.get("source"),
        "pack_version": report.get("pack_version") or "",
        "digest": report.get("digest") or "",
        "intent": report.get("intent") or INTENT,
        # 版本固定：产品声明的区间 + 本次包是否落在里面。``None`` 表示没加载
        # 共享包、无从比对，不是「兼容」。
        "declared_range": dict(KNOWLEDGE_PACK_RANGE),
        "compatible": report.get("compatible"),
        "compat_state": compatibility.get("state") or "unknown",
        "compat_reason": compatibility.get("reason") or "",
    }
