"""Structural architecture invariants for Folovo (non-deck surfaces).

Prevents regressions of unreachable design task routes, low-contrast WeChat
accents on light canvases, platform table drift in intake, and silent PASS when
editorial contract checks are unavailable.
"""
from __future__ import annotations

import unittest
from unittest import mock

from folovo import design, editorial_policy, intake, knowledge, platforms
from folovo.renderers import wechat


class FolovoNonDeckArchitectureInvariantsTest(unittest.TestCase):
    def test_every_declared_design_task_type_is_reachable_from_infer_task_type(self):
        probes = {
            "editorial": {"title": "普通深度随笔"},
            "business": {"title": "融资商业计划", "primary_platform": "bp-deck"},
            "product": {"title": "智能机器人软件产品发布评测"},
            "technical": {"title": "分布式协议系统设计"},
            "research": {"title": "年度行业报告", "primary_platform": "report"},
            "brand": {"title": "全新品牌发布会 keynote"},
            "luxury": {"title": "高端珠宝家族办公室洞察"},
            "hardware": {"title": "360 全景光学相机硬件拆解"},
            "ai_frontier": {"title": "多模态大模型 scaling law 前沿评测"},
            "humanities": {"title": "独立出版与人文艺术批评"},
            "swiss": {"title": "瑞士网格系统与包豪斯排版研究"},
            "bio_tech": {"title": "基因测序与临床生物医药进展"},
            "monograph": {"title": "建筑静奢画册展陈"},
            "exhibition": {"title": "先锋时装走秀解构海报"},
            "atelier": {"title": "酒红手作定制工坊 atelier 志"},
        }
        self.assertEqual(set(design.THEME_BY_TASK), set(probes))
        self.assertEqual(set(design.THEME_BY_TASK), set(design.ADD_BY_TASK))
        for expected_task, proj in probes.items():
            with self.subTest(task=expected_task):
                inferred = design.infer_task_type(proj)
                self.assertEqual(expected_task, inferred, f"Expected {expected_task!r} for {proj}, got {inferred!r}")

    def test_wechat_palette_guarantees_wcag_aa_accent_contrast_across_all_themes(self):
        ds = knowledge._load("design_systems")
        themes = list(ds.DESIGN_SYSTEMS.keys()) if ds is not None else list(design.THEMES)
        self.assertGreaterEqual(len(themes), 19)
        for theme_id in themes:
            with self.subTest(theme=theme_id):
                pal = wechat._wechat_palette(theme_id)
                rgb = wechat._hex_to_rgb(pal["accent"])
                self.assertIsNotNone(rgb, f"Invalid hex accent {pal['accent']} for {theme_id}")
                ratio = 1.05 / (wechat._rel_luminance(rgb) + 0.05)
                self.assertGreaterEqual(ratio, 4.5, f"{theme_id} WeChat accent {pal['accent']} contrast {ratio:.2f} < 4.5")

    def test_intake_platform_tables_match_canonical_platform_profiles(self):
        self.assertEqual(set(platforms.PLATFORM_PROFILES), set(intake.PLATFORM_LABELS))
        self.assertEqual(set(platforms.PLATFORM_PROFILES), set(intake.DEFAULT_LENGTH))
        opts = {o["value"]: o for o in intake.QUESTIONS["q_platform"]["options"]}
        self.assertEqual(set(platforms.PLATFORM_PROFILES), set(opts))
        for pid, cfg in platforms.PLATFORM_PROFILES.items():
            self.assertEqual(cfg["name"], intake.PLATFORM_LABELS[pid])
            self.assertEqual(cfg["default"], intake.DEFAULT_LENGTH[pid])
            if pid not in ("x", "video"):
                expected_range = f"{cfg['min']}–{cfg['max']}"
                self.assertIn(expected_range, opts[pid]["hint"], f"Length drift in intake q_platform for {pid}")

    def test_editorial_policy_audit_draft_returns_unchecked_when_shared_module_unavailable(self):
        with mock.patch.object(editorial_policy, "_shared", return_value=None):
            res = editorial_policy.audit_draft({}, "# Title\n\nBody")
        self.assertFalse(res["available"])
        self.assertEqual("UNCHECKED", res["verdict"])

    def test_official_compliance_gates_reach_platforms_fit_and_preference_overlay_reaches_rules(self):
        import json, tempfile
        from pathlib import Path
        from folovo import preference_learning

        profs = platforms.load_profiles()
        rep = knowledge.last_report()
        if rep.get("source") == "shared":
            self.assertTrue(rep.get("official_gates"), "Shared pack official compliance gates must not be dropped")
            self.assertTrue(profs["xiaohongshu"].get("official_gates"))
            fit_res = platforms.fit(
                "# 标题\n\n关注后回复领取资料，加我微信 vx:abc12345。\n\n" + "正文内容。" * 80 + "\n\n#标签1 #标签2 #标签3",
                "xiaohongshu",
            )
            self.assertTrue(any("官方合规提醒" in w for w in fit_res["warnings"]))

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / preference_learning.VOICE_OVERLAY_FILE
            p.write_text(json.dumps({"avoided_expressions": [{"expression": "赋能"}]}), encoding="utf-8")
            with mock.patch.object(preference_learning, "_resolve_store", return_value=Path(td)):
                rules_txt = editorial_policy.rules_for({})
            self.assertIn("赋能", rules_txt)


if __name__ == "__main__":
    unittest.main()
