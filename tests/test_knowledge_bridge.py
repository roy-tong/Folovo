"""Shared knowledge pack consumption: provenance, overlay, and explicit fallback."""
from __future__ import annotations

import unittest

from folovo import knowledge, platforms


class KnowledgeBridgeTest(unittest.TestCase):
    def test_shared_pack_supplies_editorial_profiles(self) -> None:
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        profiles = platforms.load_profiles()
        report = platforms.knowledge_source()
        self.assertEqual(report["source"], "shared")
        self.assertTrue(report["digest"].startswith("sha256:"))
        # 编辑型意图的上限来自共享包，不是本地常量
        self.assertEqual(profiles["xiaohongshu"]["max"], 900)
        self.assertEqual(profiles["wechat"]["min"], 1500)

    def test_local_fallback_is_reported_not_hidden(self) -> None:
        original = knowledge.shared_platforms
        try:
            knowledge.shared_platforms = lambda: None
            profiles = {"xiaohongshu": {"id": "xiaohongshu", "max": 900}}
            report = knowledge.overlay(profiles)
            self.assertEqual(report["source"], "local")
            self.assertIn("not importable", report["reason"])
            self.assertEqual(profiles["xiaohongshu"]["max"], 900)
            self.assertEqual(knowledge.provenance()["source"], "local")
        finally:
            knowledge.shared_platforms = original

    def test_overlay_only_consumes_own_product_rules(self) -> None:
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        profiles = {"xiaohongshu": {"id": "xiaohongshu", "max": 1, "min": 0}}
        report = knowledge.overlay(profiles)
        # growovo 的小红书口径是 700，Folovo 的产品推广规则不能覆盖编辑型口径
        self.assertEqual(profiles["xiaohongshu"]["max"], 900)
        self.assertIn("xiaohongshu", report["platforms"])
        self.assertEqual(knowledge.provenance()["intent"], "editorial_insight")

    def test_loaded_pack_is_inside_the_declared_version_range(self) -> None:
        """版本固定：当前共享包必须落在 Folovo 声明的区间里，否则要报红。"""
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        report = knowledge.overlay({"xiaohongshu": {"id": "xiaohongshu"}})
        self.assertEqual("shared", report["source"])
        self.assertTrue(report["compatible"], report.get("compatibility"))
        provenance = knowledge.provenance()
        self.assertEqual("compatible", provenance["compat_state"])
        self.assertEqual(knowledge.KNOWLEDGE_PACK_RANGE, provenance["declared_range"])

    def test_pack_outside_the_declared_range_is_reported_not_hidden(self) -> None:
        module = knowledge.shared_platforms()
        if module is None:
            self.skipTest("ovo_content not importable in this environment")
        original = knowledge.KNOWLEDGE_PACK_RANGE
        try:
            knowledge.KNOWLEDGE_PACK_RANGE = {"min": "2030.01.01", "max_exclusive": "2031.01.01"}
            profiles = {"xiaohongshu": {"id": "xiaohongshu", "max": 1, "min": 0}}
            report = knowledge.overlay(profiles)
            # 包版本对不上也要能干活：规则照样用上，但结论必须是「不兼容」
            self.assertEqual(900, profiles["xiaohongshu"]["max"])
            self.assertFalse(report["compatible"])
            self.assertEqual("below_minimum", report["compatibility"]["state"])
            self.assertFalse(knowledge.provenance()["compatible"])
        finally:
            knowledge.KNOWLEDGE_PACK_RANGE = original


if __name__ == "__main__":
    unittest.main()
