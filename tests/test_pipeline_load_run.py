from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from folovo import pipeline


class LoadRunRegressionTest(unittest.TestCase):
    def test_load_run_reads_an_existing_run_without_emitting_discovery(self):
        home = tempfile.mkdtemp(prefix="folovo-load-run-")
        os.environ["OVO_TELEMETRY_HOME"] = home
        run = Path(home) / "run-001"
        run.mkdir()
        (run / "run.json").write_text(json.dumps({"query": "test", "counts": {"items": 1}}),
                                     encoding="utf-8")
        (run / "brief.md").write_text("# brief\n", encoding="utf-8")
        (run / "items.jsonl").write_text(json.dumps({"id": "i1", "title": "one"}) + "\n",
                                        encoding="utf-8")
        loaded = pipeline.load_run(str(run))
        self.assertEqual("test", loaded["manifest"]["query"])
        self.assertEqual(1, len(loaded["items"]))
        try:
            from ovo_telemetry import Outbox
            self.assertEqual(0, Outbox(Path(home) / "outbox.db").stats()["pending_events"])
        except ImportError:
            pass


if __name__ == "__main__":
    unittest.main()
