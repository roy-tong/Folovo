from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import secrets
import shutil
import struct
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

RUN_SCHEMA = "folovo.evaluation-run/1"
PACKET_SCHEMA = "folovo.review-packet/1"
MAPPING_SCHEMA = "folovo.evaluation-mapping/1"
REVIEW_SCHEMA = "folovo.review-submission/1"
REVEAL_SCHEMA = "folovo.evaluation-reveal/1"
REPORT_SCHEMA = "folovo.evaluation-report/1"
ADOPTION_SCHEMA = "folovo.adoption-record/1"
ADOPTION_VALUES = ("direct", "edit_then_use", "rejected")
ATTESTATION_FIELDS = ("independent", "not_producer", "no_private_mapping_access")
MIN_IMAGE_WIDTH = 320
MIN_IMAGE_HEIGHT = 200


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def file_sha256(path: os.PathLike[str] | str) -> str:
    digest = hashlib.sha256()
    with Path(path).expanduser().open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def _canonical_hash(value: Dict[str, Any]) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _write_json(path: Path, value: Dict[str, Any], private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        if private:
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _read_json(path: Path) -> Dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("evaluation JSON must be an object: %s" % path)
    return value


def _root(run_dir: os.PathLike[str] | str) -> Path:
    return Path(run_dir).expanduser().resolve()


def _manifest(root: Path) -> Dict[str, Any]:
    value = _read_json(root / "run.json")
    if value.get("schema") != RUN_SCHEMA:
        raise ValueError("not a Folovo evaluation run")
    return value


def _mapping(root: Path, manifest: Dict[str, Any]) -> Dict[str, Any]:
    path = root / "private" / "mapping.json"
    value = _read_json(path)
    if value.get("schema") != MAPPING_SCHEMA:
        raise ValueError("invalid private evaluation mapping")
    expected = str(manifest.get("mapping_sha256") or "")
    if not expected or not hmac.compare_digest(file_sha256(path), expected):
        raise ValueError("private mapping tamper detected")
    return value


@contextmanager
def _locked(root: Path):
    path = root / ".evaluation.lock"
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("evaluation run is locked by another operation")
    try:
        os.close(fd)
        yield
    finally:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def _packet_artifact(root: Path, packet: Dict[str, Any]) -> Path:
    return root / "packets" / str(packet["packet_id"]) / str(packet["artifact_name"])


def _verify_packets(root: Path, manifest: Dict[str, Any]) -> None:
    for packet in manifest.get("packets") or []:
        artifact = _packet_artifact(root, packet)
        if not artifact.is_file() or not hmac.compare_digest(file_sha256(artifact), str(packet["source_sha256"])):
            raise ValueError("candidate packet tamper detected: %s" % packet.get("packet_id"))
        packet_path = artifact.parent / "packet.json"
        if not hmac.compare_digest(file_sha256(packet_path), str(packet["packet_sha256"])):
            raise ValueError("candidate packet metadata tamper detected: %s" % packet.get("packet_id"))


def list_packets(run_dir: os.PathLike[str] | str) -> List[Dict[str, Any]]:
    root = _root(run_dir)
    manifest = _manifest(root)
    _verify_packets(root, manifest)
    return [
        {
            "packet_id": row["packet_id"],
            "source_sha256": row["source_sha256"],
            "artifact": str(_packet_artifact(root, row)),
            "packet": str(_packet_artifact(root, row).parent / "packet.json"),
        }
        for row in manifest.get("packets") or []
    ]


def prepare(
    candidates: Iterable[os.PathLike[str] | str | Dict[str, Any]],
    out_dir: os.PathLike[str] | str,
    title: str = "",
    rubric: Optional[Dict[str, Any]] = None,
    visual_required: bool = True,
) -> Dict[str, Any]:
    sources: List[Path] = []
    for candidate in candidates:
        raw = candidate.get("path") if isinstance(candidate, dict) else candidate
        if not raw:
            raise ValueError("every candidate needs a source path")
        path = Path(raw).expanduser().resolve()
        if not path.is_file():
            raise ValueError("candidate is not a readable file: %s" % path)
        sources.append(path)
    if not sources:
        raise ValueError("at least one authorized candidate output is required")
    root = _root(out_dir)
    root.mkdir(parents=True, exist_ok=False)
    (root / "packets").mkdir()
    (root / "private" / "reviews").mkdir(parents=True)
    created_at = _now()
    run_id = "eval_" + created_at[:10].replace("-", "") + "_" + secrets.token_hex(6)
    packets: List[Dict[str, Any]] = []
    private_candidates: List[Dict[str, Any]] = []
    for source in sources:
        packet_id = "pkt_" + secrets.token_hex(16)
        digest = file_sha256(source)
        suffix = source.suffix.lower() if re_safe_suffix(source.suffix) else ""
        artifact_name = "artifact" + suffix
        packet_dir = root / "packets" / packet_id
        packet_dir.mkdir()
        artifact = packet_dir / artifact_name
        shutil.copyfile(str(source), str(artifact))
        if not hmac.compare_digest(file_sha256(artifact), digest):
            raise ValueError("candidate copy hash mismatch")
        packet_document = {
            "schema": PACKET_SCHEMA,
            "run_id": run_id,
            "packet_id": packet_id,
            "source_sha256": digest,
            "artifact": str(artifact),
            "instructions": "Review only the supplied artifact; do not seek candidate origin or private mapping.",
        }
        packet_path = packet_dir / "packet.json"
        _write_json(packet_path, packet_document)
        packets.append({
            "packet_id": packet_id,
            "source_sha256": digest,
            "artifact_name": artifact_name,
            "packet_sha256": file_sha256(packet_path),
        })
        private_candidates.append({
            "packet_id": packet_id,
            "candidate_id": "cnd_" + secrets.token_hex(16),
            "source_path": str(source),
            "source_sha256": digest,
        })
    secrets.SystemRandom().shuffle(packets)
    position = {row["packet_id"]: index for index, row in enumerate(packets)}
    private_candidates.sort(key=lambda row: position[row["packet_id"]])
    mapping = {
        "schema": MAPPING_SCHEMA,
        "run_id": run_id,
        "candidates": private_candidates,
    }
    mapping_path = root / "private" / "mapping.json"
    _write_json(mapping_path, mapping, private=True)
    manifest = {
        "schema": RUN_SCHEMA,
        "run_id": run_id,
        "title": str(title or ""),
        "rubric": rubric or {},
        "visual_required": bool(visual_required),
        "created_at": created_at,
        "status": "prepared",
        "result": "not_run",
        "review_status": "pending_human_review",
        "review_ids": [],
        "revealed_at": None,
        "selected_packet_id": None,
        "mapping_sha256": file_sha256(mapping_path),
        "packets": packets,
        "adoption": {
            "status": "not_run",
            "decision": None,
            "packet_id": None,
            "artifact_sha256": None,
        },
    }
    _write_json(root / "run.json", manifest)
    result = report(root)
    result["run_dir"] = str(root)
    result["packets"] = list_packets(root)
    return result


def re_safe_suffix(suffix: str) -> bool:
    return bool(suffix) and len(suffix) <= 12 and suffix[1:].replace("_", "").isalnum()


def _score(value: Any, field: str) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("%s must be a finite numeric score" % field)
    if value < 0 or value > 5:
        raise ValueError("%s must be between 0 and 5" % field)
    return value


def _hard_failures(value: Any) -> List[Dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("hard_failures must be a list")
    rows = []
    for item in value:
        if isinstance(item, str) and item.strip():
            rows.append({"code": item.strip(), "detail": ""})
        elif isinstance(item, dict) and str(item.get("code") or "").strip():
            rows.append({"code": str(item["code"]).strip(), "detail": str(item.get("detail") or "")})
        else:
            raise ValueError("each hard failure needs a non-empty code")
    return rows


def _png_dimensions(data: bytes) -> Tuple[int, int]:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not PNG")
    offset = 8
    kinds = set()
    width = height = 0
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(data):
            raise ValueError("truncated PNG")
        payload = data[offset + 8:offset + 8 + length]
        checksum = struct.unpack(">I", data[offset + 8 + length:end])[0]
        if zlib_crc32(kind + payload) != checksum:
            raise ValueError("invalid PNG checksum")
        kinds.add(kind)
        if kind == b"IHDR" and length == 13:
            width, height = struct.unpack(">II", payload[:8])
        offset = end
        if kind == b"IEND":
            break
    if not {b"IHDR", b"IDAT", b"IEND"}.issubset(kinds) or offset != len(data):
        raise ValueError("incomplete PNG")
    return width, height


def zlib_crc32(value: bytes) -> int:
    import zlib
    return zlib.crc32(value) & 0xFFFFFFFF


def _gif_dimensions(data: bytes) -> Tuple[int, int]:
    if len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a") or not data.endswith(b";"):
        raise ValueError("invalid GIF")
    return struct.unpack("<HH", data[6:10])


def _jpeg_dimensions(data: bytes) -> Tuple[int, int]:
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        raise ValueError("invalid JPEG")
    offset = 2
    while offset + 4 <= len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        marker = data[offset + 1]
        offset += 2
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            continue
        if offset + 2 > len(data):
            break
        length = struct.unpack(">H", data[offset:offset + 2])[0]
        if length < 2 or offset + length > len(data):
            raise ValueError("truncated JPEG")
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if length < 7:
                raise ValueError("invalid JPEG frame")
            height, width = struct.unpack(">HH", data[offset + 3:offset + 7])
            return width, height
        offset += length
    raise ValueError("JPEG has no image dimensions")


def _webp_dimensions(data: bytes) -> Tuple[int, int]:
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("invalid WebP")
    kind = data[12:16]
    if kind == b"VP8X":
        width = 1 + int.from_bytes(data[24:27], "little")
        height = 1 + int.from_bytes(data[27:30], "little")
        return width, height
    if kind == b"VP8L" and data[20:21] == b"\x2f":
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if kind == b"VP8 " and data[23:26] == b"\x9d\x2a":
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    raise ValueError("WebP has no supported image dimensions")


def _image_dimensions(path: Path) -> Tuple[str, int, int]:
    data = path.read_bytes()
    parsers = (
        ("PNG", _png_dimensions),
        ("JPEG", _jpeg_dimensions),
        ("GIF", _gif_dimensions),
        ("WebP", _webp_dimensions),
    )
    for name, parser in parsers:
        try:
            width, height = parser(data)
        except ValueError:
            continue
        if width < MIN_IMAGE_WIDTH or height < MIN_IMAGE_HEIGHT:
            raise ValueError("visual evidence image is not full size: %sx%s" % (width, height))
        return name, width, height
    raise ValueError("visual evidence must be a real PNG, JPEG, GIF or WebP image")


def _visual_file(raw: Any, expected_kind: str) -> Dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("path"):
        raise ValueError("visual evidence needs a file path")
    if raw.get("kind") != expected_kind:
        raise ValueError("visual evidence kind must be %s" % expected_kind)
    path = Path(str(raw["path"])).expanduser().resolve()
    if not path.is_file():
        raise ValueError("visual evidence file does not exist")
    digest = file_sha256(path)
    declared = str(raw.get("sha256") or "")
    if not declared or not hmac.compare_digest(digest, declared):
        raise ValueError("visual evidence sha256 hash does not match")
    image_format, width, height = _image_dimensions(path)
    return {
        "path": str(path),
        "sha256": digest,
        "kind": expected_kind,
        "format": image_format,
        "width": width,
        "height": height,
        "page": raw.get("page"),
    }


def _visual(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("visual review must be an object")
    evidence = raw.get("evidence")
    if not isinstance(evidence, dict):
        raise ValueError("visual review needs actual evidence")
    full_size = evidence.get("full_size")
    if not isinstance(full_size, list) or not full_size:
        raise ValueError("visual evidence requires full_size rendered pages")
    if not evidence.get("contact_sheet"):
        raise ValueError("visual evidence requires a contact_sheet")
    return {
        "score": _score(raw.get("score"), "visual.score"),
        "notes": str(raw.get("notes") or ""),
        "hard_failures": _hard_failures(raw.get("hard_failures")),
        "evidence": {
            "full_size": [_visual_file(item, "rendered_page") for item in full_size],
            "contact_sheet": _visual_file(evidence.get("contact_sheet"), "contact_sheet"),
        },
    }


def _normalize_submission(root: Path, manifest: Dict[str, Any], submission: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(submission, dict):
        raise ValueError("review submission must be an object")
    reviewer = submission.get("reviewer")
    if not isinstance(reviewer, dict) or not str(reviewer.get("id") or "").strip():
        raise ValueError("independent reviewer identity is required")
    if reviewer.get("kind") != "human":
        raise ValueError("independent visual acceptance requires a human reviewer, not the producing agent")
    attestation = submission.get("attestation")
    if not isinstance(attestation, dict) or any(attestation.get(field) is not True for field in ATTESTATION_FIELDS):
        raise ValueError("reviewer attestation must affirm independence, not_producer and no_private_mapping_access")
    rows = submission.get("reviews")
    if not isinstance(rows, list):
        raise ValueError("reviews must be a list")
    expected = {row["packet_id"] for row in manifest.get("packets") or []}
    seen = set()
    normalized = []
    for row in rows:
        if not isinstance(row, dict) or row.get("packet_id") not in expected:
            raise ValueError("review references an unknown packet")
        packet_id = str(row["packet_id"])
        if packet_id in seen:
            raise ValueError("duplicate packet review")
        seen.add(packet_id)
        content = row.get("content")
        if not isinstance(content, dict):
            raise ValueError("content review must be an object")
        item = {
            "packet_id": packet_id,
            "content": {
                "score": _score(content.get("score"), "content.score"),
                "notes": str(content.get("notes") or ""),
                "hard_failures": _hard_failures(content.get("hard_failures")),
            },
            "hard_failures": _hard_failures(row.get("hard_failures")),
        }
        if manifest.get("visual_required"):
            item["visual"] = _visual(row.get("visual"))
        normalized.append(item)
    if seen != expected:
        raise ValueError("review must cover every packet exactly once")
    return {
        "reviewer": {"id": str(reviewer["id"]).strip(), "kind": "human"},
        "attestation": {field: True for field in ATTESTATION_FIELDS},
        "reviews": normalized,
    }


def _review_hash(record: Dict[str, Any]) -> str:
    return _canonical_hash({
        "review_id": record["review_id"],
        "locked_at": record["locked_at"],
        "reviewer": record["reviewer"],
        "attestation": record["attestation"],
        "reviews": record["reviews"],
    })


def _reviews(root: Path, manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    for review_id in manifest.get("review_ids") or []:
        record = _read_json(root / "private" / "reviews" / (review_id + ".json"))
        if record.get("schema") != REVIEW_SCHEMA or not hmac.compare_digest(
                _review_hash(record), str(record.get("submission_sha256") or "")):
            raise ValueError("locked review tamper detected: %s" % review_id)
        rows.append(record)
    return rows


def submit(run_dir: os.PathLike[str] | str, submission: Dict[str, Any]) -> Dict[str, Any]:
    root = _root(run_dir)
    with _locked(root):
        manifest = _manifest(root)
        if manifest.get("status") != "prepared":
            raise ValueError("reviews are locked after reveal")
        _verify_packets(root, manifest)
        _mapping(root, manifest)
        normalized = _normalize_submission(root, manifest, submission)
        existing = _reviews(root, manifest)
        reviewer_id = normalized["reviewer"]["id"]
        if any(row["reviewer"]["id"] == reviewer_id for row in existing):
            raise ValueError("reviewer already has a locked review")
        review_id = "rev_" + secrets.token_hex(16)
        record = dict(normalized)
        record.update({
            "schema": REVIEW_SCHEMA,
            "review_id": review_id,
            "locked_at": _now(),
        })
        record["submission_sha256"] = _review_hash(record)
        _write_json(root / "private" / "reviews" / (review_id + ".json"), record, private=True)
        manifest["review_ids"] = list(manifest.get("review_ids") or []) + [review_id]
        manifest["review_status"] = "locked_pending_reveal"
        _write_json(root / "run.json", manifest)
        return record


def _mean(values: List[float | int]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _revealed_candidates(manifest: Dict[str, Any], mapping: Dict[str, Any],
                         reviews: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_packet = {row["packet_id"]: row for row in mapping["candidates"]}
    candidates = []
    for packet in manifest.get("packets") or []:
        packet_id = packet["packet_id"]
        source = by_packet.get(packet_id)
        if not source or not hmac.compare_digest(str(source["source_sha256"]), str(packet["source_sha256"])):
            raise ValueError("private mapping does not match packet hashes")
        source_path = Path(source["source_path"])
        if not source_path.is_file() or not hmac.compare_digest(file_sha256(source_path), str(packet["source_sha256"])):
            raise ValueError("candidate source tamper detected: %s" % packet_id)
        packet_reviews = [next(item for item in review["reviews"] if item["packet_id"] == packet_id)
                          for review in reviews]
        hard_failures = []
        for item in packet_reviews:
            for scope in ("content", "visual"):
                for failure in (item.get(scope) or {}).get("hard_failures") or []:
                    hard_failures.append(dict(failure, scope=scope))
            for failure in item.get("hard_failures") or []:
                hard_failures.append(dict(failure, scope="review"))
        visual_acceptance = "not_applicable"
        if manifest.get("visual_required"):
            visual_acceptance = "fail" if any(row.get("visual", {}).get("hard_failures") for row in packet_reviews) else "pass"
        content_acceptance = "fail" if any(row["content"].get("hard_failures") for row in packet_reviews) else "pass"
        accepted = not hard_failures and visual_acceptance in ("pass", "not_applicable") and content_acceptance == "pass"
        candidates.append({
            "packet_id": packet_id,
            "candidate_id": source["candidate_id"],
            "source_path": source["source_path"],
            "source_sha256": source["source_sha256"],
            "content_score": _mean([row["content"]["score"] for row in packet_reviews]),
            "visual_score": _mean([row["visual"]["score"] for row in packet_reviews]) if manifest.get("visual_required") else None,
            "content_acceptance": content_acceptance,
            "visual_acceptance": visual_acceptance,
            "hard_failures": hard_failures,
            "accepted": accepted,
            "review_count": len(packet_reviews),
        })
    return candidates


def reveal(run_dir: os.PathLike[str] | str) -> Dict[str, Any]:
    root = _root(run_dir)
    with _locked(root):
        manifest = _manifest(root)
        if manifest.get("status") == "revealed":
            _verify_packets(root, manifest)
            return _read_json(root / "revealed.json")
        if manifest.get("status") != "prepared":
            raise ValueError("evaluation run cannot be revealed")
        _verify_packets(root, manifest)
        mapping = _mapping(root, manifest)
        reviews = _reviews(root, manifest)
        if not reviews:
            raise ValueError("reveal requires at least one complete locked pre-reveal review")
        candidates = _revealed_candidates(manifest, mapping, reviews)
        revealed = {
            "schema": REVEAL_SCHEMA,
            "run_id": manifest["run_id"],
            "status": "revealed",
            "revealed_at": _now(),
            "review_count": len(reviews),
            "candidates": candidates,
        }
        _write_json(root / "revealed.json", revealed)
        manifest["status"] = "revealed"
        manifest["result"] = "pass" if any(row["accepted"] for row in candidates) else "fail"
        manifest["revealed_at"] = revealed["revealed_at"]
        manifest["review_status"] = "revealed"
        _write_json(root / "run.json", manifest)
        return revealed


def _verify_adoption_artifact(record: Dict[str, Any]) -> None:
    if record.get("decision") in ("direct", "edit_then_use"):
        path = Path(str(record.get("artifact_path") or ""))
        if not path.is_file() or not hmac.compare_digest(file_sha256(path), str(record.get("artifact_sha256"))):
            raise ValueError("adoption artifact tamper detected")


def adopt(
    run_dir: os.PathLike[str] | str,
    decision: str,
    packet_id: Optional[str] = None,
    artifact_path: Optional[os.PathLike[str] | str] = None,
    actor: str = "",
    reason: str = "",
) -> Dict[str, Any]:
    root = _root(run_dir)
    if decision not in ADOPTION_VALUES:
        raise ValueError("adoption decision must be direct, edit_then_use or rejected")
    if not str(actor or "").strip():
        raise ValueError("adoption requires a real actor identity")
    with _locked(root):
        manifest = _manifest(root)
        if manifest.get("status") != "revealed":
            raise ValueError("adoption requires revealed locked reviews")
        if (manifest.get("adoption") or {}).get("status") != "not_run":
            raise ValueError("adoption is already locked")
        _verify_packets(root, manifest)
        mapping = _mapping(root, manifest)
        _reviews(root, manifest)
        revealed = _read_json(root / "revealed.json")
        selected = None
        if decision != "rejected":
            if not packet_id:
                raise ValueError("adoption requires the selected packet_id")
            selected = next((row for row in revealed["candidates"] if row["packet_id"] == packet_id), None)
            if selected is None:
                raise ValueError("selected packet is not in this evaluation")
            if not selected["accepted"]:
                raise ValueError("candidate with hard failures or without acceptance cannot be adopted")
        artifact = None
        artifact_hash = None
        if decision in ("direct", "edit_then_use"):
            if not artifact_path:
                raise ValueError("actual adoption requires the used artifact path")
            artifact = Path(artifact_path).expanduser().resolve()
            if not artifact.is_file():
                raise ValueError("adopted artifact does not exist")
            artifact_hash = file_sha256(artifact)
        if decision == "direct" and not hmac.compare_digest(str(artifact_hash), str(selected["source_sha256"])):
            raise ValueError("direct adoption requires hash equality with the selected candidate")
        record = {
            "schema": ADOPTION_SCHEMA,
            "run_id": manifest["run_id"],
            "decision": decision,
            "packet_id": packet_id if decision != "rejected" else None,
            "candidate_id": selected["candidate_id"] if selected else None,
            "selected_source_sha256": selected["source_sha256"] if selected else None,
            "artifact_path": str(artifact) if artifact else None,
            "artifact_sha256": artifact_hash,
            "actor": str(actor).strip(),
            "reason": str(reason or ""),
            "adopted_at": _now(),
        }
        _write_json(root / "adoption.json", record)
        manifest["selected_packet_id"] = record["packet_id"]
        manifest["adoption"] = {
            "status": "recorded",
            "decision": decision,
            "packet_id": record["packet_id"],
            "artifact_sha256": artifact_hash,
        }
        _write_json(root / "run.json", manifest)
        return record


def report(run_dir: os.PathLike[str] | str) -> Dict[str, Any]:
    root = _root(run_dir)
    manifest = _manifest(root)
    _verify_packets(root, manifest)
    reviews = _reviews(root, manifest)
    result = {
        "schema": REPORT_SCHEMA,
        "run_id": manifest["run_id"],
        "title": manifest.get("title") or "",
        "status": manifest.get("status"),
        "result": manifest.get("result") or "not_run",
        "visual_required": bool(manifest.get("visual_required")),
        "review_status": manifest.get("review_status") or "pending_human_review",
        "review_count": len(reviews),
        "revealed_at": manifest.get("revealed_at"),
        "selected_packet_id": manifest.get("selected_packet_id"),
        "adoption": manifest.get("adoption") or {
            "status": "not_run", "decision": None, "packet_id": None, "artifact_sha256": None,
        },
    }
    if manifest.get("status") == "revealed":
        revealed = _read_json(root / "revealed.json")
        result["candidates"] = revealed["candidates"]
        result["packets"] = [
            {
                "packet_id": row["packet_id"],
                "source_sha256": row["source_sha256"],
                "content_score": row["content_score"],
                "visual_score": row["visual_score"],
            }
            for row in revealed["candidates"]
        ]
        adoption_path = root / "adoption.json"
        if adoption_path.is_file():
            adoption = _read_json(adoption_path)
            _verify_adoption_artifact(adoption)
            result["adoption"] = adoption
    else:
        result["candidates"] = None
        result["packets"] = [
            {
                "packet_id": row["packet_id"],
                "source_sha256": row["source_sha256"],
                "content_score": None,
                "visual_score": None,
            }
            for row in manifest.get("packets") or []
        ]
    return result


__all__ = [
    "prepare", "submit", "reveal", "adopt", "report", "list_packets", "file_sha256",
    "RUN_SCHEMA", "PACKET_SCHEMA", "MAPPING_SCHEMA", "REVIEW_SCHEMA", "REVEAL_SCHEMA",
    "REPORT_SCHEMA", "ADOPTION_SCHEMA", "ADOPTION_VALUES",
]
