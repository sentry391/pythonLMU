import json
from pathlib import Path
import sys
import pytest
from autopilot.editorial_report import EditorialReportWriter
from autopilot.editorial_monitor import EditorialMonitor
from models.race_car import RaceCar
from models.session_info import SessionInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_editorial_reports import load_editorial, summarize_editorial
from analyze_adaptive_reports import summarize_shadow


def test_reports_checkpoint_and_finish_without_missing_session_reset(tmp_path):
    writer = EditorialReportWriter(tmp_path)
    writer.start()
    monitor = EditorialMonitor(report_sink=writer.submit)
    cars = [RaceCar(slot_id=0, driver_name="Private name", car_class_raw="GT3", position=1, speed=160)]
    try:
        for t in range(1, 33):
            monitor.observe(cars, SessionInfo(session="RACE1", track_name="Spa", current_event_time=t, game_phase=5), 0, "A", True)
        monitor.observe([], None, None, None, False)
        assert monitor.stats()["observed_seconds"] == 31
        monitor.close()
    finally:
        assert writer.close()
    files = list(tmp_path.glob("editorial_*.json"))
    assert len(files) == 1
    assert "Private name" not in files[0].read_text()
    data = json.loads(files[0].read_text())
    assert data["reason"] == "stopped"
    rows, rejected, duplicates = load_editorial(tmp_path)
    assert not rejected and duplicates == 0
    assert summarize_editorial(rows)["race"]["observed_seconds"] == 31


def test_shadow_changed_pairs_separate_from_agreement():
    metrics = {"compared": 10, "changed": 2, "paired": 9, "better": 1, "worse": 1,
               "tied": 7, "pending": 1, "expired": 0, "changed_paired": 2,
               "changed_better": 1, "changed_worse": 1, "changed_tied": 0, "changed_mean_delta": .2}
    result = summarize_shadow([{"metrics": {"shadow_ranking": metrics}}])
    assert result["paired"] == 9
    assert result["changed_paired"] == 2
    assert result["changed_mean_delta"] == pytest.approx(.2)
