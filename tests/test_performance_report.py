import json
from pathlib import Path
import tempfile
import unittest

from autopilot.performance_report import PerformanceReport, select_lstm, select_adaptive


class PerformanceReportTests(unittest.TestCase):
    def test_atomic_checkpoint_and_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = PerformanceReport("demo", tmp, interval=.01, sample_interval=0)
            report.start()
            for i in range(730):
                report.observe(lstm={"device": "cpu", "inference_count": i,
                                     "recent_p95_ms": .5, "driver_name": "secret"},
                               lstm_enabled=True, adaptive={"status": "observing",
                               "session_id": "secret", "cpu_percent_one_core": 12},
                               rest_ok=False, driver_active=True, camera_active=False)
            self.assertTrue(report.close())
            data = json.loads(report.path.read_text(encoding="utf-8"))
            self.assertEqual(data["reason"], "shutdown")
            self.assertEqual(data["totals"]["observations"], 730)
            self.assertEqual(len(data["recent_samples"]), 720)
            self.assertEqual(data["recent_samples"][-1]["lstm"]["inference_count"], 729)
            self.assertNotIn("secret", json.dumps(data))
            self.assertFalse(data["gpu_live_inference_enabled"])
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_no_inference_is_not_zero_latency(self):
        self.assertIsNone(select_lstm(None))
        self.assertIsNone(select_lstm({"device": "cpu", "mean_ms": float("nan")})["mean_ms"])
        self.assertEqual(select_adaptive({"status": "unexpected", "reason": "private"})["status"], "unknown")

    def test_write_failure_is_nonfatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "not_a_directory"
            file.write_text("test")
            report = PerformanceReport("live", file)
            report.start()
            self.assertFalse(report.close())
            self.assertIsNotNone(report.error)
