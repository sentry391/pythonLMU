import json
from concurrent.futures import ThreadPoolExecutor

from incidents.diagnostics import ReplayDiagnostics
from incidents.models import GameState
from incidents.replay_manager import ReplayManager, ReplayIncidentEvent


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_diagnostics_preserves_structured_fields(tmp_path):
    path = tmp_path / "logs" / "replay.jsonl"
    log = ReplayDiagnostics(path)
    log.record("incident_detected", incident_id=7, participants=[2, 4], description="Colisión")
    row = read_rows(path)[0]
    assert row["action"] == "incident_detected"
    assert row["incident_id"] == 7
    assert row["participants"] == [2, 4]
    assert row["description"] == "Colisión"


def test_diagnostics_rotates_and_retains_previous_file(tmp_path):
    path = tmp_path / "replay.jsonl"
    log = ReplayDiagnostics(path, max_bytes=1024)
    for i in range(20):
        log.record("test", index=i, payload="x" * 250)
    previous = path.with_suffix(".jsonl.1")
    assert previous.exists()
    assert path.stat().st_size <= 1024
    assert previous.stat().st_size <= 1024
    assert read_rows(path)[-1]["index"] == 19
    assert read_rows(previous)[-1]["index"] < read_rows(path)[0]["index"]


def test_diagnostics_concurrent_writers(tmp_path):
    path = tmp_path / "replay.jsonl"
    log = ReplayDiagnostics(path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: log.record("test", index=i), range(100)))
    assert sorted(row["index"] for row in read_rows(path)) == list(range(100))


def test_diagnostics_io_failure_is_nonfatal(tmp_path):
    blocked = tmp_path / "not_a_directory"
    blocked.write_text("test")
    log = ReplayDiagnostics(blocked / "replay.jsonl")
    log.record("test")
    assert log._failed
    log.path = tmp_path / "recovered.jsonl"
    log.record("recovered")
    assert not log._failed
    assert read_rows(log.path)[0]["action"] == "recovered"


def test_repeated_replay_deferral_is_logged_once(tmp_path):
    mgr = ReplayManager()
    path = tmp_path / "replay.jsonl"
    mgr._diagnostics = ReplayDiagnostics(path)
    event = ReplayIncidentEvent(driver_id=3, game_time=100, incident_id=42,
                                max_editorial_age=60, automatic_duration=20,
                                automatic_lead_in=7)
    mgr.queue_incident(event)
    for _ in range(20):
        mgr.tick(0.1, GameState(game_time=105))
    rows = read_rows(path)
    deferred = [r for r in rows if r["action"] == "deferred"]
    assert len(deferred) == 1
    assert deferred[0]["incident_id"] == 42
    assert deferred[0]["reason"] == "aftermath_not_available"
