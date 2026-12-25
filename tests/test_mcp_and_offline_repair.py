"""F-MCP-02 schema/runtime alignment and Folovo offline source doctor tests."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from folovo import cli, intake, mcp, projects

SCHEMA = "resovo.scientific-fact-pack/1"


class FolovoMcpValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        p = projects.create_project("测试文章主题", project_id="proj_mcp", intent="polish", seed_type="article")
        intake.apply_defaults("proj_mcp")
        intake.confirm_task("proj_mcp")

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        self.tmp.cleanup()

    def _rpc(self, tool, args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            mcp._handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": tool, "arguments": args}})
        raw = buf.getvalue().strip().splitlines()[-1]
        return json.loads(raw)

    def test_three_tools_declare_project_and_validate_type_and_presence(self):
        by_name = {t["name"]: t for t in mcp.TOOLS}
        for name in ("folovo_status", "folovo_export", "folovo_context"):
            sch = by_name[name]["inputSchema"]
            self.assertTrue(sch.get("allOf"), (name, sch))
            self.assertEqual("string", (sch.get("properties") or {}).get("project", {}).get("type"))
            resp = self._rpc(name, {})
            self.assertEqual(-32602, resp.get("error", {}).get("code"), (name, resp))
            self.assertEqual("arguments.project", resp["error"]["data"]["field"])

            resp2 = self._rpc(name, {"project": 123})
            self.assertEqual(-32602, resp2.get("error", {}).get("code"), (name, resp2))
            self.assertEqual("string", resp2["error"]["data"].get("expected"))

        # Context branch requirements and unknown action enum.
        r_branch = self._rpc("folovo_context", {"project": "proj_mcp", "action": "import_askovo_reasoning"})
        self.assertEqual(-32602, r_branch.get("error", {}).get("code"))
        self.assertEqual("arguments.askovo_reasoning", r_branch["error"]["data"]["field"])

        r_enum = self._rpc("folovo_status", {"project": "proj_mcp", "action": "bogus_action"})
        self.assertEqual(-32602, r_enum.get("error", {}).get("code"))
        self.assertIn("status", r_enum["error"]["data"].get("allowed", []))

    def test_other_branch_params_and_valid_minimal_positive(self):
        # folovo_research branch requirements
        r_no_p = self._rpc("folovo_research", {})
        self.assertEqual(-32602, r_no_p.get("error", {}).get("code"))
        self.assertEqual("arguments.project", r_no_p["error"]["data"]["field"])

        # Minimal positive inputs that do not require network or model calls
        r_sources = self._rpc("folovo_research", {"action": "sources"})
        self.assertIn("result", r_sources)
        self.assertFalse(r_sources["result"].get("isError"), r_sources)

        r_platforms = self._rpc("folovo_platforms", {})
        self.assertFalse(r_platforms["result"].get("isError"))

        r_st = self._rpc("folovo_status", {"project": "proj_mcp"})
        self.assertFalse(r_st["result"].get("isError"), r_st)

        # Business rejection (nonexistent project) must not leak bare KeyError/TypeError text.
        r_missing = self._rpc("folovo_status", {"project": "nonexistent_project_zzz"})
        raw = json.dumps(r_missing, ensure_ascii=False)
        self.assertNotIn("KeyError:", raw)
        self.assertNotIn("TypeError:", raw)
        self.assertTrue(r_missing.get("result", {}).get("isError") or r_missing.get("error", {}).get("code") == -32602)

        # Draft answer missing branch fields
        r_ans = self._rpc("folovo_draft", {"project": "proj_mcp", "action": "answer"})
        self.assertEqual(-32602, r_ans.get("error", {}).get("code"))

        # Project watch unknown watch_action is rejected by schema enum
        r_watch = self._rpc("folovo_project", {"action": "watch", "project": "proj_mcp", "watch_action": "bad"})
        self.assertEqual(-32602, r_watch.get("error", {}).get("code"))


class FolovoOfflineDoctorTest(unittest.TestCase):
    def test_offline_doctor_makes_zero_network_calls(self):
        with mock.patch("folovo.cli.fetch_all", side_effect=AssertionError("network fetch forbidden in offline mode")):
            out = io.StringIO()
            with redirect_stdout(out):
                rc = cli.main(["signal", "doctor", "--offline", "--sources", "radar,aihot,rss"])
            self.assertEqual(0, rc)
            self.assertIn("离线模式", out.getvalue())
            self.assertIn("零网络请求", out.getvalue())

    def test_folovo_offline_env_also_routes_offline(self):
        with mock.patch.dict(os.environ, {"FOLOVO_OFFLINE": "1"}), \
             mock.patch("folovo.cli.fetch_all", side_effect=AssertionError("network forbidden")):
            out = io.StringIO()
            with redirect_stdout(out):
                rc = cli.main(["signal", "doctor", "--sources", "radar"])
            self.assertEqual(0, rc)


if __name__ == "__main__":
    unittest.main()
