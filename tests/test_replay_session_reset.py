from incidents.replay_manager import ReplayManager, ReplayIncidentEvent, ReplayState


def event(generation, slot=7):
    return ReplayIncidentEvent(driver_id=slot, game_time=100, target_generation=generation)


def test_session_reset_keeps_only_new_session_and_forgets_last_replay():
    m = ReplayManager()
    m.synchronize_session(1)
    old = event(1)
    new = event(2, 8)
    m.queue_incident(old)
    m.queue_incident(new)
    m._last_manual_event = old
    m._recent_automatic.append(old)
    m._current_game_time = 150
    assert m.synchronize_session(2)
    assert m.get_queue() == [new]
    assert m._last_manual_event.driver_id < 0
    assert not m._recent_automatic
    assert m._current_game_time == 0
    m.queue_incident(old)
    assert m.get_queue() == [new]
    assert not m.synchronize_session(2)


def test_session_reset_during_replay_requests_safe_return():
    m = ReplayManager()
    m.synchronize_session(1)
    m._state = ReplayState.PLAYING
    m._current_event = event(1)
    assert m.synchronize_session(2)
    assert m.get_state() == ReplayState.RETURNING_TO_LIVE
