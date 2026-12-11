from __future__ import annotations

import unittest
from pathlib import Path

from folovo import mcp


ROOT = Path(__file__).resolve().parents[1]
SCENARIO_IDS = ("direct-polish", "open-host-collaboration", "creative-deck-delivery")
SURFACES = (
    ROOT / "README.md",
    ROOT / "README.zh-CN.md",
    ROOT / "skills" / "folovo" / "SKILL.md",
    ROOT / "llms.txt",
    ROOT / "docs" / "feature-status.md",
    ROOT / "docs" / "quickstart.md",
)
STATUS_SURFACES = (
    ROOT / "README.md",
    ROOT / "README.zh-CN.md",
    ROOT / "skills" / "folovo" / "SKILL.md",
    ROOT / "docs" / "quickstart.md",
)


class CapabilityDeclarationTest(unittest.TestCase):
    def test_local_surfaces_share_scenario_ids_and_current_commands(self) -> None:
        for path in SURFACES:
            text = path.read_text(encoding="utf-8")
            for scenario_id in SCENARIO_IDS:
                with self.subTest(surface=path.name, scenario=scenario_id):
                    self.assertIn(scenario_id, text)
            for marker in ("--intent polish", "--tier creative", "pending_visual_qa"):
                with self.subTest(surface=path.name, marker=marker):
                    self.assertIn(marker, text)

    def test_direct_polish_mcp_flow_includes_task_confirmation_everywhere(self) -> None:
        flow = ("folovo_start", "folovo_draft", "folovo_apply", "folovo_next")
        for path in SURFACES:
            text = path.read_text(encoding="utf-8")
            for name in flow:
                with self.subTest(surface=path.name, tool=name):
                    self.assertIn(name, text)
        for name in flow:
            self.assertIn(name, mcp.SERVER_INSTRUCTIONS)
        self.assertIn(
            "direct-polish uses folovo_start with intent=polish, then folovo_draft action=confirm_task, folovo_apply and folovo_next",
            mcp.SERVER_INSTRUCTIONS,
        )

    def test_preview_and_delivery_boundaries_are_consistent(self) -> None:
        for path in STATUS_SURFACES:
            text = path.read_text(encoding="utf-8")
            with self.subTest(surface=path.name, boundary="early preview"):
                self.assertIn("early preview", text)
            with self.subTest(surface=path.name, boundary="L2/L3"):
                self.assertIn("L2/L3", text)
                self.assertTrue("not passed" in text or "未通过" in text)
            with self.subTest(surface=path.name, boundary="not delegated"):
                self.assertTrue("not a delegated service" in text or "不是委托服务" in text)

    def test_mcp_tool_catalog_and_deck_renderers(self) -> None:
        self.assertEqual(12, len(mcp.TOOLS))
        for name in ("folovo_project", "folovo_research", "folovo_draft", "folovo_review",
                     "folovo_export", "folovo_status", "folovo_editorial_memory"):
            self.assertIn(name, {tool["name"] for tool in mcp.TOOLS})
        for scenario_id in SCENARIO_IDS:
            self.assertIn(scenario_id, mcp.SERVER_INSTRUCTIONS)
        for name in ("folovo_evaluation_prepare", "folovo_evaluation_submit", "folovo_evaluation_reveal",
                     "folovo_evaluation_adopt", "folovo_evaluation_report"):
            self.assertNotIn(name, {tool["name"] for tool in mcp.TOOLS})
        self.assertIn("CLI-only", mcp.SERVER_INSTRUCTIONS)
        deck = next(tool for tool in mcp.TOOLS if tool["name"] == "folovo_export")
        description = deck["description"].lower()
        for marker in ("editions", "pptx", "creative", "pending_visual_qa", "deck-review"):
            self.assertIn(marker, description)
        self.assertNotIn("folovo_prompt", {tool["name"] for tool in mcp.TOOLS})

    def test_every_next_tool_is_exposed_by_tools_list(self) -> None:
        import re
        from folovo import agent

        source = Path(agent.__file__).read_text(encoding="utf-8")
        declared = set(re.findall(r'"(?:optional_)?next_tool": "([^"]+)"', source))
        self.assertTrue(declared, "agent.py 没有声明任何 next_tool")
        exposed = {tool["name"] for tool in mcp.TOOLS}
        self.assertLessEqual(declared, exposed,
                             "agent.py 声明了 tools/list 未暴露的工具：%r" % sorted(declared - exposed))

    def test_folovo_evaluation_cli_is_a_deprecation_hint(self) -> None:
        from folovo import cli

        self.assertEqual(2, cli.main(["evaluation"]))

    def test_feature_status_separates_cli_and_mcp_entrypoints(self) -> None:
        text = (ROOT / "docs" / "feature-status.md").read_text(encoding="utf-8")
        self.assertNotIn("CLI/MCP `context` / `prompt`", text)
        self.assertIn("MCP `folovo_context` / `folovo_apply` / `folovo_next`", text)
        self.assertIn("MCP `folovo_start` / `folovo_draft` / `folovo_apply` / `folovo_next`", text)


if __name__ == "__main__":
    unittest.main()
