from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from folovo import agent, generate, host_context, intake, mcp, projects, review


class HostOpenWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.project = projects.create_project(
            "一篇需要润色的现有文章", seed_type="article", intent="polish",
            platform="wechat", audience="技术读者")
        self.pid = self.project["id"]
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old
        self.tmp.cleanup()

    def test_host_draft_goes_directly_to_review_without_research_topics_or_outline(self):
        result = generate.apply_response(self.pid, "draft", {
            "markdown": "# 原有标题\n\n这是宿主根据现有文章完成的润色稿，不新增事实。",
            "claim_ledger": [],
        }, provenance={"host": "kimi", "session": "real-task"})
        self.assertEqual("draft_ready", result["status"])
        step = agent.next_step(self.pid)
        self.assertEqual("review", step["stage"])
        self.assertEqual("folovo_review", step["next_tool"])
        self.assertEqual([], projects.read_jsonl(self.pid, "items.jsonl"))
        self.assertEqual([], projects.read_json(self.pid, "topics.json", []))
        project = projects.load_project(self.pid)
        self.assertEqual(["research", "topics", "outline"], project["open_path"]["skipped_stages"])

    def test_short_polish_draft_does_not_inherit_research_and_article_length_gates(self):
        generate.apply_response(self.pid, "draft", {"markdown": "# 短稿\n\n只润色已有原文，不新增事实。"})
        result = review.review_draft(self.pid, "D1")
        self.assertEqual("PASS", result["verdict"], result["issues"])
        self.assertEqual("not_applicable_polish", result["checks"]["research_gate"])
        self.assertNotIn("独立来源", json.dumps(result["issues"], ensure_ascii=False))

    def test_polish_number_change_against_original_fails(self):
        project = projects.load_project(self.pid)
        project["seed"]["text"] = "原文包含 3 个模块。"
        projects.save_project(project)
        generate.apply_response(self.pid, "draft", {"markdown": "润色后包含 4 个模块。"})
        result = review.review_draft(self.pid, "D1")
        self.assertEqual("FAIL", result["verdict"])
        self.assertIn("4", json.dumps(result["number_examples"], ensure_ascii=False))

    def test_empty_host_draft_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "markdown"):
            generate.apply_response(self.pid, "draft", {"markdown": ""})

    def test_host_context_rejects_unregistered_nested_fields(self):
        for payload in (
            {"constraints": {"api_key": "secret"}},
            {"product": {"name": "X", "credentials": {"token": "secret"}}},
            {"source": {"host": "kimi", "history": ["private"]}},
        ):
            with self.assertRaisesRegex(ValueError, "unsupported"):
                host_context.normalize(payload)

    def test_audience_change_invalidates_only_affected_downstream_outputs(self):
        generate.apply_response(self.pid, "draft", {"markdown": "# T\n\n原文"})
        review.review_draft(self.pid, "D1")
        project = host_context.apply_to_project(self.pid, {"audience": "投资人"})
        draft = projects.read_json(self.pid, "drafts/D1.json", {})
        verdict = projects.read_json(self.pid, "reviews/R1.json", {})
        self.assertEqual("invalidated", draft["status"])
        self.assertEqual("invalidated", verdict["status"])
        self.assertEqual("host_context_changed", draft["invalidated_reason"])
        self.assertEqual("投资人", project["audience"])
        affected = project["invalidations"][-1]["affected"]
        self.assertIn("drafts/D1.json", affected)
        self.assertIn("reviews/R1.json", affected)
        self.assertIn("drafts/D1-wechat.json", affected)
        self.assertEqual("draft", agent.next_step(self.pid)["stage"])

    def test_platform_change_preserves_topic_and_outline_but_invalidates_draft(self):
        projects.write_json(self.pid, "topics.json", [{"id": "T1", "status": "proposed"}])
        projects.write_json(self.pid, "outlines/O1.json", {"id": "O1", "status": "confirmed"})
        generate.apply_response(self.pid, "draft", {"markdown": "# T\n\n原文"})
        project = host_context.apply_to_project(self.pid, {"primary_platform": "xiaohongshu"})
        self.assertEqual("invalidated", projects.read_json(self.pid, "drafts/D1.json", {})["status"])
        self.assertEqual("confirmed", projects.read_json(self.pid, "outlines/O1.json", {})["status"])
        self.assertEqual([{"id": "T1", "status": "proposed"}],
                         projects.read_json(self.pid, "topics.json", []))
        self.assertNotIn("topics.json", project["invalidations"][-1]["affected"])

    def test_mcp_exposes_the_same_host_context_and_semantic_submission(self):
        names = {tool["name"] for tool in mcp.TOOLS}
        self.assertIn("folovo_context", names)
        self.assertIn("folovo_apply", names)
        applied = mcp._call_tool("folovo_context", {
            "project": self.pid, "context": {"audience": "开发者",
                                             "source": {"host": "mcp-host"}}})
        self.assertFalse(applied["isError"])
        submitted = mcp._call_tool("folovo_apply", {
            "project": self.pid, "stage": "draft",
            "response": {"markdown": "# MCP\n\n宿主成稿"},
            "provenance": {"host": "mcp-host"},
        })
        self.assertFalse(submitted["isError"])
        self.assertEqual("review", agent.next_step(self.pid)["stage"])


if __name__ == "__main__":
    unittest.main()
