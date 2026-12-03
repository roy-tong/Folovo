from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from folovo import deck, delivery, design, projects


class DesignPlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["FOLOVO_HOME"] = self.tmp.name

    def tearDown(self) -> None:
        os.environ.pop("FOLOVO_HOME", None)
        self.tmp.cleanup()

    def test_registry_is_complete_and_unique(self) -> None:
        registry = design.load_registry()
        self.assertEqual(registry["schema"], design.REGISTRY_SCHEMA)
        rows = registry["primitives"]
        self.assertEqual(len(rows), 12)
        ids = [row["id"] for row in rows]
        self.assertEqual(len(ids), len(set(ids)))
        for row in rows:
            self.assertTrue(row.get("intent"))
            self.assertTrue(row.get("renderers"))
            self.assertIn("html-deck", row["renderers"])

    def test_task_type_selects_theme_and_small_plan(self) -> None:
        cases = {
            "business": "venture-narrative",
            "product": "product-minimalism",
            "research": "research-intelligence",
            "technical": "technical-precision",
            "brand": "brand-keynote",
            "editorial": "executive-editorial",
        }
        for task, theme in cases.items():
            plan = design.plan_design(task_type=task, format_name="html-deck")
            self.assertEqual(plan["theme"], theme)
            self.assertEqual(plan["schema"], design.PLAN_SCHEMA)
            self.assertGreaterEqual(len(plan["primitives"]), design.MIN_PRIMITIVES)
            self.assertLessEqual(len(plan["primitives"]), design.MAX_PRIMITIVES)
            self.assertEqual(design.validate_plan(plan), [])

    def test_docx_and_pdf_do_not_require_motion(self) -> None:
        for fmt in ("docx", "pdf"):
            plan = design.plan_design(task_type="business", format_name=fmt)
            motion = [row["id"] for row in plan["primitives"]
                      if row["id"].startswith(design.MOTION_PREFIX)]
            self.assertEqual(motion, [], fmt)
            self.assertEqual(plan["renderer"], fmt)

    def test_web_only_pin_is_not_planned_for_non_html(self) -> None:
        for fmt in ("pptx", "html-deck", "docx", "pdf"):
            plan = design.plan_design(task_type="brand", format_name=fmt)
            ids = [row["id"] for row in plan["primitives"]]
            self.assertNotIn("motion.scroll-pin", ids, fmt)
        plan = design.plan_design(task_type="brand", format_name="html")
        self.assertIn("motion.scroll-pin", [row["id"] for row in plan["primitives"]])

    def test_legacy_theme_aliases_are_normalized(self) -> None:
        self.assertEqual(design.normalize_theme("dark"), "brand-keynote")
        self.assertEqual(design.normalize_theme("light"), "executive-editorial")
        self.assertEqual(design.normalize_theme("venture-narrative"), "venture-narrative")

    def test_invalid_theme_is_reported(self) -> None:
        plan = design.plan_design(task_type="business", format_name="html-deck")
        plan["theme"] = "not-a-theme"
        problems = design.validate_plan(plan)
        self.assertTrue(any("theme" in problem for problem in problems))

    def test_design_request_carries_plan(self) -> None:
        pid = "p-design-plan"
        projects.create_project(
            "OVO Lab seed BP", seed_type="text", title="OVO Lab V4.0",
            project_id=pid, platform="bp-deck", audience="种子轮投资人", intent="deck",
        )
        request = delivery.build_design_request(pid)
        self.assertEqual(request["theme"], "venture-narrative")
        plan = request["design_plan"]
        self.assertEqual(plan["schema"], design.PLAN_SCHEMA)
        self.assertIn("motion.reveal-stagger", [row["id"] for row in plan["primitives"]])
        self.assertIn("design_plan", request)
        self.assertTrue(request["digest"].startswith("sha256:"))

    def test_fallback_shell_uses_named_theme_tokens(self) -> None:
        css = '[data-theme="technical-precision"]{--bg:#0c1418;--ink:#f5f3ec;--accent:#4fd1c5;}'
        html = deck._creative_shell(
            "Shell test", "", [{"html": "<h1>Test</h1>", "theme": "light"}],
            {"width": 1600, "height": 900},
            theme="technical-precision", themes_css=css,
        )
        self.assertIn('data-theme="technical-precision"', html)
        self.assertIn("--bg:#0c1418", html)
        self.assertIn('data-theme="light"', html)


if __name__ == "__main__":
    unittest.main()
