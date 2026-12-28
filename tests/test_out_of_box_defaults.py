from __future__ import annotations

import ast
import os
import sys
from pathlib import Path
from unittest import TestCase, mock

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


class OutOfBoxDefaultsTest(TestCase):
    def test_pyproject_includes_default_document_and_zh_dependencies(self) -> None:
        text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
        try:
            import tomllib
        except ModuleNotFoundError:
            dependencies = ast.literal_eval("[" + text.split("dependencies = [", 1)[1].split("]", 1)[0] + "]")
        else:
            dependencies = tomllib.loads(text)["project"]["dependencies"]
        deps = " ".join(dependencies).lower()
        for pkg in (
            "feedparser",
            "beautifulsoup4",
            "pypdf",
            "python-docx",
            "python-pptx",
            "markdown-it-py",
            "pillow",
            "rapidfuzz",
            "jieba",
        ):
            self.assertIn(pkg, deps, f"missing default dependency {pkg}")

    def test_routing_works_without_external_taste_home(self) -> None:
        from folovo import routing

        with mock.patch.dict(os.environ, {"MY_TASTE_HOME": "/nonexistent/my-taste"}, clear=False):
            res = routing.classify("做两张给投资委员会看的幻灯片")
        self.assertEqual(res["intent"], "deck")
        self.assertIn("reasons", res)

    def test_routing_handles_negation_and_clarification(self) -> None:
        from folovo import routing

        for expr, expected in (
            ("不要做 PPT，只改一下这段话", "polish"),
            ("不要做PPT，只改这段话", "polish"),
            ("不要做PPT只润色原文", "polish"),
            ("别写报告改成PPT", "deck"),
            ("不用写长报告，帮我把三条要点顺顺语气", "polish"),
        ):
            res = routing.classify(expr)
            self.assertEqual(res["intent"], expected, f"{expr!r} -> {res}")
            self.assertTrue(res.get("negated_intents"), f"missing negated_intents for {expr!r}")

        ambig = routing.classify("帮我把这段想法整理一下")
        self.assertEqual(ambig["confidence"], "low")
        self.assertTrue(ambig.get("clarify_options"))
