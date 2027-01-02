"""Process-wide broadcast diagnostics and optional rotating standalone writers."""
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)


def program_log_directory():
    """Use the installation, even when a shortcut starts in a different directory."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "logs"
    return Path(__file__).resolve().parents[2] / "logs"


def session_path():
    name = f"PythonLMU_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.jsonl"
    return program_log_directory() / name


class ReplayDiagnostics:
    def __init__(self, path=None, max_bytes=32 * 1024 * 1024, backups=24):
        self.path = Path(path) if path is not None else Path("logs") / (
            f"replay_diagnostics_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.jsonl")
        self.max_bytes = None if max_bytes is None else max(1024, int(max_bytes))
        self.backups = max(1, min(64, int(backups)))
        self._lock = threading.Lock()
        self._failed = False
        self.report = (0, None, None)

    def record(self, action, **fields):
        """Diagnostics must never interrupt broadcasting."""
        try:
            with self._lock:
                stamp = time.time()
                row = json.dumps({"timestamp": stamp, "action": action, **fields},
                                 ensure_ascii=False, default=str) + "\n"
                data = row.encode("utf-8")
                if not self.report[0] or self._failed or self.max_bytes is not None:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                if (self.max_bytes is not None and self.path.exists()
                        and self.path.stat().st_size + len(data) > self.max_bytes):
                    for i in range(self.backups-1, 0, -1):
                        previous = self.path.with_suffix(f".jsonl.{i}")
                        if previous.exists():
                            previous.replace(self.path.with_suffix(f".jsonl.{i+1}"))
                    self.path.replace(self.path.with_suffix(".jsonl.1"))
                with self.path.open("ab") as stream:
                    stream.write(data)
                self._failed = False
                self.report = (self.report[0] + 1, stamp, None)
                return True
        except Exception as exc:
            with self._lock:
                warn = not self._failed
                self._failed = True
                self.report = (self.report[0], self.report[1], type(exc).__name__)
            if warn:
                logger.warning("Broadcast diagnostics unavailable", exc_info=True)
            return False


_default = None
_default_lock = threading.Lock()


def shared_diagnostics():
    global _default
    with _default_lock:
        if _default is None:
            # Keep long runs together. A fresh process always starts a new file.
            _default = ReplayDiagnostics(session_path(), max_bytes=None)
        return _default
