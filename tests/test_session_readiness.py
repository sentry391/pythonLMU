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


def test_guarded_snapshot_blocks_cached_board_until_recovery():
    from services.race_data_service import RaceDataService
    from time import monotonic
    service = RaceDataService(None)
    service._running = True
    board = [SimpleNamespace(slot_id=1)]
    service._latest_cars = board
    service._session_info = session()
    assert service.get_control_snapshot() is None
    service.enable_transition_guard()
    assert service.get_control_snapshot() == ([], None)
    for _ in range(3):
        service._readiness.observe(service._session_info, True, monotonic())
    cars, info = service.get_control_snapshot()
    assert cars == board and cars is not board and info is service._session_info
    service._readiness.invalidate()
    assert service.get_control_snapshot() == ([], None)


def test_phase_reset_clears_previous_lap_limit():
    from autopilot.race_phase_calculator import RacePhaseCalculator, RacePhase
    calculator = RacePhaseCalculator()
    calculator.update_phase([SimpleNamespace(laps_completed=8)],
                            SimpleNamespace(maximum_laps=10))
    assert calculator.laps_remaining == 2
    calculator.reset()
    assert calculator.laps_remaining is None
    assert calculator.laps_completed == 0
    assert calculator.current_phase == RacePhase.START


def test_new_session_invalidates_generation_before_standings():
    g = SessionReadiness()
    for i in range(3):
        g.observe(session(), True, i)
    assert g.ready(2)
    previous = g.generation
    g.observe(session("QUALIFYING1", 0), False, 3)
    assert g.generation == previous + 1
    assert not g.ready(3)
    for i in range(3):
        g.observe(session("QUALIFYING1", i), True, 4+i)
    assert g.generation == previous + 1
    assert g.ready(6)
