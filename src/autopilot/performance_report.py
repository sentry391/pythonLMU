"""Local, bounded runtime performance diagnostics (no telemetry or external I/O)."""
from collections import deque
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import sys
import tempfile
import threading
import time
import uuid
from autopilot.hardware_inventory import graphics_inventory, cpu_name


def utc():
    return datetime.now(timezone.utc).isoformat()


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def count(value):
    return value if type(value) is int and value >= 0 else None


def select_lstm(stats):
    if stats is None:
        return None
    device = stats.get("device")
    if not isinstance(device, str) or not (
            device in ("cpu", "cuda", "mps", "xpu") or
            any(device.startswith(p + ":") and device.split(":")[-1].isdigit()
                for p in ("cuda", "xpu"))):
        device = "other"
    return {"device": device,
            **{key: count(stats.get(key)) for key in
               ("inference_count", "inference_errors", "recent_samples")},
            **{key: number(stats.get(key)) for key in
               ("mean_ms", "recent_p50_ms", "recent_p95_ms", "recent_max_ms")}}


def select_adaptive(stats):
    status = stats.get("status")
    if status not in ("disabled", "starting", "observing", "unavailable", "stopped", "overloaded"):
        status = "unknown"
    return {"status": status, "device": "cpu",
            "cpu_percent_one_core": number(stats.get("cpu_percent_one_core")),
            "events_processed": count(stats.get("events_processed")),
            "queue_dropped": count(stats.get("queue_dropped")),
            "report_error": bool(stats.get("report_error"))}


class PerformanceReport:
    """One bounded JSON per app run; checkpoint on a dedicated writer thread."""
    def __init__(self, mode, directory="reports/performance", interval=30.0, sample_interval=1.0):
        self.mode = mode
        self.directory = Path(directory)
        self.path = self.directory / ("performance_" + uuid.uuid4().hex + ".json")
        self.interval = interval
        self.sample_interval = sample_interval
        self.started_utc = utc()
        self.started = time.monotonic()
        self._last_wall = self.started
        self._last_cpu = time.process_time()
        self._next_sample = self.started
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._samples = deque(maxlen=720)
        self._totals = {"observations": 0, "lstm_enabled_observations": 0,
                        "adaptive_observations": 0}
        self._cpu_sum = 0.0
        self._cpu_elapsed = 0.0
        self._cpu_peak = None
        self.error = None
        self._hardware = {"os": platform.system(), "os_release": platform.release(),
                          "architecture": platform.machine(), "logical_cpus": os.cpu_count(),
                          "python": platform.python_version(),
                          "frozen": bool(getattr(sys, "frozen", False))}
        # No hostnames, user names, paths, raw exceptions, race identities or model data.

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="PerformanceJSON", daemon=True)
            self._thread.start()

    def due(self):
        return not self._stop.is_set() and time.monotonic() >= self._next_sample

    def observe(self, *, lstm, lstm_enabled, adaptive, rest_ok, driver_active, camera_active):
        now = time.monotonic()
        if self._stop.is_set():
            return
        with self._lock:
            if now < self._next_sample:
                return
            self._next_sample = now + self.sample_interval
            elapsed = now - self._last_wall
            cpu_time = max(0.0, time.process_time() - self._last_cpu)
            self._last_wall = now
            self._last_cpu += cpu_time
            cpu = 100.0 * cpu_time / elapsed if elapsed > 0 else None
            if cpu is not None:
                self._cpu_sum += cpu_time
                self._cpu_elapsed += elapsed
                self._cpu_peak = cpu if self._cpu_peak is None else max(cpu, self._cpu_peak)
            a = select_adaptive(adaptive)
            self._samples.append({"elapsed_seconds": round(now - self.started, 3),
                                  "process_cpu_percent_one_core": cpu,
                                  "rest_ok": bool(rest_ok), "driver_active": bool(driver_active),
                                  "camera_active": bool(camera_active),
                                  "lstm_enabled": bool(lstm_enabled), "lstm": select_lstm(lstm),
                                  "adaptive": a})
            self._totals["observations"] += 1
            self._totals["lstm_enabled_observations"] += bool(lstm_enabled)
            self._totals["adaptive_observations"] += a["status"] == "observing"

    def snapshot(self, reason):
        with self._lock:
            return {"schema_version": 1, "scope": "local runtime performance; no GPU benchmark",
                    "started_utc": self.started_utc, "updated_utc": utc(),
                    "reason": reason, "mode": self.mode, "hardware": dict(self._hardware),
                    "elapsed_seconds": round(time.monotonic() - self.started, 3),
                    "totals": dict(self._totals),
                    "cpu": {"unit": "percent_of_one_logical_core",
                            "mean": 100 * self._cpu_sum / self._cpu_elapsed if self._cpu_elapsed else None,
                            "peak_window": self._cpu_peak, "measured_seconds": self._cpu_elapsed,
                            "scope": "main process only; adaptive worker reported separately"},
                    "gpu_live_inference_enabled": False, "gpu_fallback_events": None,
                    "recent_samples": list(self._samples)}

    def _save(self, reason):
        temp = None
        try:
            data = self.snapshot(reason)
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory,
                                             suffix=".tmp", delete=False) as handle:
                temp = handle.name
                json.dump(data, handle, ensure_ascii=False, allow_nan=False, indent=2)
            os.replace(temp, self.path)
            temp = None
            self.error = None
        except (OSError, ValueError, TypeError) as exc:
            self.error = type(exc).__name__
        finally:
            if temp is not None:
                try:
                    os.unlink(temp)
                except OSError:
                    pass

    def _run(self):
        # Query native hardware only on the writer thread, never the UI.
        hardware = {"cpu": cpu_name(), "graphics": graphics_inventory()}
        with self._lock:
            self._hardware.update(hardware)
        self._save("startup")
        while not self._stop.wait(self.interval):
            self._save("checkpoint")
        self._save("shutdown")

    def close(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            return not self._thread.is_alive() and self.error is None
        return True
