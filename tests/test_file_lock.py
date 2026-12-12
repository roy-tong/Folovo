"""The deck publication lock must not depend on Unix-only fcntl."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from folovo.file_lock import FileLock


class FileLockTest(unittest.TestCase):
    def test_lock_file_is_created_and_released(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "publish.lock"
            with FileLock(path) as lock:
                self.assertTrue(path.is_file())
                self.assertIsNotNone(lock._stream)
            self.assertIsNone(lock._stream)
            with FileLock(path):
                pass

    def test_second_process_cannot_take_a_held_lock(self):
        import subprocess
        import sys
        import time

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "publish.lock"
            script = (
                "import sys\n"
                "from pathlib import Path\n"
                "from folovo.file_lock import FileLock\n"
                "print('ready', flush=True)\n"
                "with FileLock(Path(sys.argv[1])):\n"
                "    print('acquired', flush=True)\n"
            )
            with FileLock(path):
                first = subprocess.Popen([sys.executable, "-c", script, str(path)],
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         text=True)
                time.sleep(0.5)
                self.assertIsNone(first.poll(), "second lock acquired while held")
                first.terminate()
                first.communicate(timeout=5)
            second = subprocess.run([sys.executable, "-c", script, str(path)],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(0, second.returncode, second.stderr)
            self.assertIn("acquired", second.stdout)


if __name__ == "__main__":
    unittest.main()
