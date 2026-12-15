"""Tests for FOL-02: local My Voice / My Taste incremental preference learning."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from folovo import mcp, preference_learning as pl


class PreferenceLearningTest(unittest.TestCase):
    def test_voice_and_taste_feedback_synthesis_and_category_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / ".folovo" / "preferences"

            # 1. Voice personal_preference edit: strips AI filler, adds analytical section, tightens text
            ev1 = pl.record_edit_feedback(
                store,
                kind="voice",
                before="这篇文章旨在持续赋能行业并打造全链路闭环，值得注意的是，这非常强大且领先，具有颠覆意义。",
                after="## 核心判断\n\n团队交付耗时从 4 小时降到 30 分钟。\n\n## 边界\n\n仅统计内部实测样本。",
                decision="edited",
                reason="去掉空话，增加核心判断和边界章节",
                artifact_ref="draft:D1",
                category="personal_preference",
            )
            self.assertEqual("folovo.preference-learning/1", ev1["schema"])
            self.assertIn("赋能", ev1["diff"]["deleted_filler_words"])
            self.assertIn("闭环", ev1["diff"]["deleted_filler_words"])
            self.assertIn("核心判断", ev1["diff"]["added_sections"])

            # 2. Second voice feedback reinforcing the same avoided term
            ev2 = pl.record_edit_feedback(
                store,
                kind="voice",
                before="新平台将赋能业务增长。",
                after="新平台帮助团队每周减少 2 小时核对成本。",
                decision="edited",
                category="personal_preference",
            )
            self.assertNotEqual(ev1["event_id"], ev2["event_id"])

            # 3. Taste edit: swaps palette, style, and layout
            ev3 = pl.record_edit_feedback(
                store,
                kind="taste",
                before={"theme": "acid-noir", "style": "cinema-broadcast-data", "layout": "icon_pillars"},
                after={"theme": "pine-amber", "style": "quiet-luxury-editorial", "layout": "color_band_thesis"},
                decision="edited",
                reason="更偏好静奢编辑风和深松木琥珀配色",
                category="personal_preference",
            )
            self.assertEqual({"from": "acid-noir", "to": "pine-amber"}, ev3["diff"]["palette_swap"])
            self.assertEqual({"from": "cinema-broadcast-data", "to": "quiet-luxury-editorial"}, ev3["diff"]["style_swap"])

            # 4. Objective fact & domain rule MUST stay isolated from personal overlays
            ev_fact = pl.record_edit_feedback(
                store,
                kind="voice",
                before="营收为 100 万，赋能团队。",
                after="营收为 120 万。",
                decision="edited",
                reason="财报原始数字修正",
                category="objective_fact",
            )
            ev_rule = pl.record_edit_feedback(
                store,
                kind="taste",
                before={"theme": "obsidian-signal"},
                after={"theme": "cloud-teal"},
                decision="edited",
                reason="医疗合规必须浅色底",
                category="domain_rule",
            )

            syn = pl.synthesize_profile(store)
            self.assertTrue(Path(syn["voice_overlay_path"]).is_file())
            self.assertTrue(Path(syn["taste_overlay_path"]).is_file())
            self.assertFalse(syn["isolated"]["global_domain_rules_mutated"])
            self.assertEqual([ev_fact["event_id"]], syn["isolated"]["objective_fact_event_ids"])
            self.assertEqual(1, len(syn["isolated"]["domain_rule_observations"]))

            voice = syn["voice_overlay"]
            self.assertEqual(2, voice["event_count"])
            avoided = {r["expression"]: r for r in voice["avoided_expressions"]}
            self.assertIn("赋能", avoided)
            self.assertEqual(2, avoided["赋能"]["count"])
            self.assertNotIn(ev_fact["event_id"], voice["provenance_event_ids"])

            taste = syn["taste_overlay"]
            self.assertEqual(1, taste["event_count"])
            self.assertEqual("pine-amber", taste["preferred_palettes"][0]["value"])
            self.assertEqual("quiet-luxury-editorial", taste["preferred_styles"][0]["value"])
            self.assertEqual("color_band_thesis", taste["preferred_layouts"][0]["value"])
            self.assertNotIn("cloud-teal", [p["value"] for p in taste["preferred_palettes"]])
            self.assertTrue(any(r["value"] == "acid-noir" for r in taste["rejected_patterns"]))

            # 5. Rollback removes the rolled-back event cleanly from overlays
            rb = pl.rollback_event(store, ev3["event_id"], reason="撤销测试偏好")
            self.assertEqual(ev3["event_id"], rb["rolled_back_event_id"])
            self.assertEqual(1, rb["rolled_back_events"])
            self.assertEqual(0, rb["synthesis"]["taste_overlay"]["event_count"])
            self.assertEqual([], rb["synthesis"]["taste_overlay"]["preferred_palettes"])

            # Double rollback raises ValueError
            with self.assertRaises(ValueError):
                pl.rollback_event(store, ev3["event_id"])

    def test_inspect_preference_status_detects_split_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            voice_dir = root / "my-voice"
            taste_dir = root / "my-taste"
            (voice_dir / "modules").mkdir(parents=True)
            (taste_dir / "modules").mkdir(parents=True)
            (voice_dir / "modules" / "vp.md").write_text("# Voice Profile\n", encoding="utf-8")
            (voice_dir / "modules" / "we.md").write_text("# Writing Engine\n", encoding="utf-8")
            (taste_dir / "modules" / "cd.md").write_text("# Creative Direction\n", encoding="utf-8")
            (taste_dir / "modules" / "dr.md").write_text("# Document Renderer\n", encoding="utf-8")
            (voice_dir / "my-voice.manifest.json").write_text(json.dumps({
                "schema": "my-taste.modules/1", "version": "2.9.0",
                "modules": {
                    "voice_profile": {"version": "1.2.0", "entry": "modules/vp.md", "inputs": [], "outputs": []},
                    "writing_engine": {"version": "1.2.0", "entry": "modules/we.md", "inputs": [], "outputs": []},
                },
            }), encoding="utf-8")
            (taste_dir / "my-taste.manifest.json").write_text(json.dumps({
                "schema": "my-taste.modules/1", "version": "1.1.0",
                "modules": {
                    "creative_direction": {"version": "1.1.0", "entry": "modules/cd.md", "inputs": [], "outputs": []},
                    "document_renderer": {"version": "1.1.0", "entry": "modules/dr.md", "inputs": [], "outputs": []},
                },
            }), encoding="utf-8")

            store = root / "prefs"
            status = pl.inspect_preference_status(
                store,
                env={"FOLOVO_MYVOICE_HOME": str(voice_dir), "FOLOVO_MYTASTE_HOME": str(taste_dir)},
            )
            self.assertEqual("split", status["capability_mode"])
            self.assertTrue(status["manifests"]["voice_profile"]["available"])
            self.assertTrue(status["manifests"]["creative_direction"]["available"])
            self.assertTrue(status["manifests"]["voice_profile"]["manifest_sha256"].startswith("sha256:"))

    def test_mcp_editorial_memory_and_cli_integration(self) -> None:
        self.assertEqual(12, len(mcp.TOOLS))
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "prefs")
            rec_res = mcp._call_tool("folovo_editorial_memory", {
                "action": "record_feedback",
                "store_dir": store,
                "kind": "voice",
                "before": "持续赋能团队打造无缝体验。",
                "after": "团队每天节省 30 分钟。",
                "decision": "edited",
                "category": "personal_preference",
            })
            self.assertFalse(rec_res.get("isError"), rec_res)
            eid = json.loads(rec_res["content"][0]["text"])["event_id"]

            syn_res = mcp._call_tool("folovo_editorial_memory", {"action": "synthesize", "store_dir": store})
            self.assertFalse(syn_res.get("isError"), syn_res)
            self.assertEqual(1, json.loads(syn_res["content"][0]["text"])["voice_overlay"]["event_count"])

            stat_res = mcp._call_tool("folovo_editorial_memory", {"action": "status", "store_dir": store})
            self.assertFalse(stat_res.get("isError"), stat_res)
            self.assertEqual(1, json.loads(stat_res["content"][0]["text"])["events"]["active_events"])

            rb_res = mcp._call_tool("folovo_editorial_memory", {"action": "rollback", "store_dir": store, "event_id": eid})
            self.assertFalse(rb_res.get("isError"), rb_res)
            self.assertEqual(0, json.loads(rb_res["content"][0]["text"])["active_events"])

            # Standalone CLI
            self.assertEqual(0, pl.main(["--store-dir", store, "status"]))


if __name__ == "__main__":
    unittest.main()
