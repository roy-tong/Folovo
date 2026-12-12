"""Cross-platform advisory file lock for atomic deck publication."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import IO, Optional

if os.name == "nt":  # pragma: no cover - exercised on Windows CI
    import msvcrt
else:
    import fcntl


class FileLock:
    """Exclusive lock held for the duration of a context manager."""

    def __init__(self, path: str | Path, *, poll_seconds: float = 0.05,
                 timeout_seconds: float = 30.0) -> None:
        self.path = Path(path)
        self.poll_seconds = max(0.01, float(poll_seconds))
        self.timeout_seconds = max(0.1, float(timeout_seconds))
        self._stream: Optional[IO[bytes]] = None

    def __enter__(self) -> "FileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._stream = self.path.open("a+b")
        if os.name == "nt":  # pragma: no cover - exercised on Windows CI
            if self._stream.seek(0, os.SEEK_END) == 0:
                self._stream.write(b"\0")
                self._stream.flush()
            deadline = time.monotonic() + self.timeout_seconds
            while True:
                try:
                    self._stream.seek(0)
                    msvcrt.locking(self._stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        self._stream.close()
                        self._stream = None
                        raise TimeoutError(
                            f"timed out acquiring file lock {self.path} after {self.timeout_seconds}s"
                        ) from exc
                    time.sleep(self.poll_seconds)
        else:
            fcntl.flock(self._stream.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *_exc) -> None:
        if self._stream is None:
            return
        try:
            if os.name == "nt":  # pragma: no cover - exercised on Windows CI
                self._stream.seek(0)
                msvcrt.locking(self._stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self._stream.fileno(), fcntl.LOCK_UN)
        finally:
            self._stream.close()
            self._stream = None


__all__ = ["FileLock"]
