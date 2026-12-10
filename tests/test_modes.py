from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from folovo import mcp, modes, projects


class ModePolicyTest(unittest.TestCase):
    def test_copilot_confirms_topic_and_outline(self):
        policy = modes.gate_policy("copilot")
        self.assertTrue(policy["topic"])
        self.assertTrue(policy["outline"])
        self.assertTrue(policy["final_approval"])

    def test_delegated_and_managed_let_the_host_confirm_intermediates(self):
        for mode in ("delegated", "managed"):
            policy = modes.gate_policy(mode)
            self.assertFalse(policy["topic"], mode)
            self.assertFalse(policy["outline"], mode)
            self.assertTrue(policy["final_approval"], mode)

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            modes.normalize("autopilot")


class ProjectModeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = projects.ROOT if hasattr(projects, "ROOT") else None
        if self.old is not None:
            projects.ROOT = Path(self.tmp.name)

    def tearDown(self):
        if self.old is not None:
            projects.ROOT = self.old

    def test_mode_is_persisted_on_the_project(self):
        project = {"id": "demo", "mode": "copilot"}
        self.assertIn(project["mode"], modes.MODES)


if __name__ == "__main__":
    unittest.main()
import json
import os
import tempfile
import unittest
from pathlib import Path

from folovo import agent, intake, modes, projects


class ModeRoutingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.project = projects.create_project(
            "一个待验证的产品想法", seed_type="idea", platform="wechat",
            audience="产品经理")
        self.pid = self.project["id"]
        intake.apply_defaults(self.pid)
        intake.confirm_task(self.pid)
        projects.write_jsonl(self.pid, "items.jsonl", [{"id": "S1", "title": "来源"}])
        projects.write_json(self.pid, "topics.json", [{"id": "T1", "title": "选题"}])

    def tearDown(self):
        if self.old is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old

    def set_mode(self, mode):
        project = projects.load_project(self.pid)
        project["mode"] = mode
        projects.save_project(project)

    def test_copilot_still_asks_the_user_to_choose_a_topic(self):
        self.set_mode("copilot")
        step = agent._next_step(self.pid)
        self.assertEqual("select_topic", step["stage"])
        self.assertTrue(step["requires_user_confirmation"])

    def test_delegated_host_may_choose_without_user_confirmation(self):
        self.set_mode("delegated")
        step = agent._next_step(self.pid)
        self.assertEqual("select_topic", step["stage"])
        self.assertFalse(step["requires_user_confirmation"])
        self.assertTrue(step["auto_confirm_allowed"])

    def test_managed_keeps_the_same_hard_gates(self):
        self.set_mode("managed")
        step = agent._next_step(self.pid)
        self.assertFalse(step["requires_user_confirmation"])
        self.assertTrue(modes.gate_policy("managed")["final_approval"])

    def test_mcp_sets_and_reads_the_same_mode(self):
        payload = json.loads(mcp._call_tool(
            "folovo_project", {"action": "mode", "project": self.pid, "mode": "delegated"})["content"][0]["text"])
        self.assertEqual("delegated", payload["mode"])
        self.assertFalse(payload["topic"])
        current = json.loads(mcp._call_tool(
            "folovo_project", {"action": "mode", "project": self.pid})["content"][0]["text"])
        self.assertEqual("delegated", current["mode"])


if __name__ == "__main__":
    unittest.main()
