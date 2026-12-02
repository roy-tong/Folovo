"""能力使用记录：回退要留痕，记不了也不能把主流程变成失败。"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from folovo import capability_log, knowledge


class CapabilityLogTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        capability_log.reset()

    def tearDown(self) -> None:
        capability_log.reset()
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        self.tmp.cleanup()

    def _rows(self):
        path = capability_log.log_path()
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    @unittest.skipUnless(capability_log.enabled(), "ovo_acceptance not importable in this environment")
    def test_shared_layer_is_recorded(self) -> None:
        result = capability_log.record("demo", status="ok", detail="v1")
        self.assertTrue(result["recorded"], result)
        rows = self._rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["capability"], "demo")
        self.assertEqual(rows[0]["product"], "folovo")
        self.assertEqual(rows[0]["status"], "ok")

    @unittest.skipUnless(capability_log.enabled(), "ovo_acceptance not importable in this environment")
    def test_report_records_the_actual_loaded_shared_module(self) -> None:
        module = capability_log._load()
        body = capability_log.report()
        identity = body["module"]
        self.assertEqual(module.__name__, identity["module"])
        self.assertEqual(str(Path(module.__file__).resolve()), identity["path"])
        self.assertEqual("sha256:" + hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
                         identity["source_sha256"])

    @unittest.skipUnless(capability_log.enabled(), "ovo_acceptance not importable in this environment")
    def test_fallback_keeps_its_reason(self) -> None:
        capability_log.record("demo", status="fallback", fallback="共享层不可用")
        rows = self._rows()
        self.assertEqual(rows[0]["status"], "fallback")
        self.assertEqual(rows[0]["fallback"], "共享层不可用")

    @unittest.skipUnless(capability_log.enabled(), "ovo_acceptance not importable in this environment")
    def test_same_key_is_recorded_once_per_process(self) -> None:
        first = capability_log.record("demo", once_key="k")
        second = capability_log.record("demo", once_key="k")
        self.assertTrue(first["recorded"])
        self.assertFalse(second["recorded"])
        self.assertEqual(second["reason"], "duplicate_in_process")
        self.assertEqual(len(self._rows()), 1)

    @unittest.skipUnless(capability_log.enabled(), "ovo_acceptance not importable in this environment")
    def test_unknown_status_is_refused_and_reported(self) -> None:
        result = capability_log.record("demo", status="maybe")
        self.assertFalse(result["recorded"])
        self.assertIn("record failed", result["reason"])
        self.assertEqual(self._rows(), [])

    def test_missing_shared_layer_is_reported_not_silent(self) -> None:
        original = capability_log._load
        capability_log._load = lambda: None
        try:
            result = capability_log.record("demo")
            body = capability_log.report()
        finally:
            capability_log._load = original
        self.assertFalse(result["recorded"])
        self.assertIn("not importable", result["reason"])
        self.assertFalse(body["enabled"])
        self.assertIn("不可导入", body["reason"])

    @unittest.skipUnless(capability_log.enabled(), "ovo_acceptance not importable in this environment")
    def test_report_summarizes_status_and_problems(self) -> None:
        capability_log.record("a", status="ok")
        capability_log.record("a", status="fallback", fallback="没有渲染器")
        capability_log.record("b", status="failed", fallback="渲染器超时")
        body = capability_log.report()
        summary = body["summary"]
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["by_capability"], {"a": 2, "b": 1})
        self.assertEqual(summary["fallbacks"], 2)
        reasons = [row["fallback"] for row in body["recent_problems"]]
        self.assertIn("没有渲染器", reasons)
        self.assertIn("渲染器超时", reasons)


class KnowledgeUsageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("FOLOVO_HOME")
        os.environ["FOLOVO_HOME"] = self.tmp.name
        capability_log.reset()

    def tearDown(self) -> None:
        capability_log.reset()
        if self.old_home is None:
            os.environ.pop("FOLOVO_HOME", None)
        else:
            os.environ["FOLOVO_HOME"] = self.old_home
        self.tmp.cleanup()

    @unittest.skipUnless(capability_log.enabled(), "ovo_acceptance not importable in this environment")
    def test_overlay_records_which_source_it_used(self) -> None:
        profiles = {"wechat": {"body_max": 0}, "xiaohongshu": {"body_max": 0}}
        report = knowledge.overlay(profiles)
        body = capability_log.report()
        rows = [json.loads(line) for line in
                capability_log.log_path().read_text(encoding="utf-8").splitlines() if line]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["capability"], "platform_knowledge_pack")
        expected = "ok" if report.get("source") == "shared" else "fallback"
        self.assertEqual(rows[0]["status"], expected)
        if expected == "fallback":
            self.assertTrue(rows[0]["fallback"])
        self.assertEqual(body["summary"]["total"], 1)

    @unittest.skipUnless(capability_log.enabled(), "ovo_acceptance not importable in this environment")
    def test_repeated_overlay_does_not_flood_the_log(self) -> None:
        profiles = {"wechat": {"body_max": 0}}
        knowledge.overlay(profiles)
        knowledge.overlay(profiles)
        rows = capability_log.log_path().read_text(encoding="utf-8").splitlines()
        self.assertEqual(len([row for row in rows if row.strip()]), 1)


if __name__ == "__main__":
    unittest.main()
