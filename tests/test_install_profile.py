from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from folovo import mcp, profile

ROOT = Path(__file__).resolve().parents[1]


class ProfileTest(unittest.TestCase):
    def test_detection_is_one_of_three_profiles(self):
        doc = profile.detect()
        self.assertIn(doc["profile"], profile.PROFILES)
        for key in ("shared_review", "shared_renderer", "my_taste_home", "missing", "boundary"):
            self.assertIn(key, doc)

    def test_declarative_assets_activate_creative_profile(self):
        home = ROOT / "my-taste"
        def load(name):
            return {"available": True, "home": str(home), "executables": []}

        with mock.patch.object(profile.knowledge, "load_voice_module", side_effect=load), \
                mock.patch.object(profile.knowledge, "shared_deck", return_value=object()), \
                mock.patch.object(profile.knowledge, "_load", return_value=object()):
            detected = profile.detect()
        self.assertEqual("creative", detected["profile"])
        self.assertEqual(str(home), detected["my_taste_home"])
        self.assertEqual([], detected["missing"])

    def test_requirement_compares_by_rank(self):
        doc = {"profile": "professional"}
        self.assertTrue(profile.meets("core", doc))
        self.assertTrue(profile.meets("professional", doc))
        self.assertFalse(profile.meets("creative", doc))

    def test_unknown_requirement_is_rejected(self):
        with self.assertRaises(ValueError):
            profile.meets("enterprise", {"profile": "core"})
        with self.assertRaises(ValueError):
            profile.command("enterprise")

    def test_each_profile_names_its_own_extra(self):
        self.assertNotIn("[", " ".join(profile.command("core")))
        self.assertIn('folovo[professional]', profile.command("professional"))
        self.assertIn('folovo[creative]', profile.command("creative"))

    def test_missing_shared_review_explains_the_install(self):
        doc = profile.detect()
        if doc["shared_review"]:
            self.skipTest("shared reviewer is installed in this environment")
        installs = " ".join(item["install"] for item in doc["missing"])
        self.assertIn("folovo[professional]", installs)


class PackagingTest(unittest.TestCase):
    def test_pyproject_declares_professional_and_creative_extras(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("professional = [", text)
        self.assertIn("creative = [", text)
        # `normalize_task_status_and_evidence` and `delegated_state_for_task_status`
        # first appear in ovo-lab 1.1.1; the declared floor must not go below it.
        import re

        floors = [tuple(int(part) for part in match)
                  for match in re.findall(r"ovo-lab>=(\d+)\.(\d+)\.(\d+)", text)]
        self.assertTrue(floors)
        self.assertGreaterEqual(min(floors), (1, 1, 1))

    def test_profile_command_is_in_the_cli(self):
        text = (ROOT / "folovo" / "cli.py").read_text(encoding="utf-8")
        self.assertIn('"profile"', text)
        self.assertIn("cmd_profile", text)

    def test_mcp_profile_reports_the_requirement(self):
        payload = json.loads(mcp._call_tool(
            "folovo_project", {"action": "profile", "require": "core"})["content"][0]["text"])
        self.assertTrue(payload["meets_required"])
        self.assertEqual("core", payload["required"])


if __name__ == "__main__":
    unittest.main()
