from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from services.rest_metrics import RestMetrics, endpoint_label
from services.lmu_client import LmuClient
from services.shm_rest_comparison import compare_sources
from models.driver_standing import DriverStanding
from models.session_info import SessionInfo
from incidents.models import DriverInfo, GameState


def test_rest_metrics_aggregate_without_raw_urls_or_driver_ids():
    clock = [0.]
    sink = Mock()
    metrics = RestMetrics(clock=lambda: clock[0], interval=30, sink=sink)
    metrics.record("put", "http://localhost:6397/rest/watch/focus/123?secret=x",
                   .1, SimpleNamespace(status_code=204, content=b""))
    clock[0] = 30
    metrics.record("put", "http://localhost:6397/rest/watch/focus/456", .2, None)
    report = sink.call_args.args[0]
    assert report["total_calls"] == 2
    row = report["endpoints"]["PUT /rest/watch/focus/driver"]
    assert row["failures"] == 1
    assert row["mean_ms"] == 150
    assert "secret" not in str(report) and "456" not in str(report)


def test_lmu_client_http_wrapper_preserves_method_response_and_exception():
    client = LmuClient()
    client._session = Mock()
    with patch("services.rest_metrics.rest_metrics") as meter:
        response = client._http("get", "http://localhost/rest/watch/standings", timeout=5)
        assert response is client._session.get.return_value
        client._session.get.assert_called_once_with("http://localhost/rest/watch/standings", timeout=5)
        client._http("request", "DELETE", "http://localhost/rest/broadcast/toggleCode80", timeout=5)
        client._session.request.assert_called_once_with("DELETE", "http://localhost/rest/broadcast/toggleCode80", timeout=5)
        client._session.get.side_effect = TimeoutError
        with pytest.raises(TimeoutError):
            client._http("get", "http://localhost/rest/watch/standings")
        assert meter.record.call_count == 3
        assert meter.record.call_args.args[-1] is None


def test_aligned_comparison_separates_mismatch_missing_and_identity():
    session = SessionInfo(current_event_time=100, track_name="Spa", game_phase=5)
    rows = [DriverStanding(slot_id=7, driver_name="A", position=2, car_class="Hypercar",
                            laps_completed=3, best_lap_time=100, time_behind_next=3)]
    frame = GameState(game_time=100.2, track_name="Spa", game_phase=5,
        drivers=[DriverInfo(id=7, name="A", position=3, car_class="Hypercar",
                            laps_completed=3, best_lap_time=100, gap_next=0)])
    result = compare_sources(rows, session, frame)
    assert result["status"] == "observed"
    assert result["counts"]["position_different"] == 1
    assert result["counts"]["gap_next_unavailable"] == 1
    assert result["counts"]["best_lap_compared"] == 1
    frame.drivers[0].name = "B"
    assert compare_sources(rows, session, frame)["counts"]["identity_mismatch"] == 1
    frame.game_time = 110
    assert compare_sources(rows, session, frame)["status"] == "not_aligned"
