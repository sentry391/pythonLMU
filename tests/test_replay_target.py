from types import SimpleNamespace
from incidents.models import Incident, ReplayState
from incidents.replay_manager import ReplayManager, ReplayIncidentEvent
from incidents.replay_target import capture_incident_target, make_replay_target_validator


def row(slot, name, disconnected=False, suspended=False):
    return SimpleNamespace(slot_id=slot, driver_name=name, disconnected=disconnected,
                           suspended=suspended)


class Cache:
    def __init__(self):
        self.generation = 1
        self.rows = [row(0, "A"), row(2, "B")]
        self.ready = True
    def get_narrator_snapshot(self):
        return (self.generation, .1, None, self.rows) if self.ready else None


def event(cache, slot):
    incident = Incident(driver_id=slot, game_time=10)
    capture_incident_target(cache, incident)
    return ReplayIncidentEvent.from_incident(incident, incident.driver_name)


def test_missing_unknown_and_disconnected_are_not_queued():
    cache = Cache()
    cache.rows = [row(0, "Slot 0"), row(2, "B", True)]
    manager = ReplayManager()
    manager.set_target_validator(make_replay_target_validator(cache))
    for slot in (0, 2, 9):
        manager.queue_incident(event(cache, slot))
    assert manager.get_queue() == []


def test_disappeared_target_skipped_before_entering_replay():
    cache = Cache()
    manager = ReplayManager()
    manager.set_target_validator(make_replay_target_validator(cache))
    for slot in (0, 2):
        manager.queue_incident(event(cache, slot))
    cache.rows = [row(2, "B")]
    manager._current_game_time = 20
    manager._process_queue()
    assert manager.get_state() == ReplayState.IDLE
    assert len(manager.get_queue()) == 1
    manager._process_queue()
    assert manager.get_state() == ReplayState.ENTERING_REPLAY
    assert manager.get_current_event().driver_name == "B"


def test_reused_slot_and_generation_are_rejected():
    cache = Cache()
    original = event(cache, 0)
    validate = make_replay_target_validator(cache)
    assert validate(original) is None
    cache.rows = [row(0, "C")]
    assert validate(original) == "target_identity_changed"
    cache.rows = [row(0, "A")]
    cache.generation += 1
    assert validate(original) == "target_session_changed"


def test_unready_manual_incident_deferred_generic_manual_supersedes():
    cache = Cache()
    manager = ReplayManager()
    manager.set_target_validator(make_replay_target_validator(cache))
    cache.ready = False
    assert manager.trigger_incident_replay(0, 10, driver_name="A", target_generation=1)
    assert manager.get_state() == ReplayState.IDLE
    assert manager._pending_manual is not None
    assert manager.get_current_event() is None
    manager.trigger_manual_replay(5)
    assert manager._pending_manual is None
    assert manager.get_state() == ReplayState.ENTERING_REPLAY


def test_manual_history_cannot_rebind_unknown_incident():
    cache = Cache()
    manager = ReplayManager()
    manager.set_target_validator(make_replay_target_validator(cache))
    assert not manager.trigger_incident_replay(0, 10, driver_name="Slot 0")
    assert manager.get_state() == ReplayState.IDLE


def test_clear_queue_does_not_abort_active_replay():
    cache = Cache()
    manager = ReplayManager()
    manager.set_target_validator(make_replay_target_validator(cache))
    manager.queue_incident(event(cache, 2))
    manager.trigger_manual_replay(5)
    manager.clear_queue()
    assert manager.get_queue() == []
    assert manager.get_state() == ReplayState.ENTERING_REPLAY


def test_departed_driver_removed_from_queue_and_manual_history():
    cache = Cache()
    manager = ReplayManager()
    manager.set_target_validator(make_replay_target_validator(cache))
    manager.queue_incident(event(cache, 0))
    manager.queue_incident(event(cache, 2))
    manager._last_manual_event = event(cache, 0)
    cache.ready = False
    assert manager.trigger_incident_replay(0, 10, driver_name="A", target_generation=1)
    manager.discard_unavailable_target(0, "A", 1)
    assert [e.driver_id for e in manager.get_queue()] == [2]
    assert not manager.has_last_manual_replay()
    assert manager._pending_manual is None


def test_session_change_discards_pending_manual_and_old_queue():
    cache = Cache()
    manager = ReplayManager()
    manager.synchronize_session(1)
    manager.set_target_validator(make_replay_target_validator(cache))
    manager.queue_incident(event(cache, 0))
    cache.ready = False
    assert manager.trigger_incident_replay(0, 10, driver_name="A", target_generation=1)
    manager.synchronize_session(2)
    assert not manager.get_queue()
    assert manager._pending_manual is None
    assert not manager.has_last_manual_replay()
