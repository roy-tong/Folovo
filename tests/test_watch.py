from __future__ import annotations

import json
import os
import tempfile
import unittest

from folovo import mcp, projects, watch


class WatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        self.project = projects.create_project("一个待监控的内容项目", seed_type="idea")
        self.pid = self.project["id"]

    def tearDown(self):
        if self.old is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old

    def test_new_watch_is_due_and_run_reschedules(self):
        watch.create(self.pid, interval_hours=24, by="owner", now="2026-12-01T00:00:00+00:00")
        due = watch.status(now="2026-12-02T00:00:00+00:00")["watches"]
        self.assertTrue(due[0]["due"])
        runs = watch.run(now="2026-12-02T00:00:00+00:00")
        self.assertEqual(1, len(runs))
        self.assertEqual("intake", runs[0]["step"]["stage"])
        later = watch.status(now="2026-12-02T01:00:00+00:00")["watches"]
        self.assertFalse(later[0]["due"])

    def test_pause_stops_runs(self):
        watch.create(self.pid, interval_hours=1, by="owner", now="2026-12-01T00:00:00+00:00")
        watch.pause(self.pid)
        self.assertEqual([], watch.run(now="2026-12-02T00:00:00+00:00"))
        watch.pause(self.pid, paused=False)
        self.assertEqual(1, len(watch.run(now="2026-12-02T02:00:00+00:00")))

    def test_watch_requires_an_owner(self):
        with self.assertRaises(ValueError):
            watch.create(self.pid, interval_hours=24, by="")

    def test_mcp_exposes_the_same_watch_state(self):
        created = json.loads(mcp._call_tool("folovo_project", { "action": "watch",
            "watch_action": "create", "project": self.pid, "interval_hours": 1,
            "by": "owner", "now": "2026-12-01T00:00:00+00:00"})["content"][0]["text"])
        self.assertEqual("active", created["status"])
        status = json.loads(mcp._call_tool("folovo_project", { "action": "watch",
            "watch_action": "status", "now": "2026-12-02T00:00:00+00:00"})["content"][0]["text"])
        self.assertTrue(status["watches"][0]["due"])
        ran = json.loads(mcp._call_tool("folovo_project", { "action": "watch",
            "watch_action": "run", "project": self.pid,
            "now": "2026-12-02T00:00:00+00:00"})["content"][0]["text"])
        self.assertEqual(1, len(ran["runs"]))


if __name__ == "__main__":
    unittest.main()
