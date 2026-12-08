from __future__ import annotations

import hashlib
import json
import socket
import struct
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

from folovo import evaluation


def png(width: int = 640, height: int = 480, color: bytes = b"\x20\x40\x60") -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    row = b"\x00" + color * width
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * height))
            + chunk(b"IEND", b""))


def sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


class EvaluationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.alpha = self.root / "private-origin-alphabet.md"
        self.beta = self.root / "private-origin-broadcast.md"
        self.alpha_review = self.root / "blinded-one.md"
        self.beta_review = self.root / "blinded-two.md"
        self.alpha.write_text("ORIGIN-ALPHABET-SECRET\n# Shared title\n\nFirst original answer.\n", encoding="utf-8")
        self.beta.write_text("ORIGIN-BROADCAST-SECRET\n# Shared title\n\nSecond original answer.\n", encoding="utf-8")
        self.alpha_review.write_text("# Shared title\n\nFirst blinded answer.\n", encoding="utf-8")
        self.beta_review.write_text("# Shared title\n\nSecond blinded answer.\n", encoding="utf-8")
        self.run = self.root / "run"
        self.full = self.root / "rendered-page.png"
        self.sheet = self.root / "contact-sheet.png"
        self.thumbnail = self.root / "thumbnail.png"
        self.full.write_bytes(png())
        self.sheet.write_bytes(png(1280, 480))
        self.thumbnail.write_bytes(png(160, 100))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def candidates(self):
        return [
            {"path": self.alpha, "review_path": self.alpha_review},
            {"path": self.beta, "review_path": self.beta_review},
        ]

    def prepare(self, visual: bool = True):
        return evaluation.prepare(
            self.candidates(), self.run,
            title="Blind comparison", rubric={"content": "accuracy", "visual": "readability"},
            visual_required=visual,
        )

    def review(self, reviewer_id: str = "human-reviewer-1"):
        packets = evaluation.list_packets(self.run)
        rows = []
        for index, packet in enumerate(packets):
            row = {
                "packet_id": packet["packet_id"],
                "content": {"score": 4 + index, "notes": "fixture review", "hard_failures": []},
            }
            if evaluation.report(self.run)["visual_required"]:
                page_id = "page-1"
                row["visual"] = {
                    "score": 4,
                    "notes": "fixture visual review",
                    "hard_failures": [],
                    "evidence": {
                        "full_size": [{
                            "path": str(self.full), "sha256": sha256(self.full), "kind": "rendered_page",
                            "page_id": page_id, "render_id": "render-fixture-1",
                            "capture_context": {"renderer": "fixture", "viewport": "1280x720"},
                            "attests_actual_packet": True,
                        }],
                        "contact_sheet": {
                            "path": str(self.sheet), "sha256": sha256(self.sheet), "kind": "contact_sheet",
                            "page_ids": [page_id], "render_id": "render-fixture-1",
                            "capture_context": {"renderer": "fixture"},
                            "attests_reviewed_pages": True,
                        },
                    },
                }
            rows.append(row)
        return {
            "reviewer": {"id": reviewer_id, "kind": "human"},
            "attestation": {
                "independent": True,
                "not_producer": True,
                "no_private_mapping_access": True,
            },
            "reviews": rows,
        }

    def submit_and_reveal(self, visual: bool = True):
        self.prepare(visual=visual)
        locked = evaluation.submit(self.run, self.review())
        return evaluation.reveal(self.run), locked

    def adopt_direct(self):
        revealed, _ = self.submit_and_reveal()
        packet = revealed["candidates"][0]
        adopted = self.root / "adopted.md"
        adopted.write_bytes(Path(packet["source_path"]).read_bytes())
        record = evaluation.adopt(
            self.run, "direct", packet_id=packet["packet_id"],
            artifact_path=adopted, actor="human-owner",
        )
        return packet, adopted, record

    def test_initial_report_is_not_run_with_null_missing_values(self) -> None:
        self.prepare()
        result = evaluation.report(self.run)
        self.assertEqual("not_run", result["result"])
        self.assertIsNone(result["selected_packet_id"])
        self.assertIsNone(result["revealed_at"])
        self.assertEqual("pending_human_review", result["review_status"])
        self.assertEqual("not_run", result["adoption"]["status"])
        self.assertIsNone(result["adoption"]["decision"])
        self.assertIsNone(result["adoption"]["artifact_sha256"])
        for packet in result["packets"]:
            self.assertIsNone(packet["content_score"])
            self.assertIsNone(packet["visual_score"])

    def test_blinded_rendition_is_mandatory_and_identifying_bytes_stay_out_of_packets(self) -> None:
        with self.assertRaisesRegex(ValueError, "review_path|blinded"):
            evaluation.prepare([self.alpha], self.run, visual_required=False)
        prepared = self.prepare()
        packet_ids = [row["packet_id"] for row in prepared["packets"]]
        self.assertEqual(2, len(set(packet_ids)))
        self.assertTrue(all(len(row["packet_id"]) >= 20 for row in prepared["packets"]))
        public_text = ""
        for packet in prepared["packets"]:
            packet_path = self.run / packet["packet"]
            document = json.loads(packet_path.read_text(encoding="utf-8"))
            self.assertEqual("artifact.md", document["artifact"])
            self.assertNotIn(str(self.run), packet_path.read_text(encoding="utf-8"))
            self.assertFalse(Path(packet["artifact"]).is_absolute())
            public_text += packet_path.read_text(encoding="utf-8")
            public_text += (self.run / packet["artifact"]).read_text(encoding="utf-8")
        public_text += json.dumps(prepared, ensure_ascii=False)
        for forbidden in (
            str(self.alpha), str(self.beta), self.alpha.name, self.beta.name,
            "ORIGIN-ALPHABET-SECRET", "ORIGIN-BROADCAST-SECRET",
            "private-origin-alphabet", "private-origin-broadcast",
            "candidate_id", "source_path", "original_name", "original_index",
        ):
            self.assertNotIn(forbidden, public_text)
        self.assertTrue(all(row["review_sha256"].startswith("sha256:") for row in prepared["packets"]))

    def test_private_mapping_binds_original_and_blinded_hashes_separately(self) -> None:
        prepared = self.prepare()
        mapping_path = self.run / "private" / "mapping.json"
        self.assertTrue(mapping_path.is_file())
        self.assertFalse((self.run / "packets" / "mapping.json").exists())
        self.assertNotIn("mapping", json.dumps(prepared))
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        self.assertEqual("folovo.evaluation-mapping/1", mapping["schema"])
        by_packet = {row["packet_id"]: row for row in mapping["candidates"]}
        for packet in prepared["packets"]:
            private = by_packet[packet["packet_id"]]
            self.assertEqual(sha256(Path(private["source_path"])), private["source_sha256"])
            self.assertEqual(sha256(Path(private["review_path"])), private["review_sha256"])
            self.assertNotEqual(private["source_sha256"], private["review_sha256"])
            self.assertEqual(private["review_sha256"], packet["review_sha256"])
        manifest = json.loads((self.run / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(sha256(mapping_path), manifest["mapping_sha256"])

    def test_packet_tamper_is_detected_before_review_lock(self) -> None:
        prepared = self.prepare()
        artifact = self.run / prepared["packets"][0]["artifact"]
        artifact.write_text("tampered", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "tamper"):
            evaluation.submit(self.run, self.review())

    def test_source_and_private_mapping_tamper_are_detected_at_reveal(self) -> None:
        self.prepare()
        evaluation.submit(self.run, self.review())
        mapping_path = self.run / "private" / "mapping.json"
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        original = Path(mapping["candidates"][0]["source_path"])
        original_bytes = original.read_bytes()
        original.write_text("changed after review", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "tamper"):
            evaluation.reveal(self.run)
        original.write_bytes(original_bytes)
        mapping["candidates"][0]["candidate_id"] = "tampered"
        mapping_path.write_text(json.dumps(mapping), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "tamper"):
            evaluation.reveal(self.run)

    def test_reveal_requires_complete_locked_prereveal_reviews(self) -> None:
        self.prepare()
        with self.assertRaisesRegex(ValueError, "review"):
            evaluation.reveal(self.run)
        evaluation.submit(self.run, self.review())
        revealed = evaluation.reveal(self.run)
        self.assertEqual("revealed", revealed["status"])
        self.assertEqual(1, revealed["review_count"])
        with self.assertRaisesRegex(ValueError, "locked|already"):
            evaluation.submit(self.run, self.review("human-reviewer-1"))
        with self.assertRaisesRegex(ValueError, "revealed|locked"):
            evaluation.submit(self.run, self.review("human-reviewer-2"))

    def test_recomputing_embedded_review_checksum_does_not_bypass_coordinator_anchor(self) -> None:
        self.prepare()
        locked = evaluation.submit(self.run, self.review())
        path = self.run / "private" / "reviews" / (locked["review_id"] + ".json")
        record = json.loads(path.read_text(encoding="utf-8"))
        record["reviews"][0]["content"]["score"] = 0
        record["submission_sha256"] = evaluation._review_hash(record)
        path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "anchor"):
            evaluation.reveal(self.run)
        with self.assertRaisesRegex(ValueError, "anchor"):
            evaluation.report(self.run)

    def test_stale_owned_lock_is_recovered(self) -> None:
        self.prepare()
        (self.run / ".evaluation.lock").write_text(json.dumps({
            "pid": 99999999, "host": socket.gethostname(), "created_at": "2000-01-01T00:00:00Z",
            "token": "stale-token",
        }), encoding="utf-8")
        locked = evaluation.submit(self.run, self.review())
        self.assertTrue(locked["review_id"])
        self.assertFalse((self.run / ".evaluation.lock").exists())

    def test_concurrent_stale_recovery_allows_only_one_worker_into_critical_section(self) -> None:
        self.prepare()
        (self.run / ".evaluation.lock").write_text(json.dumps({
            "pid": 99999999, "host": socket.gethostname(), "created_at": "2000-01-01T00:00:00Z",
            "token": "stale-token",
        }), encoding="utf-8")
        start = threading.Barrier(2)
        stale_check = threading.Barrier(2)
        entered = []
        errors = []
        state_lock = threading.Lock()
        release = threading.Event()
        one_entered = threading.Event()
        checked = set()
        unlink_calls = []
        original_unlink = Path.unlink

        def synchronized_stale(_pid):
            identity = threading.get_ident()
            with state_lock:
                first_check = identity not in checked
                checked.add(identity)
            if first_check:
                stale_check.wait(timeout=2)
            return False

        def controlled_unlink(path, *args, **kwargs):
            if Path(path).name == ".evaluation.lock":
                with state_lock:
                    unlink_calls.append(threading.get_ident())
                    call_count = len(unlink_calls)
                if call_count == 2 and not one_entered.wait(timeout=2):
                    raise RuntimeError("first worker did not enter before the second stale unlink")
            return original_unlink(path, *args, **kwargs)

        def worker(name):
            try:
                start.wait(timeout=2)
                with evaluation._locked(self.run):
                    with state_lock:
                        entered.append(name)
                    one_entered.set()
                    release.wait(timeout=2)
            except Exception as exc:
                with state_lock:
                    errors.append(exc)

        with mock.patch.object(evaluation, "_process_alive", side_effect=synchronized_stale), \
                mock.patch.object(Path, "unlink", new=controlled_unlink):
            threads = [threading.Thread(target=worker, args=(name,)) for name in ("one", "two")]
            for thread in threads:
                thread.start()
            try:
                self.assertTrue(one_entered.wait(timeout=3), "no worker acquired the stale lock")
                time.sleep(0.1)
                self.assertEqual(1, len(entered), "two workers entered one critical section")
            finally:
                release.set()
                for thread in threads:
                    thread.join(timeout=3)
        self.assertEqual(1, len(entered))
        self.assertEqual(1, len(errors), errors)
        self.assertIsInstance(errors[0], ValueError)
        self.assertFalse((self.run / ".evaluation.lock").exists())

    def test_incomplete_packet_reviews_are_rejected(self) -> None:
        self.prepare()
        submission = self.review()
        submission["reviews"].pop()
        with self.assertRaisesRegex(ValueError, "packet"):
            evaluation.submit(self.run, submission)

    def test_reviewer_must_be_independent_human_not_producing_agent(self) -> None:
        self.prepare()
        submission = self.review()
        submission["reviewer"]["kind"] = "agent"
        with self.assertRaisesRegex(ValueError, "human|independent"):
            evaluation.submit(self.run, submission)
        submission = self.review()
        submission["attestation"]["not_producer"] = False
        with self.assertRaisesRegex(ValueError, "attestation"):
            evaluation.submit(self.run, submission)
        submission = self.review()
        submission["reviewer"]["id"] = ""
        with self.assertRaisesRegex(ValueError, "identity|reviewer"):
            evaluation.submit(self.run, submission)

    def test_visual_acceptance_requires_full_size_and_contact_sheet_evidence(self) -> None:
        self.prepare()
        submission = self.review()
        del submission["reviews"][0]["visual"]["evidence"]["contact_sheet"]
        with self.assertRaisesRegex(ValueError, "contact_sheet"):
            evaluation.submit(self.run, submission)
        submission = self.review()
        submission["reviews"][0]["visual"]["evidence"]["full_size"] = []
        with self.assertRaisesRegex(ValueError, "full_size"):
            evaluation.submit(self.run, submission)

    def test_visual_images_require_packet_and_reviewed_page_attestations(self) -> None:
        self.prepare()
        submission = self.review()
        submission["reviews"][0]["visual"]["evidence"]["full_size"][0]["attests_actual_packet"] = False
        with self.assertRaisesRegex(ValueError, "actual packet|attest"):
            evaluation.submit(self.run, submission)
        submission = self.review()
        submission["reviews"][0]["visual"]["evidence"]["contact_sheet"]["attests_reviewed_pages"] = False
        with self.assertRaisesRegex(ValueError, "reviewed pages|attest"):
            evaluation.submit(self.run, submission)
        submission = self.review()
        submission["reviews"][0]["visual"]["evidence"]["contact_sheet"]["page_ids"] = ["unrelated-page"]
        with self.assertRaisesRegex(ValueError, "page_ids|pages"):
            evaluation.submit(self.run, submission)

    def test_visual_evidence_must_be_real_full_size_images_with_matching_hashes(self) -> None:
        self.prepare()
        fake = self.root / "fake.png"
        fake.write_text("not an image", encoding="utf-8")
        submission = self.review()
        evidence = submission["reviews"][0]["visual"]["evidence"]["full_size"][0]
        evidence["path"] = str(fake)
        evidence["sha256"] = sha256(fake)
        with self.assertRaisesRegex(ValueError, "image|PNG|JPEG|GIF|WebP"):
            evaluation.submit(self.run, submission)
        submission = self.review()
        evidence = submission["reviews"][0]["visual"]["evidence"]["full_size"][0]
        evidence["path"] = str(self.thumbnail)
        evidence["sha256"] = sha256(self.thumbnail)
        with self.assertRaisesRegex(ValueError, "full size"):
            evaluation.submit(self.run, submission)
        submission = self.review()
        submission["reviews"][0]["visual"]["evidence"]["contact_sheet"]["sha256"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(ValueError, "hash|sha256"):
            evaluation.submit(self.run, submission)

    def test_submit_preserves_visual_evidence_before_external_files_change(self) -> None:
        self.prepare()
        locked = evaluation.submit(self.run, self.review())
        original_hashes = {"full": sha256(self.full), "sheet": sha256(self.sheet)}
        private_root = (self.run / "private" / "visual").resolve()
        for review in locked["reviews"]:
            evidence = review["visual"]["evidence"]
            for item in evidence["full_size"] + [evidence["contact_sheet"]]:
                preserved = Path(item["path"])
                self.assertIn(private_root, preserved.parents)
                self.assertTrue(preserved.is_file())
                self.assertEqual(item["sha256"], sha256(preserved))

        self.full.write_bytes(png(color=b"\xff\x00\x00"))
        self.sheet.unlink()
        revealed = evaluation.reveal(self.run)
        self.assertEqual(1, revealed["review_count"])
        self.assertEqual("pass", evaluation.report(self.run)["result"])
        self.assertNotEqual(original_hashes["full"], sha256(self.full))

    def test_common_derive_revalidates_preserved_visual_evidence(self) -> None:
        revealed, locked = self.submit_and_reveal()
        evidence = locked["reviews"][0]["visual"]["evidence"]
        preserved = Path(evidence["full_size"][0]["path"])
        preserved.write_bytes(png(color=b"\xff\x00\x00"))
        packet = revealed["candidates"][0]
        adopted = self.root / "adopted.md"
        adopted.write_bytes(Path(packet["source_path"]).read_bytes())

        operations = (
            lambda: evaluation.reveal(self.run),
            lambda: evaluation.report(self.run),
            lambda: evaluation.adopt(
                self.run, "direct", packet_id=packet["packet_id"],
                artifact_path=adopted, actor="human-owner"),
        )
        for operation in operations:
            with self.subTest(operation=operation):
                with self.assertRaisesRegex(ValueError, "visual evidence|hash|sha256"):
                    operation()

    def test_hard_failures_gate_candidate_and_direct_adoption(self) -> None:
        self.prepare()
        submission = self.review()
        packet_id = submission["reviews"][0]["packet_id"]
        submission["reviews"][0]["visual"]["hard_failures"] = [{"code": "text_overlap", "detail": "fixture failure"}]
        evaluation.submit(self.run, submission)
        evaluation.reveal(self.run)
        result = evaluation.report(self.run)
        candidate = next(row for row in result["candidates"] if row["packet_id"] == packet_id)
        self.assertFalse(candidate["accepted"])
        self.assertEqual("fail", candidate["visual_acceptance"])
        self.assertEqual("text_overlap", candidate["hard_failures"][0]["code"])
        with self.assertRaisesRegex(ValueError, "hard.failure|accepted"):
            evaluation.adopt(self.run, "direct", packet_id=packet_id,
                             artifact_path=self.root / "unused.md", actor="human-owner")

    def test_revealed_file_is_derived_not_trusted_for_report_replay_or_direct_hash(self) -> None:
        revealed, _ = self.submit_and_reveal()
        packet = revealed["candidates"][0]
        path = self.run / "revealed.json"
        tampered = json.loads(path.read_text(encoding="utf-8"))
        tampered["candidates"][0]["accepted"] = False
        tampered["candidates"][0]["source_sha256"] = tampered["candidates"][0]["review_sha256"]
        path.write_text(json.dumps(tampered), encoding="utf-8")
        reported = evaluation.report(self.run)
        actual = next(row for row in reported["candidates"] if row["packet_id"] == packet["packet_id"])
        self.assertEqual(packet["accepted"], actual["accepted"])
        self.assertEqual(packet["source_sha256"], actual["source_sha256"])
        replayed = evaluation.reveal(self.run)
        self.assertEqual(packet["source_sha256"], replayed["candidates"][0]["source_sha256"])
        adopted = self.root / "adopted.md"
        adopted.write_bytes(Path(packet["source_path"]).read_bytes())
        result = evaluation.adopt(self.run, "direct", packet_id=packet["packet_id"],
                                  artifact_path=adopted, actor="human-owner")
        self.assertEqual(packet["source_sha256"], result["artifact_sha256"])

    def test_direct_adoption_requires_original_candidate_hash_equality(self) -> None:
        revealed, _ = self.submit_and_reveal()
        packet = revealed["candidates"][0]
        adopted = self.root / "adopted.md"
        adopted.write_bytes(Path(packet["source_path"]).read_bytes())
        result = evaluation.adopt(self.run, "direct", packet_id=packet["packet_id"],
                                  artifact_path=adopted, actor="human-owner")
        self.assertEqual("direct", result["decision"])
        self.assertEqual(packet["source_sha256"], result["artifact_sha256"])
        self.assertEqual("direct", evaluation.report(self.run)["adoption"]["decision"])

        other = self.root / "review-only-use"
        evaluation.prepare(self.candidates(), other, visual_required=False)
        packets = evaluation.list_packets(other)
        submission = self.review()
        submission["reviews"] = [
            {"packet_id": row["packet_id"], "content": {"score": 3, "hard_failures": []}}
            for row in packets
        ]
        evaluation.submit(other, submission)
        revealed_other = evaluation.reveal(other)
        selected = revealed_other["candidates"][0]
        review_only = self.root / "review-only.md"
        review_only.write_bytes(Path(selected["source_path"]).read_bytes())
        review_only.write_text("blinded rendition is not the original", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "hash|equality|match"):
            evaluation.adopt(other, "direct", packet_id=selected["packet_id"],
                             artifact_path=review_only, actor="human-owner")

    def test_adoption_record_and_direct_artifact_are_revalidated_by_report(self) -> None:
        _packet, adopted, record = self.adopt_direct()
        path = self.run / "adoption.json"
        original_record = path.read_text(encoding="utf-8")
        tampered = json.loads(original_record)
        tampered["actor"] = "someone-else"
        path.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "adoption.*tamper|adoption.*hash"):
            evaluation.report(self.run)
        path.write_text(original_record, encoding="utf-8")
        self.assertEqual(record["artifact_sha256"], evaluation.report(self.run)["adoption"]["artifact_sha256"])
        adopted.write_text("changed after adoption", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "adoption artifact tamper"):
            evaluation.report(self.run)

    def test_edit_then_use_and_rejected_are_real_terminal_decisions(self) -> None:
        revealed, _ = self.submit_and_reveal(visual=False)
        packet = revealed["candidates"][0]
        edited = self.root / "edited.md"
        edited.write_text("actually edited and used", encoding="utf-8")
        result = evaluation.adopt(self.run, "edit_then_use", packet_id=packet["packet_id"],
                                  artifact_path=edited, actor="human-owner")
        self.assertEqual("edit_then_use", result["decision"])
        self.assertEqual(sha256(edited), result["artifact_sha256"])
        with self.assertRaisesRegex(ValueError, "locked|already"):
            evaluation.adopt(self.run, "rejected", actor="human-owner")

        other = self.root / "other-run"
        evaluation.prepare(self.candidates(), other, visual_required=False)
        packets = evaluation.list_packets(other)
        submission = self.review()
        submission["reviews"] = [
            {"packet_id": row["packet_id"], "content": {"score": 3, "hard_failures": []}}
            for row in packets
        ]
        evaluation.submit(other, submission)
        evaluation.reveal(other)
        rejected = evaluation.adopt(other, "rejected", actor="human-owner", reason="not suitable")
        self.assertEqual("rejected", rejected["decision"])
        self.assertIsNone(rejected["artifact_sha256"])

    def test_editorial_memory_requires_matching_owner_and_verified_adoption(self) -> None:
        _packet, adopted, record = self.adopt_direct()
        pending = self.root / "pending-run"
        evaluation.prepare(self.candidates(), pending, visual_required=False)
        memory = evaluation.editorial_memory([str(self.run), str(pending)], "Human-Owner")
        self.assertEqual(1, memory["counts"]["direct"])
        self.assertEqual(record["artifact_sha256"], memory["observations"][0]["used_sha256"])
        self.assertEqual([evaluation.report(pending)["run_id"]], memory["pending_runs"])
        with self.assertRaisesRegex(ValueError, "another actor"):
            evaluation.editorial_memory([str(self.run)], "other-owner")
        receipt = self.root / "publication.json"
        document = {"schema": evaluation.PUBLICATION_OBSERVATION_SCHEMA,
                    "artifact_sha256": record["artifact_sha256"], "platform": "x",
                    "publication_ref": "post-1", "source_ref": "platform-export:1",
                    "observed_at": "2026-12-08T10:00:00Z", "metrics": {"replies": 0, "impressions": 12}}
        receipt.write_text(json.dumps(document), encoding="utf-8")
        publication = evaluation.editorial_memory([str(self.run)], "human-owner", [receipt])
        self.assertEqual(document["metrics"], publication["reported_publication_observations"][0]["metrics"])
        document["artifact_sha256"] = "different-version"
        receipt.write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "match a verified artifact"):
            evaluation.editorial_memory([str(self.run)], "human-owner", [receipt])
        adopted.write_text("changed after adoption", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "artifact tamper"):
            evaluation.editorial_memory([str(self.run)], "human-owner")


if __name__ == "__main__":
    unittest.main()
