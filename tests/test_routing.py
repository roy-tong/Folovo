"""生产意图路由：轻重分档、证据下限、默认演示稿档位。"""
from __future__ import annotations

import os
import tempfile
import unittest

from folovo import projects, research, routing


class RoutingClassifyTest(unittest.TestCase):
    def test_six_intents_are_classified(self) -> None:
        cases = {
            "帮我把这段话润色一下": "polish",
            "写一份 AI 眼镜行业调研报告": "report",
            "做个 BP 路演方案": "deck",
            "我觉得这次发布会翻车是预期管理的问题": "take",
            "刚刚突发：某公司发布会演示失败": "news",
            "写一篇关于 AI Agent 定价的长文": "article",
        }
        for text, expected in cases.items():
            decision = routing.classify(text)
            self.assertEqual(decision["intent"], expected, f"{text} → {decision}")

    def test_nothing_matches_falls_back_to_default_with_reason(self) -> None:
        decision = routing.classify("")
        self.assertEqual(decision["intent"], routing.DEFAULT_INTENT)
        self.assertEqual(decision["confidence"], "low")
        self.assertTrue(decision["reasons"])

    def test_tie_is_reported_not_hidden(self) -> None:
        decision = routing.classify("出个方案和一份报告")
        self.assertEqual(decision["intent"], "deck")
        self.assertEqual(decision["confidence"], "low")
        self.assertTrue(any("同分" in reason for reason in decision["reasons"]))

    def test_unknown_intent_falls_back_and_says_so(self) -> None:
        body = routing.plan("nonsense")
        self.assertEqual(body["intent"], routing.DEFAULT_INTENT)
        self.assertEqual(body["fallback_from"], "nonsense")
        self.assertEqual(body["evidence"]["min_external_items"], 4)


class RoutingPlanTest(unittest.TestCase):
    def test_weights_are_ordered_light_to_heavy(self) -> None:
        light = {name for name, plan in routing.PLANS.items() if plan["weight"] == "light"}
        heavy = {name for name, plan in routing.PLANS.items() if plan["weight"] == "heavy"}
        self.assertEqual(light, {"polish", "take", "news"})
        self.assertEqual(heavy, {"report", "deck"})
        for name in light:
            self.assertLess(routing.PLANS[name]["evidence"]["min_external_items"],
                            routing.PLANS["report"]["evidence"]["min_external_items"], name)

    def test_every_plan_declares_stages_and_boundary(self) -> None:
        for name in routing.intents():
            body = routing.plan(name)
            self.assertTrue(body["required_stages"], name)
            self.assertIn("intake", body["required_stages"], name)
            self.assertIn("review", body["required_stages"], name)
            self.assertIn(body["deck_tier"], ("structural-draft", "professional", "creative"), name)
            self.assertTrue(body["boundary"])

    def test_thresholds_follow_the_declared_intent(self) -> None:
        self.assertEqual(routing.thresholds({"intent": "polish"})["min_external_items"], 0)
        self.assertEqual(routing.thresholds({"intent": "report"})["min_external_items"], 8)
        # 未声明意图时保持深度文章口径（4/3），不能悄悄放宽
        legacy = routing.thresholds({"seed_type": "unknown"})
        self.assertEqual(legacy["intent"], "article")
        self.assertEqual(legacy["min_external_items"], 4)
        self.assertEqual(legacy["min_independent_sources"], 3)
        self.assertFalse(legacy["official_required"])
        # 公司/产品/事件题材仍要官方来源
        self.assertTrue(routing.thresholds({"seed_type": "event"})["official_required"])


class RoutingGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name

    def tearDown(self) -> None:
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        self.tmp.cleanup()

    def _project(self, intent: str, items: int, independent: int, official: int) -> str:
        project = projects.create_project("测试素材", seed_type="unknown", title="测试", intent=intent)
        projects.write_json(project["id"], "coverage.json", {
            "project_id": project["id"], "items": items, "facts": items,
            "independent_sources": independent, "official_sources": official,
            "seed_sources": 0, "by_source": {}, "by_category": {}, "gaps": [], "verdict": "PASS",
        })
        return project["id"]

    def test_polish_is_not_blocked_by_article_thresholds(self) -> None:
        pid = self._project("polish", items=0, independent=0, official=0)
        info = research.gate(pid)
        self.assertFalse(info["blocked"], info["blockers"])
        self.assertEqual(info["intent"], "polish")
        self.assertEqual(info["thresholds"]["min_external_items"], 0)

    def test_report_is_stricter_than_article(self) -> None:
        pid = self._project("report", items=5, independent=4, official=1)
        info = research.gate(pid)
        self.assertTrue(info["blocked"], info["blockers"])
        self.assertEqual(info["intent"], "report")
        self.assertTrue(any("8 条" in blocker for blocker in info["blockers"]))

    def test_article_default_is_unchanged(self) -> None:
        pid = self._project("article", items=4, independent=3, official=0)
        info = research.gate(pid)
        self.assertFalse(info["blocked"], info["blockers"])
        blocked = self._project("article", items=3, independent=3, official=0)
        self.assertTrue(research.gate(blocked)["blocked"])

    def test_project_records_intent_and_plan(self) -> None:
        pid = self._project("deck", items=0, independent=0, official=0)
        project = projects.load_project(pid)
        self.assertEqual(project["intent"], "deck")
        self.assertEqual(project["production_plan"]["deck_tier"], "professional")
        self.assertEqual(routing.summary(project)["intent"], "deck")

    def test_undeclared_intent_is_detected_from_the_seed(self) -> None:
        project = projects.create_project("写一份 AI 眼镜行业调研报告", seed_type="unknown", title="调研")
        self.assertEqual(project["intent"], "report")
        self.assertEqual(project["intent_decision"]["confidence"], "high")


if __name__ == "__main__":
    unittest.main()
