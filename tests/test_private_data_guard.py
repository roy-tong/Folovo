"""The private-data guard flags account workspaces and secrets without printing values."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("_private_data_guard",
                                                  str(ROOT / "scripts" / "check_private_data.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PrivateDataGuardTest(unittest.TestCase):
    def setUp(self):
        self.mod = _load()
        self.tmp = tempfile.TemporaryDirectory(prefix="folovo-guard-")
        self.root = Path(self.tmp.name)
        self._git("init", "-q")
        self._git("config", "user.email", "guard@example.com")
        self._git("config", "user.name", "guard")

    def tearDown(self):
        self.tmp.cleanup()

    def _git(self, *args):
        done = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=str(self.root),
                              text=True, capture_output=True)
        self.assertEqual(0, done.returncode, done.stderr)
        return done.stdout

    def _write(self, relative, text="x"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_account_workspace_and_weekly_packs_are_forbidden_paths(self):
        self._write("某公众号/week-2026-W52/draft.md")
        self._write("notes.md")
        self._git("add", "-A")
        report = self.mod.check("tracked", self.root)
        self.assertEqual("FAIL", report["status"])
        self.assertEqual([{"kind": "forbidden_path", "rule": "account_workspace",
                           "path": "某公众号/week-2026-W52/draft.md"}], report["findings"])

    def test_secret_values_are_reported_by_rule_and_path_only(self):
        self._write("folovo/sample.py", 'API_KEY = "sk-' + "a" * 30 + '"\n')
        self._git("add", "-A")
        report = self.mod.check("tracked", self.root)
        rules = {row["rule"] for row in report["findings"]}
        # The same line is both an assigned secret and a vendor key shape.
        self.assertEqual({"openai_style_key", "assigned_secret"}, rules)
        self.assertEqual({"folovo/sample.py"}, {row["path"] for row in report["findings"]})
        self.assertNotIn("sk-", json.dumps(report))

    def test_clean_tree_passes_and_env_example_is_allowed(self):
        self._write(".env.example", "FOLOVO_FONT=\n")
        self._write("folovo/cli.py", "TOKEN = ''\n")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "init")
        self.assertEqual("PASS", self.mod.check("tracked", self.root)["status"])
        self.assertEqual("PASS", self.mod.check("history", self.root)["status"])

    def test_staged_mode_sees_only_the_index(self):
        self._write("ok.md")
        self._git("add", "ok.md")
        self._git("commit", "-q", "-m", "init")
        self._write("config/feeds.local.json", "{}")
        self.assertEqual("PASS", self.mod.check("tracked", self.root)["status"])
        self._git("add", "config/feeds.local.json")
        report = self.mod.check("staged", self.root)
        self.assertEqual("FAIL", report["status"])
        self.assertEqual("local_feeds", report["findings"][0]["rule"])

    def test_history_mode_reports_removed_files(self):
        self._write("某公众号/data/raw.json", "{}")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "add workspace")
        self._git("rm", "-rq", "某公众号")
        self._git("commit", "-q", "-m", "remove workspace")
        self.assertEqual("PASS", self.mod.check("tracked", self.root)["status"])
        report = self.mod.check("history", self.root)
        self.assertEqual("FAIL", report["status"])
        self.assertEqual("某公众号/data/raw.json", report["findings"][0]["path"])

    def test_current_folovo_tree_is_clean(self):
        report = self.mod.check("tracked", ROOT)
        self.assertEqual("PASS", report["status"], report["findings"])


if __name__ == "__main__":
    unittest.main()
