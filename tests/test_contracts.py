from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVO_LAB = ROOT.parent / "ovo-lab"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if OVO_LAB.is_dir() and str(OVO_LAB) not in sys.path:
    sys.path.insert(0, str(OVO_LAB))

from folovo import contracts, document_ir, knowledge  # noqa: E402
from folovo.renderers import blog  # noqa: E402


class FolovoContractsAndSafetyTest(unittest.TestCase):
    def test_c01_bundle_and_proof_bundle_validate(self):
        from ovo_acceptance import adapters, proof

        with tempfile.TemporaryDirectory() as tmp:
            ev_file = Path(tmp) / "draft.md"
            ev_file.write_text("# Title\n\nVerified claim.\n", encoding="utf-8")
            # Missing evidence must not fabricate completed
            incomplete = contracts.export_c01_bundle(
                task_id="folovo-test-missing",
                project_id="demo-proj",
                authorization_ref="auth-demo",
            )
            self.assertNotEqual("completed", incomplete["task_result"]["status"])
            self.assertTrue(adapters.verify_product_c01_bundle(incomplete)["ok"])

            bundle = contracts.export_c01_bundle(
                task_id="folovo-test-01",
                project_id="demo-proj",
                status="completed",
                evidence_refs=[str(ev_file)],
                artifact_path=ev_file,
                authorization_ref="auth-demo",
            )
            check = adapters.verify_product_c01_bundle(bundle, evidence_root=tmp)
            self.assertTrue(check["ok"], check["errors"])
            self.assertIn("artifact_sha256", bundle["result_receipt"]["qualification"])
            self.assertIn("evidence_sha256", bundle["result_receipt"]["qualification"])

            proof_dir = contracts.export_proof_bundle(
                Path(tmp) / "proof",
                project_id="demo-proj",
                draft_text="# Title\n\nVerified claim.\n",
            )
            res = proof.validate_proof_bundle(proof_dir)
            self.assertEqual([], res["errors"], res)
            receipt = adapters.receipt_from_proof_bundle(proof_dir, reviewed_by="qa")
            self.assertEqual("folovo", receipt["origin_product"])

    def test_askovo_to_folovo_reasoning_import(self):
        reasoning = {
            "study_id": "study-001",
            "decision_question": "Should we launch Team Tier?",
            "nodes": {
                "scene": "Weekly buyer close",
                "user": "Ops lead",
                "pain": "Unreconciled bills",
                "need": "Evidence-backed invoice check",
                "feature": "Period close diff",
                "product": "Verovo",
                "business": "Lower audit cost",
            },
            "evidence_refs": ["E01", "E02"],
        }
        imported = contracts.import_askovo_reasoning(reasoning)
        self.assertEqual("askovo", imported["origin_product"])
        self.assertEqual(set(contracts.SEVEN_NODES), set(imported["seven_nodes"]))
        self.assertEqual(["E01", "E02"], imported["evidence_refs"])
        with self.assertRaises(ValueError):
            contracts.import_askovo_reasoning({"nodes": {"scene": "only one"}})

    def test_folovo_to_vidovo_storyboard_handoff_requires_approval(self):
        from folovo import approval as approval_mod

        shots = [{
            "description": "Cover",
            "text_blocks": [{"block_id": "b1", "text": "Hi", "role": "title"}],
            "sources": [{"ref": "E01", "url": "https://example.org", "title": "Source"}],
        }]
        # Bare actor/review_id without HMAC confirmation_token must be rejected
        with self.assertRaises(ValueError):
            contracts.export_storyboard_handoff(
                project_id="demo", draft_id="D1", draft_text="approved text",
                title="Demo", shots=shots, actor="roy", review_id="R-1",
            )
        review = {
            "id": "R-1",
            "content_sha256": contracts._sha256_text("approved text"),
            "verdict": "PASS",
        }
        token = approval_mod.issue_confirmation("demo", "D1", review, "roy")
        # Tampered draft_text must be rejected even with a real token
        with self.assertRaises(ValueError):
            contracts.export_storyboard_handoff(
                project_id="demo", draft_id="D1", draft_text="tampered text",
                title="Demo", shots=shots, confirmation_token=token, review=review,
            )
        doc = contracts.export_storyboard_handoff(
            project_id="demo",
            draft_id="D1",
            draft_text="approved text",
            title="Demo Storyboard",
            shots=shots,
            confirmation_token=token,
            review=review,
        )
        self.assertEqual("ovo.storyboard-handoff/1", doc["schema"])
        self.assertEqual(doc["source"]["content_sha256"], doc["approval"]["content_sha256"])
        self.assertEqual("roy", doc["approval"]["actor"])
        self.assertEqual("R-1", doc["approval"]["review_id"])
        self.assertEqual(token, doc["approval"]["confirmation_token"])

    def test_fallback_markdown_blocks_javascript_urls_and_blog_sets_csp(self):
        rendered = document_ir._fallback_inline_html(
            "[click](javascript:alert(1)) [cred](https://user:pass@evil.example/a) [ok](https://example.org)"
        )
        self.assertNotIn("javascript:", rendered.lower())
        self.assertNotIn("user:pass", rendered)
        self.assertIn('href="https://example.org"', rendered)

        doc = document_ir.compile_document(
            "demo",
            {"draft_id": "D1", "markdown": "# Title\n\nBody text.\n", "platform": "blog"},
            {},
            "Title",
            {"verdict": "PASS"},
        )
        html = blog.render_blog(doc)
        self.assertIn("Content-Security-Policy", html)
        self.assertNotIn("script-src 'unsafe-inline'", html)

    def test_dual_directory_voice_and_taste_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            voice_dir = Path(tmp) / "my-voice"
            taste_dir = Path(tmp) / "my-taste"
            (voice_dir / "modules").mkdir(parents=True)
            (taste_dir / "modules").mkdir(parents=True)
            (voice_dir / "modules" / "vp.md").write_text("VOICE TEXT", encoding="utf-8")
            (taste_dir / "modules" / "cd.md").write_text("TASTE TEXT", encoding="utf-8")
            (voice_dir / "manifest.json").write_text(json.dumps({
                "schema": "my-voice.modules/1",
                "version": "2.8.0",
                "modules": {
                    "voice_profile": {"version": "1.1.0", "entry": "modules/vp.md", "inputs": ["a"], "outputs": ["b"]},
                },
            }), encoding="utf-8")
            (taste_dir / "manifest.json").write_text(json.dumps({
                "schema": "my-taste.modules/1",
                "version": "1.0.0",
                "modules": {
                    "creative_direction": {"version": "1.0.0", "entry": "modules/cd.md", "inputs": ["a"], "outputs": ["b"]},
                },
            }), encoding="utf-8")
            old_env = {k: os.environ.get(k) for k in ("MYVOICE_HOME", "MYTASTE_HOME", "OVO_MYVOICE_HOME", "OVO_MYTASTE_HOME", "FOLOVO_MYVOICE_HOME", "FOLOVO_MYTASTE_HOME")}
            try:
                for k in old_env:
                    os.environ.pop(k, None)
                os.environ["MYVOICE_HOME"] = str(voice_dir)
                os.environ["MYTASTE_HOME"] = str(taste_dir)
                v = knowledge.load_voice_module("voice_profile")
                t = knowledge.load_voice_module("creative_direction")
                self.assertTrue(v["available"], v)
                self.assertTrue(t["available"], t)
                self.assertEqual("VOICE TEXT", v["text"])
                self.assertEqual("TASTE TEXT", t["text"])
                self.assertEqual("2.8.0", v["manifest_version"])
                self.assertEqual("1.0.0", t["manifest_version"])
            finally:
                for k, val in old_env.items():
                    if val is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = val


if __name__ == "__main__":
    unittest.main()
