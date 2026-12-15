from incidents.replay_manager import ReplayManager
from incidents.models import ReplayState


def manager():
    m = ReplayManager()
    m._current_game_time = 100
    m._external_status = False
    return m


def request(m):
    return m.trigger_incident_replay(1, 90, driver_name="Driver A", target_generation=1)


def test_temporary_target_unavailable_recovers():
    m = manager()
    reason = ["target_data_unready"]
    m.set_target_validator(lambda event: reason[0])
    assert request(m)
    assert m.get_state() == ReplayState.IDLE
    assert m._retry_pending_manual()
    reason[0] = None
    assert m._retry_pending_manual()
    assert m.get_state() == ReplayState.ENTERING_REPLAY
    assert m._pending_manual is None


def test_pending_rejects_changed_identity():
    m = manager()
    reason = ["target_data_unready"]
    m.set_target_validator(lambda event: reason[0])
    assert request(m)
    reason[0] = "target_identity_changed"
    assert not m._retry_pending_manual()
    assert m._pending_manual is None
    assert m.get_state() == ReplayState.IDLE


def test_pending_expires(monkeypatch):
    m = manager()
    monkeypatch.setattr("incidents.replay_manager.time.monotonic", lambda: 10.0)
    m.set_target_validator(lambda event: "target_data_unready")
    assert request(m)
    monkeypatch.setattr("incidents.replay_manager.time.monotonic", lambda: 19.0)
    assert not m._retry_pending_manual()
    assert m._pending_manual is None


def test_abort_cancels_pending():
    m = manager()
    m.set_target_validator(lambda event: "target_data_unready")
    assert request(m)
    m.abort_replay()
    assert m._pending_manual is None
