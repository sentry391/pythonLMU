"""Bounded, event-driven replay diagnostics (JSON Lines, no extra worker)."""
import json
import logging
import os
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)


class ReplayDiagnostics:
    def __init__(self, path=None, max_bytes=32 * 1024 * 1024, backups=24):
        self.path = Path(path) if path is not None else Path("logs") / (
            f"replay_diagnostics_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.jsonl")
        self.max_bytes = max(1024, int(max_bytes))
        self.backups = max(1, min(64, int(backups)))
        self._lock = threading.Lock()
        self._failed = False

    def record(self, action, **fields):
        """Diagnostics must never interrupt broadcasting."""
        try:
            row = json.dumps({"timestamp": time.time(), "action": action, **fields},
                             ensure_ascii=False, default=str) + "\n"
            data = row.encode("utf-8")
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size + len(data) > self.max_bytes:
                    for i in range(self.backups-1, 0, -1):
                        previous = self.path.with_suffix(f".jsonl.{i}")
                        if previous.exists():
                            previous.replace(self.path.with_suffix(f".jsonl.{i+1}"))
                    self.path.replace(self.path.with_suffix(".jsonl.1"))
                with self.path.open("ab") as stream:
                    stream.write(data)
                self._failed = False
        except Exception:
            if not self._failed:
                logger.warning("Replay diagnostics unavailable", exc_info=True)
                self._failed = True


_default = None
_default_lock = threading.Lock()


def shared_diagnostics():
    global _default
    with _default_lock:
        if _default is None:
            _default = ReplayDiagnostics()
        return _default
