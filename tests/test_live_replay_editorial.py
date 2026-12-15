from unittest.mock import Mock, patch

from incidents.models import Category, DriverInfo, DriverStatus, GameState, Incident, Severity
from incidents.replay_manager import ReplayManager, ReplayIncidentEvent
from services.telemetry_data_service import TelemetryDataService


def frame(et, gap=1):
    return GameState(game_time=et, game_phase=5, session="RACE", track_name="Spa",
        drivers=[DriverInfo(id=i, name=str(i), category=Category.HYPERCAR,
                            status=DriverStatus.RUNNING, position=i,
                            position_class=i, gap_next=gap) for i in (1, 2)])


def manager(severity):
    m = ReplayManager()
    provider = Mock(return_value=frame(112))
    m.set_live_activity_provider(provider)
    m._poll_external_replay = Mock(return_value=True)
    m._begin_replay = Mock(return_value=True)
    m._sporting_protection = Mock(return_value=0)
    event = ReplayIncidentEvent.from_incident(Incident(driver_id=3, game_time=100, severity=severity))
    m.queue_incident(event)
    return m, provider, event


def test_moderate_waits_for_battle_then_can_play():
    m, provider, event = manager(Severity.MODERATE)
    m.tick(.1, GameState(game_time=112))
    assert m._activity_label == "active"
    assert m.get_queue() == [event]
    m._begin_replay.assert_not_called()
    provider.return_value = frame(113, gap=5)
    m.tick(.1, GameState(game_time=113))
    assert m._activity_label == "normal"
    m._begin_replay.assert_called_once_with(event)


def test_severe_waits_for_protected_shot_not_all_grid_traffic():
    m, provider, event = manager(Severity.SEVERE)
    m._sporting_protection.return_value = 10
    m.tick(.1, GameState(game_time=112))
    m._begin_replay.assert_not_called()
    m._sporting_protection.return_value = 0
    provider.return_value = frame(113)
    m.tick(.1, GameState(game_time=113))
    m._begin_replay.assert_called_once_with(event)


def test_stale_board_does_not_create_false_activity_or_change_replay_clock():
    m, provider, event = manager(Severity.MODERATE)
    provider.return_value = frame(80)
    m.tick(.1, GameState(game_time=112))
    assert m._activity_label == "unknown"
    assert m._current_game_time == 112
    m._begin_replay.assert_called_once_with(event)


def test_deferred_moderate_expires_without_interrupting_live():
    m, provider, event = manager(Severity.MODERATE)
    m.tick(.1, GameState(game_time=112))
    provider.return_value = frame(131)
    m.tick(.1, GameState(game_time=131))
    assert not m.get_queue()
    m._begin_replay.assert_not_called()


def test_editorial_snapshot_reuses_frame_and_is_invalidated_by_replay():
    service = TelemetryDataService(use_mock=True)
    service._incident_detector = Mock()
    service._incident_detector.analyze.return_value = []
    service._track_limits_monitor = Mock()
    service._fuel_monitor = Mock()
    gate = Mock(return_value=True)
    service.set_live_gate(gate)
    current = frame(112)
    with patch("services.telemetry_data_service.time.monotonic", return_value=100), patch("services.telemetry_data_service.shared_diagnostics"):
        service._analyze_live_state(current)
        assert service.get_editorial_snapshot() is current
        gate.return_value = False
        assert service.get_editorial_snapshot() is None
        service._analyze_live_state(frame(113))
        gate.return_value = True
        assert service.get_editorial_snapshot() is None
