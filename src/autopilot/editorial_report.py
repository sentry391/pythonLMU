"""Bounded asynchronous writer for anonymous editorial summaries."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from queue import Empty, Full, Queue
import tempfile
import threading
import uuid


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class EditorialReportWriter:
    def __init__(self, directory="reports/editorial"):
        self.directory = Path(directory)
        self._queue = Queue(maxsize=16)
        self._stop = threading.Event()
        self._thread = None
        self.dropped = 0
        self.error = ""

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="EditorialReports", daemon=True)
            self._thread.start()

    def submit(self, report):
        if self._thread is None or self._stop.is_set():
            return False
        try:
            self._queue.put_nowait(report)
            return True
        except Full:
            self.dropped += 1
            return False

    def _run(self):
        while not self._stop.is_set() or not self._queue.empty():
            try:
                report = self._queue.get(timeout=0.1)
            except Empty:
                continue
            try:
                self._save(report)
                self.error = ""
            except (OSError, ValueError, TypeError, KeyError) as exc:
                self.error = str(exc)

    def _save(self, report):
        ident = uuid.UUID(hex=report["session_id"]).hex
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / ("editorial_" + ident + ".json")
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory,
                                             suffix=".tmp", delete=False) as handle:
                temp = handle.name
                json.dump(report, handle, ensure_ascii=False, allow_nan=False, indent=2)
            os.replace(temp, path)
            temp = None
        finally:
            if temp is not None:
                try:
                    os.unlink(temp)
                except OSError:
                    pass

    def close(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            return not self._thread.is_alive()
        return True
