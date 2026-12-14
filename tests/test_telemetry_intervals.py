from unittest.mock import Mock, patch

import pytest

from incidents.car_history import CarHistory
from incidents.detectors import SuddenStopDetector
from incidents.models import DriverInfo, GameState, DriverStatus
from services.telemetry_data_service import TelemetryDataService


@pytest.mark.parametrize("step", [.025, .05, .1])
def test_sudden_stop_confirmation_uses_simulator_time(step):
    detector = SuddenStopDetector()
    history = CarHistory(peak_speed=180, peak_speed_time=100, last_speed=180)
    driver = DriverInfo(id=7, speed=20, has_impact=True, status=DriverStatus.RUNNING)
    for n in range(round(.2 / step)):
        state = GameState(game_time=100+n*step, game_phase=5)
        assert detector.detect(7, driver, history, state) is None
    state = GameState(game_time=100.2, game_phase=5)
    assert detector.detect(7, driver, history, state) is not None


def test_repeated_frozen_clock_cannot_confirm_sudden_stop():
    detector = SuddenStopDetector()
    history = CarHistory(peak_speed=180, peak_speed_time=100, last_speed=180)
    driver = DriverInfo(id=7, speed=20, has_impact=True, status=DriverStatus.RUNNING)
    for _ in range(30):
        assert detector.detect(7, driver, history, GameState(game_time=100, game_phase=5)) is None


def test_fast_detection_and_slow_snapshot_and_monitors():
    service = TelemetryDataService(use_mock=True)
    service.set_poll_interval_ms(50)
    assert service._poll_interval == .05
    service._incident_detector = Mock()
    service._incident_detector.analyze.return_value = []
    service._track_limits_monitor = Mock()
    service._fuel_monitor = Mock()
    with patch("services.telemetry_data_service.time.monotonic", return_value=100), patch("services.telemetry_data_service.shared_diagnostics"):
        for n in range(5):
            service._analyze_live_state(GameState(game_phase=5, game_time=100+n*.05))
    assert service._incident_detector.analyze.call_count == 5
    assert service._track_limits_monitor.analyze.call_count == 3
    assert service._fuel_monitor.analyze.call_count == 3
    assert service._standings_snapshot[1] == 100
    with patch("services.telemetry_data_service.time.monotonic", return_value=100.3):
        service._analyze_live_state(GameState(game_phase=5, game_time=100.3))
    assert service._standings_snapshot[1] == 100.3
