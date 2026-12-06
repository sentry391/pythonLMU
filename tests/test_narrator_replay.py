import time
from incidents.models import ReplayState
from incidents.replay_manager import ReplayManager, ReplayIncidentEvent


def test_replay_banner_only_when_observed_and_playing():
    manager = ReplayManager()
    manager._state = ReplayState.PLAYING
    manager._current_event = ReplayIncidentEvent(driver_id=3, driver_name="A",
                                                 incident_id=2, game_time=42)
    assert manager.narrator_replay_snapshot() is None
    manager._last_status = True
    manager._last_status_observed = time.monotonic()
    data = manager.narrator_replay_snapshot()
    assert data["kind"] == "incident"
    assert data["driver_name"] == "A"
    assert data["event_time"] == 42
    manager._state = ReplayState.RETURNING_TO_LIVE
    assert manager.narrator_replay_snapshot() is None


def test_replay_banner_expires_and_manual_is_generic():
    manager = ReplayManager()
    manager._state = ReplayState.PLAYING
    manager._last_status = True
    manager._last_status_observed = time.monotonic() - 6
    assert manager.narrator_replay_snapshot() is None
    manager._last_status_observed = time.monotonic()
    assert manager.narrator_replay_snapshot()["kind"] == "manual"
    manager._last_status = None
    assert manager.narrator_replay_snapshot() is None


def test_external_replay_is_generic():
    manager = ReplayManager()
    manager._external_status = True
    manager._last_status = True
    manager._last_status_observed = time.monotonic()
    assert manager.narrator_replay_snapshot()["kind"] == "external"
