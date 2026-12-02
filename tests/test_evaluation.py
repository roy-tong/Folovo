from __future__ import annotations

import hashlib
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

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
        self.alpha.write_text("# Shared title\n\nFirst candidate answer.\n", encoding="utf-8")
        self.beta.write_text("# Shared title\n\nSecond candidate answer.\n", encoding="utf-8")
        self.run = self.root / "run"
        self.full = self.root / "rendered-page.png"
        self.sheet = self.root / "contact-sheet.png"
        self.full.write_bytes(png())
        self.sheet.write_bytes(png(1280, 480))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def prepare(self, visual: bool = True):
        return evaluation.prepare(
            [self.alpha, self.beta], self.run,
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
                row["visual"] = {
                    "score": 4,
                    "notes": "fixture visual review",
                    "hard_failures": [],
                    "evidence": {
                        "full_size": [{"path": str(self.full), "sha256": sha256(self.full), "kind": "rendered_page"}],
                        "contact_sheet": {"path": str(self.sheet), "sha256": sha256(self.sheet), "kind": "contact_sheet"},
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

    def test_packets_are_opaque_and_do_not_leak_origin_metadata(self) -> None:
        prepared = self.prepare()
        packet_ids = [row["packet_id"] for row in prepared["packets"]]
        self.assertEqual(2, len(set(packet_ids)))
        self.assertTrue(all(len(row["packet_id"]) >= 20 for row in prepared["packets"]))
        public_text = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (self.run / "packets").rglob("*.json")
        ) + json.dumps(prepared, ensure_ascii=False)
        for forbidden in (str(self.alpha), str(self.beta), self.alpha.name, self.beta.name,
                          "private-origin-alphabet", "private-origin-broadcast",
                          "candidate_id", "source_path", "original_name", "original_index"):
            self.assertNotIn(forbidden, public_text)
        self.assertTrue(all(row["source_sha256"].startswith("sha256:") for row in prepared["packets"]))

    def test_private_mapping_is_separate_and_hash_bound(self) -> None:
        prepared = self.prepare()
        mapping_path = self.run / "private" / "mapping.json"
        self.assertTrue(mapping_path.is_file())
        self.assertFalse((self.run / "packets" / "mapping.json").exists())
        self.assertNotIn("mapping", json.dumps(prepared))
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        self.assertEqual("folovo.evaluation-mapping/1", mapping["schema"])
        self.assertEqual({row["packet_id"] for row in prepared["packets"]},
                         {row["packet_id"] for row in mapping["candidates"]})
        manifest = json.loads((self.run / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(sha256(mapping_path), manifest["mapping_sha256"])

    def test_packet_tamper_is_detected_before_review_lock(self) -> None:
        prepared = self.prepare()
        artifact = Path(prepared["packets"][0]["artifact"])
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

    def test_visual_evidence_must_be_real_images_with_matching_hashes(self) -> None:
        self.prepare()
        fake = self.root / "fake.png"
        fake.write_text("not an image", encoding="utf-8")
        submission = self.review()
        submission["reviews"][0]["visual"]["evidence"]["full_size"][0] = {
            "path": str(fake), "sha256": sha256(fake), "kind": "rendered_page",
        }
        with self.assertRaisesRegex(ValueError, "image|PNG|JPEG|GIF|WebP"):
            evaluation.submit(self.run, submission)
        submission = self.review()
        submission["reviews"][0]["visual"]["evidence"]["contact_sheet"]["sha256"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(ValueError, "hash|sha256"):
            evaluation.submit(self.run, submission)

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

    def test_direct_adoption_requires_selected_candidate_hash_equality(self) -> None:
        revealed, _ = self.submit_and_reveal()
        packet = revealed["candidates"][0]
        adopted = self.root / "adopted.md"
        adopted.write_text("edited bytes", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "hash|equality|match"):
            evaluation.adopt(self.run, "direct", packet_id=packet["packet_id"],
                             artifact_path=adopted, actor="human-owner")
        adopted.write_bytes(Path(packet["source_path"]).read_bytes())
        result = evaluation.adopt(self.run, "direct", packet_id=packet["packet_id"],
                                  artifact_path=adopted, actor="human-owner")
        self.assertEqual("direct", result["decision"])
        self.assertEqual(packet["source_sha256"], result["artifact_sha256"])
        self.assertEqual("direct", evaluation.report(self.run)["adoption"]["decision"])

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
        evaluation.prepare([self.alpha, self.beta], other, visual_required=False)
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


if __name__ == "__main__":
    unittest.main()
