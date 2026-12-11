"""Tests for standalone Folovo deck audit/diff across CLI and MCP surfaces."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from folovo import deck_workbench, mcp


def _write_pptx(path: Path, slides: list[tuple[str, str]]) -> None:
    with zipfile.ZipFile(str(path), "w") as zf:
        pres_ids = []
        rels = []
        for idx, (title, body) in enumerate(slides, start=1):
            pres_ids.append(f'<p:sldId id="{255 + idx}" r:id="rId{idx}"/>')
            rels.append(
                f'<Relationship Id="rId{idx}" '
                f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
                f'Target="slides/slide{idx}.xml"/>'
            )
            xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
       xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
  <p:cSld><p:spTree>
    <p:sp><p:nvSpPr><p:cNvPr id="2" name="T"/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
      <p:txBody><a:p><a:r><a:rPr sz="2400"/><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp>
    <p:sp><p:nvSpPr><p:cNvPr id="3" name="B"/><p:nvPr/></p:nvSpPr>
      <p:txBody><a:p><a:r><a:rPr sz="1300"/><a:t>{body}</a:t></a:r></a:p></p:txBody></p:sp>
    <p:pic/>
  </p:spTree></p:cSld>
</p:sld>"""
            zf.writestr(f"ppt/slides/slide{idx}.xml", xml.encode("utf-8"))
        zf.writestr(
            "ppt/presentation.xml",
            f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<p:sldIdLst>{"".join(pres_ids)}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/></p:presentation>',
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(rels)}</Relationships>',
        )


class DeckWorkbenchTests(unittest.TestCase):
    def test_audit_and_diff_pptx_via_api_cli_and_mcp(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_file = Path(tmp) / "old.pptx"
            new_file = Path(tmp) / "new.pptx"
            redline_file = Path(tmp) / "redline.json"
            redline_file.write_text(json.dumps({"banned": ["ximea", "bom"]}), encoding="utf-8")

            _write_pptx(old_file, [
                ("对外产品介绍", "面向影视与具身客户"),
                ("光学采集性能", "采用 XIMEA 相机，BOM 成本保密"),
            ])
            _write_pptx(new_file, [
                ("对外产品介绍", "面向影视与具身客户"),
                ("章节 性能实测", ""),
                ("光学采集性能", "实拍 0 丢帧，支持同场盲测对比"),
            ])

            # 1. Python API
            old_audit = deck_workbench.audit_deck_file(str(old_file), redline_path=str(redline_file))
            self.assertFalse(old_audit["ok"])
            self.assertEqual("FAIL", old_audit["verdict"])
            self.assertEqual(2, old_audit["redline_checked"])

            new_audit = deck_workbench.audit_deck_file(str(new_file), redline_path=str(redline_file))
            self.assertTrue(new_audit["ok"], new_audit["review"]["findings"])

            # 2. CLI
            proc = subprocess.run(
                [sys.executable, "-m", "folovo.cli", "delivery", "diff", str(old_file), str(new_file), "--json"],
                capture_output=True, text=True, check=True,
            )
            diff_payload = json.loads(proc.stdout)
            self.assertEqual(2, diff_payload["pages"]["counts"]["pages_before"])
            self.assertEqual(3, diff_payload["pages"]["counts"]["pages_after"])

            # 3. MCP (stays within 12 tools)
            self.assertEqual(12, len(mcp.TOOLS))
            res = mcp._call_tool("folovo_status", {
                "action": "delivery",
                "delivery_action": "audit",
                "file": str(new_file),
                "redline": str(redline_file),
            })
            self.assertFalse(res.get("isError"))
            parsed = json.loads(res["content"][0]["text"])
            self.assertTrue(parsed["ok"])
            self.assertEqual(3, parsed["slide_count"])


if __name__ == "__main__":
    unittest.main()
