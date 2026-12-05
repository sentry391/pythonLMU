from types import SimpleNamespace
from services.session_readiness import SessionReadiness


def session(name="RACE1", clock=30):
    return SimpleNamespace(session=name, track_name="Test", start_event_time=0,
                           current_event_time=clock, game_phase=5)


def test_transition_requires_three_fresh_pairs():
    g = SessionReadiness()
    for i in range(3):
        g.observe(session(), True, i)
    assert g.ready(2)
    assert not g.ready(6)
    g.observe(None, False, 6)
    assert not g.ready(6)
    g.observe(session("QUALIFYING1"), True, 7)
    assert not g.ready(7)
    g.observe(session("QUALIFYING1"), True, 8)
    g.observe(session("QUALIFYING1"), True, 9)
    assert g.ready(9)
    assert g.generation == 2


def test_camera_control_respects_transition_gate():
    from autopilot.camera_autopilot import CameraAutopilot
    from unittest.mock import Mock
    replay = Mock(return_value=False)
    service = SimpleNamespace(automatic_control_allowed=lambda: False)
    pilot = SimpleNamespace(_race_data=service, _paused=False,
                            _client=SimpleNamespace(get_replay_status=replay))
    assert not CameraAutopilot._automatic_camera_allowed(pilot)
    replay.assert_not_called()
    service.automatic_control_allowed = lambda: True
    assert CameraAutopilot._automatic_camera_allowed(pilot)


def test_empty_standings_and_clock_rollback_close_gate():
    g = SessionReadiness()
    for i in range(3):
        g.observe(session(clock=30+i), True, i)
    assert g.ready(2)
    g.observe(session(clock=33), False, 3)
    assert not g.ready(3)
    for i in range(3):
        g.observe(session(clock=34+i), True, 4+i)
    assert g.ready(6)
    g.observe(session(clock=0), True, 7)
    assert not g.ready(7)
    assert g.generation == 2
