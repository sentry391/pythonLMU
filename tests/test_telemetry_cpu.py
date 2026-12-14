from services.telemetry_cpu import TelemetryCpuWindow
from services.telemetry_data_service import TelemetryDataService
from incidents.models import GameState
from unittest.mock import Mock, patch


def test_cpu_window_normalizes_to_total_logical_processors():
    clocks = [0.0, 0.0, 0.0]
    meter = TelemetryCpuWindow(wall=lambda: clocks[0], process=lambda: clocks[1],
                              thread=lambda: clocks[2], logical_cpus=12)
    meter.add_cycle(1.0, 2.0)
    clocks[:] = [29, 15, 3]
    assert meter.report_if_due() is None
    clocks[:] = [30, 18, 3]
    row = meter.report_if_due()
    assert row["process_cpu_pct"] == 5
    assert row["telemetry_thread_cpu_pct"] == .833
    assert row["read_cpu_pct"] == .278
    assert row["analysis_cpu_pct"] == .556
    assert row["cycles"] == 1
    assert meter.report_if_due() is None


def test_optional_contact_sampling_does_not_disable_incident_detector():
    service = TelemetryDataService(use_mock=True)
    service.contact_evidence = Mock()
    service._incident_detector = Mock()
    service._incident_detector.analyze.return_value = []
    state = GameState(game_phase=5, game_time=100)
    with patch("services.telemetry_data_service.shared_diagnostics"):
        service._analyze_live_state(state)
        service.contact_evidence.observe.assert_not_called()
        service._incident_detector.analyze.assert_called_once_with(state)
        service.set_native_contact_evidence(True)
        service._analyze_live_state(state)
        service.contact_evidence.observe.assert_called_once_with(state)
        service.set_native_contact_evidence(False)
        service.contact_evidence.clear.assert_called_once()
