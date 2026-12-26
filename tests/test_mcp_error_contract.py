from __future__ import annotations

import contextlib
import io
import json
import unittest

from folovo import mcp


class McpErrorContractTest(unittest.TestCase):
    def call(self, name, arguments):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            mcp._handle({
                "jsonrpc": "2.0", "id": 9, "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            })
        return json.loads(buf.getvalue().strip().splitlines()[-1])

    def test_editorial_memory_empty_is_valid_and_conditional_required_is_protocol_error(self):
        empty = self.call("folovo_editorial_memory", {})
        self.assertIn("result", empty, empty)
        self.assertFalse(empty["result"].get("isError"), empty)
        rollback = self.call("folovo_editorial_memory", {"action": "rollback"})
        self.assertEqual(-32602, rollback.get("error", {}).get("code"), rollback)
        status = self.call("folovo_status", {})
        self.assertEqual(-32602, status.get("error", {}).get("code"), status)


if __name__ == "__main__":
    unittest.main()
