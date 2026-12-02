from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from folovo import cli, evaluation, mcp


class EvaluationSurfaceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.run = self.root / "run"
        self.candidate = self.root / "candidate.md"
        self.candidate.write_text("candidate with private origin", encoding="utf-8")
        self.review_candidate = self.root / "blinded.md"
        self.review_candidate.write_text("blinded candidate", encoding="utf-8")
        self.review_file = self.root / "review.json"
        self.review_file.write_text("{}", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def invoke_cli(self, argv):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main(argv)
        self.assertEqual(0, code, output.getvalue())
        return json.loads(output.getvalue())

    def test_cli_prepare_and_report_execute_the_same_core(self) -> None:
        prepared = self.invoke_cli([
            "evaluation", "prepare", "--out", str(self.run),
            "--candidate", str(self.candidate), "--review", str(self.review_candidate), "--content-only",
        ])
        self.assertEqual("not_run", prepared["result"])
        reported = self.invoke_cli(["evaluation", "report", "--run", str(self.run)])
        self.assertEqual(prepared["run_id"], reported["run_id"])
        self.assertEqual(evaluation.report(self.run), reported)

    def test_cli_submit_reveal_adopt_delegate_to_core(self) -> None:
        cases = [
            ("submit", ["evaluation", "submit", "--run", str(self.run), "--file", str(self.review_file)], {"ok": True}),
            ("reveal", ["evaluation", "reveal", "--run", str(self.run)], {"status": "revealed"}),
            ("adopt", ["evaluation", "adopt", "--run", str(self.run), "--decision", "rejected",
                       "--actor", "human-owner", "--reason", "no"], {"decision": "rejected"}),
        ]
        for function, argv, expected in cases:
            with self.subTest(function=function):
                with mock.patch.object(evaluation, function, return_value=expected) as call:
                    self.assertEqual(expected, self.invoke_cli(argv))
                    call.assert_called_once()

    def test_mcp_exposes_all_five_operations_and_delegates(self) -> None:
        expected_names = {
            "folovo_evaluation_prepare", "folovo_evaluation_submit", "folovo_evaluation_reveal",
            "folovo_evaluation_adopt", "folovo_evaluation_report",
        }
        self.assertTrue(expected_names.issubset({tool["name"] for tool in mcp.TOOLS}))
        cases = [
            ("prepare", {"candidates": [{"path": str(self.candidate), "review_path": str(self.review_candidate)}], "out": str(self.run), "visual_required": False}, {"result": "not_run"}),
            ("submit", {"run": str(self.run), "review": {"reviews": []}}, {"ok": True}),
            ("reveal", {"run": str(self.run)}, {"status": "revealed"}),
            ("adopt", {"run": str(self.run), "decision": "rejected", "actor": "human-owner"}, {"decision": "rejected"}),
            ("report", {"run": str(self.run)}, {"result": "not_run"}),
        ]
        for function, arguments, expected in cases:
            with self.subTest(function=function):
                with mock.patch.object(evaluation, function, return_value=expected) as call:
                    response = mcp._call_tool("folovo_evaluation_" + function, arguments)
                    self.assertFalse(response.get("isError", False))
                    self.assertEqual(expected, json.loads(response["content"][0]["text"]))
                    call.assert_called_once()

    def test_skill_forbids_producer_self_certification(self) -> None:
        text = (Path(__file__).resolve().parents[1] / "skills" / "folovo" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("不得把生产 Agent 自己的评审当作独立验收", text)
        self.assertIn("pending_human_review", text)
        self.assertIn("folovo_evaluation_prepare", text)


if __name__ == "__main__":
    unittest.main()
