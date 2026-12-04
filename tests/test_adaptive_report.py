import json
import pytest
from autopilot.adaptive_report import SessionReport, CpuGuard


def test_report_checkpoint_replaced_and_sessions_separate(tmp_path):
    report = SessionReport(tmp_path)
    assert not report.save({}, "stopped")
    report.begin()
    report.observe_cpu(20, 1)
    report.observe_cpu(50, 2)
    assert report.save({"session_id": "a", "matured": 12}, "checkpoint")
    first = report.path
    assert report.save({"session_id": "a", "matured": 20}, "session_changed")
    data = json.loads(first.read_text())
    assert data["reason"] == "session_changed"
    assert data["metrics"]["matured"] == 20
    assert data["cpu"]["mean"] == pytest.approx(40)
    assert data["cpu"]["peak_window"] == 50
    report.begin()
    assert report.path != first
    assert report.save({"session_id": "b"}, "stopped")
    assert len(list(tmp_path.glob("*.json"))) == 2
    assert not list(tmp_path.glob("*.tmp"))
    assert json.loads(report.path.read_text())["cpu"]["mean"] is None


def test_report_failure_is_nonfatal(tmp_path):
    blocked = tmp_path / "not_a_directory"
    blocked.write_text("x")
    report = SessionReport(blocked)
    report.begin()
    assert not report.save({"session_id": "a"}, "checkpoint")
    assert report.error


def test_cpu_guard_requires_sustained_load_and_resets():
    guard = CpuGuard()
    for _ in range(4):
        assert not guard.observe(90, 1)
    assert not guard.observe(20, 1)
    assert not guard.observe(95, 4)
    for _ in range(4):
        assert not guard.observe(80, 1)
    assert guard.observe(80, 1)
