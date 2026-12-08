from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import secrets
import shutil
import socket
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
PUBLICATION_OBSERVATION_SCHEMA = "folovo.publication-observation/1"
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


def _process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _lock_owner(path: Path) -> Dict[str, Any]:
    owner = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(owner, dict) or not isinstance(owner.get("pid"), int)
            or not isinstance(owner.get("host"), str) or not str(owner.get("token") or "")):
        raise ValueError("evaluation lock has no valid ownership token")
    return owner


def _lock_is_stale(owner: Dict[str, Any]) -> bool:
    return owner["host"] == socket.gethostname() and not _process_alive(owner["pid"])


def _new_lock_owner() -> Dict[str, Any]:
    return {
        "pid": os.getpid(),
        "host": socket.gethostname(),
        "created_at": _now(),
        "token": secrets.token_hex(16),
    }


def _write_lock(fd: int, owner: Dict[str, Any]) -> None:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(owner, handle, sort_keys=True)


@contextmanager
def _locked(root: Path):
    path = root / ".evaluation.lock"
    sentinel = root / ".evaluation.lock.recovery"
    owner = _new_lock_owner()
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        try:
            stale_owner = _lock_owner(path)
            if not _lock_is_stale(stale_owner):
                raise ValueError("evaluation run is locked by a live owner")
            recovery_fd = os.open(str(sentinel), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise ValueError("evaluation stale-lock recovery is already owned by another process")
        except (OSError, ValueError, TypeError) as exc:
            raise ValueError("evaluation lock is active or ambiguous; inspect its owner before recovery") from exc
        temporary = None
        try:
            os.close(recovery_fd)
            current_owner = _lock_owner(path)
            if current_owner != stale_owner or not _lock_is_stale(current_owner):
                raise ValueError("evaluation lock ownership or staleness changed during recovery")
            recovery_fd, temporary = tempfile.mkstemp(prefix=".evaluation.lock.", dir=str(root))
            _write_lock(recovery_fd, owner)
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
            temporary = None
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
            try:
                sentinel.unlink()
            except FileNotFoundError:
                pass
    else:
        _write_lock(fd, owner)
    try:
        yield
    finally:
        try:
            if _lock_owner(path).get("token") == owner["token"]:
                path.unlink()
        except (OSError, ValueError):
            pass


def _packet_artifact(root: Path, packet: Dict[str, Any]) -> Path:
    return root / "packets" / str(packet["packet_id"]) / str(packet["artifact_name"])


def _verify_packets(root: Path, manifest: Dict[str, Any]) -> None:
    for packet in manifest.get("packets") or []:
        artifact = _packet_artifact(root, packet)
        if not artifact.is_file() or not hmac.compare_digest(file_sha256(artifact), str(packet["review_sha256"])):
            raise ValueError("candidate packet tamper detected: %s" % packet.get("packet_id"))
        packet_path = artifact.parent / "packet.json"
        if not hmac.compare_digest(file_sha256(packet_path), str(packet["packet_sha256"])):
            raise ValueError("candidate packet metadata tamper detected: %s" % packet.get("packet_id"))
        document = _read_json(packet_path)
        if document.get("artifact") != packet["artifact_name"] or Path(document["artifact"]).name != document["artifact"]:
            raise ValueError("public packet artifact must be a neutral relative filename")


def list_packets(run_dir: os.PathLike[str] | str) -> List[Dict[str, Any]]:
    root = _root(run_dir)
    manifest = _manifest(root)
    _verify_packets(root, manifest)
    return [
        {
            "packet_id": row["packet_id"],
            "review_sha256": row["review_sha256"],
            "artifact": "packets/%s/%s" % (row["packet_id"], row["artifact_name"]),
            "packet": "packets/%s/packet.json" % row["packet_id"],
        }
        for row in manifest.get("packets") or []
    ]


def prepare(
    candidates: Iterable[Dict[str, Any]],
    out_dir: os.PathLike[str] | str,
    title: str = "",
    rubric: Optional[Dict[str, Any]] = None,
    visual_required: bool = True,
) -> Dict[str, Any]:
    sources: List[Tuple[Path, Path]] = []
    for candidate in candidates:
        if not isinstance(candidate, dict) or not candidate.get("path") or not candidate.get("review_path"):
            raise ValueError("every candidate requires an original path and an authorized blinded review_path")
        source = Path(candidate["path"]).expanduser().resolve()
        review = Path(candidate["review_path"]).expanduser().resolve()
        if not source.is_file() or not review.is_file():
            raise ValueError("candidate original and blinded rendition must be readable files")
        if source == review:
            raise ValueError("blinded review_path must be a separate authorized rendition")
        sources.append((source, review))
    if not sources:
        raise ValueError("at least one authorized candidate output is required")
    root = _root(out_dir)
    root.mkdir(parents=True, exist_ok=False)
    (root / "packets").mkdir()
    (root / "private" / "reviews").mkdir(parents=True)
    (root / "private" / "originals").mkdir()
    created_at = _now()
    run_id = "eval_" + created_at[:10].replace("-", "") + "_" + secrets.token_hex(6)
    packets: List[Dict[str, Any]] = []
    private_candidates: List[Dict[str, Any]] = []
    for source, review in sources:
        packet_id = "pkt_" + secrets.token_hex(16)
        candidate_id = "cnd_" + secrets.token_hex(16)
        source_digest = file_sha256(source)
        review_digest = file_sha256(review)
        original_name = candidate_id + ".original"
        original_copy = root / "private" / "originals" / original_name
        shutil.copyfile(str(source), str(original_copy))
        os.chmod(original_copy, 0o400)
        if not hmac.compare_digest(file_sha256(original_copy), source_digest):
            raise ValueError("private original copy hash mismatch")
        suffix = review.suffix.lower() if re_safe_suffix(review.suffix) else ""
        artifact_name = "artifact" + suffix
        packet_dir = root / "packets" / packet_id
        packet_dir.mkdir()
        artifact = packet_dir / artifact_name
        shutil.copyfile(str(review), str(artifact))
        if not hmac.compare_digest(file_sha256(artifact), review_digest):
            raise ValueError("blinded rendition copy hash mismatch")
        packet_document = {
            "schema": PACKET_SCHEMA,
            "run_id": run_id,
            "packet_id": packet_id,
            "review_sha256": review_digest,
            "artifact": artifact_name,
            "instructions": "Review only the supplied blinded artifact; do not seek candidate origin or private mapping.",
        }
        packet_path = packet_dir / "packet.json"
        _write_json(packet_path, packet_document)
        packets.append({
            "packet_id": packet_id,
            "review_sha256": review_digest,
            "artifact_name": artifact_name,
            "packet_sha256": file_sha256(packet_path),
        })
        private_candidates.append({
            "packet_id": packet_id,
            "candidate_id": candidate_id,
            "source_path": str(source),
            "source_sha256": source_digest,
            "original_copy": original_name,
            "review_path": str(review),
            "review_sha256": review_digest,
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
            "record_sha256": None,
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
    if expected_kind == "rendered_page":
        if raw.get("attests_actual_packet") is not True:
            raise ValueError("each full-size image must attest that it depicts the actual packet")
        if not str(raw.get("page_id") or "").strip():
            raise ValueError("each full-size image needs a page_id")
    else:
        if raw.get("attests_reviewed_pages") is not True:
            raise ValueError("contact sheet must attest that it represents the reviewed pages")
        if not isinstance(raw.get("page_ids"), list) or not raw["page_ids"]:
            raise ValueError("contact sheet needs reviewed page_ids")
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
        "page_id": str(raw.get("page_id") or "").strip() or None,
        "page_ids": [str(value) for value in raw.get("page_ids") or []] or None,
        "render_id": str(raw.get("render_id") or "").strip() or None,
        "capture_context": raw.get("capture_context") or {},
        "attests_actual_packet": raw.get("attests_actual_packet") is True if expected_kind == "rendered_page" else None,
        "attests_reviewed_pages": raw.get("attests_reviewed_pages") is True if expected_kind == "contact_sheet" else None,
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
    normalized_full = [_visual_file(item, "rendered_page") for item in full_size]
    contact_sheet = _visual_file(evidence.get("contact_sheet"), "contact_sheet")
    page_ids = [item["page_id"] for item in normalized_full]
    if len(set(page_ids)) != len(page_ids) or set(contact_sheet["page_ids"]) != set(page_ids):
        raise ValueError("contact sheet page_ids must represent exactly the reviewed full-size pages")
    return {
        "score": _score(raw.get("score"), "visual.score"),
        "notes": str(raw.get("notes") or ""),
        "hard_failures": _hard_failures(raw.get("hard_failures")),
        "evidence": {"full_size": normalized_full, "contact_sheet": contact_sheet},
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


def _preserve_visual_evidence(root: Path, record: Dict[str, Any], review_id: str) -> None:
    target_root = root / "private" / "visual" / review_id
    for review_index, review in enumerate(record["reviews"]):
        visual = review.get("visual")
        if not visual:
            continue
        evidence = visual["evidence"]
        entries = list(evidence["full_size"]) + [evidence["contact_sheet"]]
        for evidence_index, item in enumerate(entries):
            source = Path(item["path"])
            suffix = source.suffix.lower() if re_safe_suffix(source.suffix) else ""
            target = target_root / ("%02d-%02d%s" % (review_index, evidence_index, suffix))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(source), str(target))
            os.chmod(target, 0o600)
            if not hmac.compare_digest(file_sha256(target), item["sha256"]):
                raise ValueError("private visual evidence copy hash mismatch")
            item["path"] = str(target.resolve())


def _review_hash(record: Dict[str, Any]) -> str:
    return _canonical_hash({
        "review_id": record["review_id"],
        "locked_at": record["locked_at"],
        "reviewer": record["reviewer"],
        "attestation": record["attestation"],
        "reviews": record["reviews"],
    })


def _anchor_hash(anchor: Dict[str, Any]) -> str:
    return _canonical_hash({key: value for key, value in anchor.items() if key != "anchor_sha256"})


def _anchors(root: Path, run_id: str) -> List[Dict[str, Any]]:
    path = root / "private" / "review-anchors.jsonl"
    if not path.is_file():
        return []
    rows = []
    previous = "sha256:" + "0" * 64
    for sequence, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        anchor = json.loads(line)
        if (anchor.get("run_id") != run_id or anchor.get("sequence") != sequence
                or anchor.get("previous_anchor_sha256") != previous
                or not hmac.compare_digest(_anchor_hash(anchor), str(anchor.get("anchor_sha256") or ""))):
            raise ValueError("coordinator review anchor chain tamper detected")
        rows.append(anchor)
        previous = anchor["anchor_sha256"]
    if len({row.get("review_id") for row in rows}) != len(rows):
        raise ValueError("duplicate coordinator review anchor")
    return rows


def _append_anchor(root: Path, manifest: Dict[str, Any], record: Dict[str, Any]) -> None:
    anchors = _anchors(root, manifest["run_id"])
    previous = anchors[-1]["anchor_sha256"] if anchors else "sha256:" + "0" * 64
    anchor = {
        "run_id": manifest["run_id"],
        "sequence": len(anchors) + 1,
        "review_id": record["review_id"],
        "reviewer_id": record["reviewer"]["id"],
        "locked_at": record["locked_at"],
        "submission_sha256": record["submission_sha256"],
        "previous_anchor_sha256": previous,
    }
    anchor["anchor_sha256"] = _anchor_hash(anchor)
    path = root / "private" / "review-anchors.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(anchor, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    os.chmod(path, 0o600)


def _reviews(root: Path, manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    anchors = {row["review_id"]: row for row in _anchors(root, manifest["run_id"])}
    for review_id in manifest.get("review_ids") or []:
        record = _read_json(root / "private" / "reviews" / (review_id + ".json"))
        if record.get("schema") != REVIEW_SCHEMA or not hmac.compare_digest(
                _review_hash(record), str(record.get("submission_sha256") or "")):
            raise ValueError("locked review tamper detected: %s" % review_id)
        anchor = anchors.get(review_id)
        if (anchor is None
                or not hmac.compare_digest(str(anchor["submission_sha256"]), record["submission_sha256"])
                or anchor.get("locked_at") != record["locked_at"]
                or anchor.get("reviewer_id") != record["reviewer"]["id"]):
            raise ValueError("coordinator review anchor mismatch: %s" % review_id)
        if manifest.get("visual_required"):
            for review in record["reviews"]:
                if _visual(review.get("visual")) != review.get("visual"):
                    raise ValueError("locked visual evidence metadata mismatch: %s" % review_id)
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
        _preserve_visual_evidence(root, record, review_id)
        record["submission_sha256"] = _review_hash(record)
        _write_json(root / "private" / "reviews" / (review_id + ".json"), record, private=True)
        _append_anchor(root, manifest, record)
        manifest["review_ids"] = list(manifest.get("review_ids") or []) + [review_id]
        manifest["review_status"] = "locked_pending_reveal"
        _write_json(root / "run.json", manifest)
        return record


def _mean(values: List[float | int]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _revealed_candidates(root: Path, manifest: Dict[str, Any], mapping: Dict[str, Any],
                         reviews: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_packet = {row["packet_id"]: row for row in mapping["candidates"]}
    candidates = []
    for packet in manifest.get("packets") or []:
        packet_id = packet["packet_id"]
        source = by_packet.get(packet_id)
        if not source or not hmac.compare_digest(str(source["review_sha256"]), str(packet["review_sha256"])):
            raise ValueError("private mapping does not match blinded packet hashes")
        source_path = Path(source["source_path"])
        if not source_path.is_file() or not hmac.compare_digest(file_sha256(source_path), str(source["source_sha256"])):
            raise ValueError("candidate source tamper detected: %s" % packet_id)
        original_copy = root / "private" / "originals" / str(source["original_copy"])
        if not original_copy.is_file() or not hmac.compare_digest(file_sha256(original_copy), str(source["source_sha256"])):
            raise ValueError("private original candidate tamper detected: %s" % packet_id)
        review_path = Path(source["review_path"])
        if not review_path.is_file() or not hmac.compare_digest(file_sha256(review_path), str(source["review_sha256"])):
            raise ValueError("blinded review source tamper detected: %s" % packet_id)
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
            "review_sha256": source["review_sha256"],
            "content_score": _mean([row["content"]["score"] for row in packet_reviews]),
            "visual_score": _mean([row["visual"]["score"] for row in packet_reviews]) if manifest.get("visual_required") else None,
            "content_acceptance": content_acceptance,
            "visual_acceptance": visual_acceptance,
            "hard_failures": hard_failures,
            "accepted": accepted,
            "review_count": len(packet_reviews),
        })
    return candidates


def _derive_reveal(root: Path, manifest: Dict[str, Any]) -> Dict[str, Any]:
    _verify_packets(root, manifest)
    mapping = _mapping(root, manifest)
    reviews = _reviews(root, manifest)
    if not reviews:
        raise ValueError("reveal requires at least one complete locked pre-reveal review")
    candidates = _revealed_candidates(root, manifest, mapping, reviews)
    return {
        "schema": REVEAL_SCHEMA,
        "run_id": manifest["run_id"],
        "status": "revealed",
        "revealed_at": manifest.get("revealed_at") or _now(),
        "review_count": len(reviews),
        "candidates": candidates,
    }


def reveal(run_dir: os.PathLike[str] | str) -> Dict[str, Any]:
    root = _root(run_dir)
    with _locked(root):
        manifest = _manifest(root)
        if manifest.get("status") not in ("prepared", "revealed"):
            raise ValueError("evaluation run cannot be revealed")
        revealed = _derive_reveal(root, manifest)
        _write_json(root / "revealed.json", revealed)
        manifest["status"] = "revealed"
        manifest["result"] = "pass" if any(row["accepted"] for row in revealed["candidates"]) else "fail"
        manifest["revealed_at"] = revealed["revealed_at"]
        manifest["review_status"] = "revealed"
        _write_json(root / "run.json", manifest)
        return revealed


def _adoption_hash(record: Dict[str, Any]) -> str:
    return _canonical_hash({key: value for key, value in record.items() if key != "record_sha256"})


def _verified_adoption(root: Path, manifest: Dict[str, Any], revealed: Dict[str, Any],
                       mapping: Dict[str, Any]) -> Dict[str, Any]:
    record = _read_json(root / "adoption.json")
    expected_hash = str((manifest.get("adoption") or {}).get("record_sha256") or "")
    if (record.get("schema") != ADOPTION_SCHEMA or record.get("run_id") != manifest["run_id"]
            or not expected_hash or not hmac.compare_digest(_adoption_hash(record), expected_hash)
            or record.get("record_sha256") != expected_hash):
        raise ValueError("adoption record tamper or hash mismatch detected")
    state = manifest["adoption"]
    for field in ("decision", "packet_id", "artifact_sha256"):
        if record.get(field) != state.get(field):
            raise ValueError("adoption record does not match run state: %s" % field)
    if manifest.get("selected_packet_id") != record.get("packet_id"):
        raise ValueError("adoption selected packet does not match run state")
    decision = record.get("decision")
    if decision not in ADOPTION_VALUES:
        raise ValueError("invalid adoption decision")
    if decision == "rejected":
        if any(record.get(field) is not None for field in
               ("packet_id", "candidate_id", "selected_source_sha256", "artifact_path", "artifact_sha256")):
            raise ValueError("rejected adoption must leave candidate and artifact values null")
        return record
    selected = next((row for row in revealed["candidates"] if row["packet_id"] == record["packet_id"]), None)
    private = next((row for row in mapping["candidates"] if row["packet_id"] == record["packet_id"]), None)
    if (selected is None or private is None or not selected["accepted"]
            or record.get("candidate_id") != private["candidate_id"]
            or record.get("selected_source_sha256") != private["source_sha256"]):
        raise ValueError("adoption record does not match verified reveal and private mapping")
    artifact = Path(str(record.get("artifact_path") or ""))
    if not artifact.is_file() or not hmac.compare_digest(file_sha256(artifact), str(record.get("artifact_sha256"))):
        raise ValueError("adoption artifact tamper detected")
    if decision == "direct" and not hmac.compare_digest(
            str(record["artifact_sha256"]), str(private["source_sha256"])):
        raise ValueError("direct adoption no longer matches the verified original candidate hash")
    return record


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
        revealed = _derive_reveal(root, manifest)
        mapping = _mapping(root, manifest)
        selected = None
        private_selected = None
        if decision != "rejected":
            if not packet_id:
                raise ValueError("adoption requires the selected packet_id")
            selected = next((row for row in revealed["candidates"] if row["packet_id"] == packet_id), None)
            if selected is None:
                raise ValueError("selected packet is not in this evaluation")
            if not selected["accepted"]:
                raise ValueError("candidate with hard failures or without acceptance cannot be adopted")
            private_selected = next(row for row in mapping["candidates"] if row["packet_id"] == packet_id)
        artifact = None
        artifact_hash = None
        if decision in ("direct", "edit_then_use"):
            if not artifact_path:
                raise ValueError("actual adoption requires the used artifact path")
            artifact = Path(artifact_path).expanduser().resolve()
            if not artifact.is_file():
                raise ValueError("adopted artifact does not exist")
            artifact_hash = file_sha256(artifact)
        if decision == "direct" and not hmac.compare_digest(str(artifact_hash), str(private_selected["source_sha256"])):
            raise ValueError("direct adoption requires hash equality with the verified original candidate")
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
        record["record_sha256"] = _adoption_hash(record)
        _write_json(root / "adoption.json", record)
        manifest["selected_packet_id"] = record["packet_id"]
        manifest["adoption"] = {
            "status": "recorded",
            "decision": decision,
            "packet_id": record["packet_id"],
            "artifact_sha256": artifact_hash,
            "record_sha256": record["record_sha256"],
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
            "status": "not_run", "decision": None, "packet_id": None,
            "artifact_sha256": None, "record_sha256": None,
        },
    }
    if manifest.get("status") == "revealed":
        revealed = _derive_reveal(root, manifest)
        result["result"] = "pass" if any(row["accepted"] for row in revealed["candidates"]) else "fail"
        result["candidates"] = revealed["candidates"]
        result["packets"] = [
            {
                "packet_id": row["packet_id"],
                "review_sha256": row["review_sha256"],
                "content_score": row["content_score"],
                "visual_score": row["visual_score"],
            }
            for row in revealed["candidates"]
        ]
        if (manifest.get("adoption") or {}).get("status") != "not_run":
            result["adoption"] = _verified_adoption(root, manifest, revealed, _mapping(root, manifest))
    else:
        result["candidates"] = None
        result["packets"] = [
            {
                "packet_id": row["packet_id"],
                "review_sha256": row["review_sha256"],
                "content_score": None,
                "visual_score": None,
            }
            for row in manifest.get("packets") or []
        ]
    return result


def _publication_observations(paths, adopted_hashes):
    observations = []
    seen = set()
    for path in dict.fromkeys(Path(path).expanduser().resolve() for path in paths):
        raw = path.read_bytes()
        document = json.loads(raw)
        if not isinstance(document, dict) or document.get("schema") != PUBLICATION_OBSERVATION_SCHEMA:
            raise ValueError("invalid publication observation schema")
        fields = ("artifact_sha256", "platform", "publication_ref", "observed_at", "source_ref")
        if any(not isinstance(document.get(key), str) or not document[key].strip() for key in fields):
            raise ValueError("publication observation requires artifact, platform, publication, time and source")
        if document["artifact_sha256"] not in adopted_hashes:
            raise ValueError("publication observation must match a verified artifact used by this editor")
        observed_at = datetime.fromisoformat(document["observed_at"].replace("Z", "+00:00"))
        if observed_at.tzinfo is None:
            raise ValueError("publication observation time requires a timezone")
        key = (document["platform"], document["publication_ref"], observed_at)
        if key in seen:
            raise ValueError("duplicate publication observation")
        metrics = document.get("metrics")
        if not isinstance(metrics, dict) or not metrics or any(
            not name.strip() or type(value) is not int or value < 0 for name, value in metrics.items()
        ):
            raise ValueError("publication metrics must be named nonnegative integer counts")
        seen.add(key)
        observations.append({**{field: document[field] for field in fields}, "metrics": metrics,
                             "observation_sha256": "sha256:" + hashlib.sha256(raw).hexdigest()})
    return observations


def editorial_memory(run_dirs: List[str], owner: str, publication_paths=()) -> Dict[str, Any]:
    """Collect only this owner's verified adoption decisions from selected runs."""
    if not owner.strip() or not run_dirs:
        raise ValueError("editorial memory requires a named owner and selected runs")
    observed = []
    pending = []
    seen = set()
    counts = dict.fromkeys(ADOPTION_VALUES, 0)
    for run_dir in dict.fromkeys(str(_root(path)) for path in run_dirs):
        current = report(run_dir)
        run_id = current["run_id"]
        if run_id in seen:
            raise ValueError("duplicate editorial evaluation run: " + run_id)
        seen.add(run_id)
        adoption = current["adoption"]
        decision = adoption.get("decision")
        if decision is None:
            pending.append(run_id)
            continue
        if str(adoption.get("actor") or "").strip().casefold() != owner.strip().casefold():
            raise ValueError("editorial adoption belongs to another actor")
        counts[decision] += 1
        candidate = next((item for item in current["candidates"] or []
                          if item["packet_id"] == adoption.get("packet_id")), {})
        observed.append({
            "run_id": run_id, "title": current["title"], "decision": decision,
            "editor_note": adoption.get("reason"), "review_scores": candidate.get("content_score"),
            "original_sha256": adoption.get("selected_source_sha256"),
            "used_sha256": adoption.get("artifact_sha256"),
            "receipt_sha256": adoption.get("record_sha256"),
        })
    adopted_hashes = {item["used_sha256"] for item in observed if item["used_sha256"]}
    publications = _publication_observations(publication_paths, adopted_hashes)
    return {"owner": owner.strip(), "observations": observed, "pending_runs": pending,
            "reported_publication_observations": publications,
            "counts": counts if observed else None, "read_only": True}


__all__ = [
    "prepare", "submit", "reveal", "adopt", "report", "editorial_memory", "list_packets", "file_sha256",
    "RUN_SCHEMA", "PACKET_SCHEMA", "MAPPING_SCHEMA", "REVIEW_SCHEMA", "REVEAL_SCHEMA",
    "REPORT_SCHEMA", "ADOPTION_SCHEMA", "ADOPTION_VALUES",
]
