"""Local, atomic shadow-learning reports; no driver names or raw telemetry."""
import json
import os
from pathlib import Path
import tempfile
from datetime import datetime, timezone
import uuid


class SessionReport:
    def __init__(self, directory="reports/adaptive"):
        self.directory = Path(directory)
        self.path = None
        self.started = None
        self.cpu_sum = 0.0
        self.cpu_seconds = 0.0
        self.cpu_peak = None
        self.error = ""

    def begin(self):
        self.path = self.directory / ("adaptive_" + uuid.uuid4().hex + ".json")
        self.started = datetime.now(timezone.utc).isoformat()
        self.cpu_sum = self.cpu_seconds = 0.0
        self.cpu_peak = None
        self.error = ""

    def observe_cpu(self, percent, seconds):
        if self.path is None or percent is None or seconds <= 0:
            return
        self.cpu_sum += percent * seconds
        self.cpu_seconds += seconds
        self.cpu_peak = percent if self.cpu_peak is None else max(self.cpu_peak, percent)

    def save(self, stats, reason):
        if self.path is None or not stats.get("session_id"):
            return False
        temp = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            data = {"schema_version": 1, "started_utc": self.started,
                    "updated_utc": datetime.now(timezone.utc).isoformat(),
                    "reason": reason, "metrics": stats,
                    "cpu": {"unit": "percent_of_one_logical_core",
                            "mean": self.cpu_sum / self.cpu_seconds if self.cpu_seconds else None,
                            "peak_window": self.cpu_peak, "measured_seconds": self.cpu_seconds}}
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory,
                                             suffix=".tmp", delete=False) as handle:
                temp = handle.name
                json.dump(data, handle, ensure_ascii=False, allow_nan=False, indent=2)
                handle.flush()
            os.replace(temp, self.path)
            temp = None
            self.error = ""
            return True
        except (OSError, ValueError, TypeError) as exc:
            self.error = str(exc)
            return False
        finally:
            if temp is not None:
                try:
                    os.unlink(temp)
                except OSError:
                    pass


class CpuGuard:
    """Stop only after sustained pressure; one brief spike is not enough."""
    def __init__(self, threshold=80.0, sustained_seconds=5.0):
        self.threshold = threshold
        self.sustained_seconds = sustained_seconds
        self.high_seconds = 0.0

    def observe(self, percent, seconds):
        if percent is None or seconds <= 0:
            return False
        # A long stalled sampling interval is not evidence of consecutive windows.
        if seconds > 2.5:
            self.high_seconds = 0.0
            return False
        if percent >= self.threshold:
            self.high_seconds += seconds
        else:
            self.high_seconds = 0.0
        return self.high_seconds >= self.sustained_seconds
