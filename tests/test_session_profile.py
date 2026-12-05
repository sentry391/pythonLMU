"""Session selection and preset isolation."""
from types import SimpleNamespace
import pytest
from autopilot.autopilot_settings import AutopilotMode as M, AutopilotSettings
from autopilot.session_profile import resolve_profile, profile_weights, long_shot_factor


def race(game_phase=5, now=500, end=3600):
    return SimpleNamespace(session="RACE1", game_phase=game_phase,
                           current_event_time=now, end_event_time=end)


@pytest.mark.parametrize("session,phase,intense,expected", [
    ("PRACTICE1", None, True, M.WHOLE_GRID),
    ("WARMUP", None, False, M.WHOLE_GRID),
    ("QUALIFYING1", None, True, M.BALANCED),
    ("", "Start", True, M.BALANCED),
    (race(3), "Start", True, M.WHOLE_GRID),
    (race(), "Start", False, M.MAX_ACTION),
    (race(), "MidRace", False, M.BALANCED),
    (race(), "MidRace", True, M.MAX_ACTION),
    (race(now=3500), "MidRace", True, M.BALANCED),
    (race(8), "PostRace", True, M.BALANCED),
    (race(6), "MidRace", True, M.BALANCED),
])
def test_resolve(session, phase, intense, expected):
    assert resolve_profile(session, phase, intense)[0] == expected


def test_profiles_are_not_overwritten_by_custom_weights():
    custom = AutopilotSettings(weight_battle=6.5)
    assert profile_weights(M.CUSTOM, custom, race())["battle"] == 6.5
    assert profile_weights(M.LEADER_ONLY, custom, race())["battle"] == 0.2
    assert profile_weights(M.AUTO_SESSION, custom, race(), "Start")["battle"] == 2.0
    assert profile_weights(M.AUTO_SESSION, custom, race(now=3500), "MidRace")["position"] == 1.6
    assert custom.weight_battle == 6.5


@pytest.mark.parametrize("name,grace", [("PRACTICE1", 30), ("QUALIFYING1", 45), ("RACE1", 60)])
def test_long_shot_penalty_is_gradual_and_bounded(name, grace):
    session = SimpleNamespace(session=name, game_phase=5)
    assert long_shot_factor(session, grace) == 1.0
    assert long_shot_factor(session, grace + 15) == pytest.approx(0.625)
    assert long_shot_factor(session, grace + 30) == 0.25
    assert long_shot_factor(session, 480) == 0.25
    assert long_shot_factor(session, 480, protected=True) == 1.0


def test_long_shot_penalty_skips_unknown_or_non_green():
    assert long_shot_factor(SimpleNamespace(session="", game_phase=5), 480) == 1.0
    assert long_shot_factor(race(6), 480) == 1.0
    assert long_shot_factor(race(), float("nan")) == 1.0


def test_actual_rotation_changes_ranking_only_when_live_and_unprotected():
    from datetime import datetime, timedelta
    from unittest.mock import Mock
    from autopilot.driver_autopilot import DriverAutopilot, AutopilotCandidate
    driver = SimpleNamespace(
        _mode=M.AUTO_SESSION, _active=True, _impact_detected=False,
        _pinned_car=SimpleNamespace(is_pinned=False),
        _client=Mock(), _last_focus_slot=1,
        _last_focus_change_time=datetime.now() - timedelta(seconds=480),
        get_session_info_from_buffer=lambda: race(),
        _is_fcy_active=lambda session: False,
        sporting_replay_protection_remaining=lambda: 0.0,
    )
    candidates = [AutopilotCandidate(slot_id=1, driver_name="A", car_class="GT3", position=1, score=100),
                  AutopilotCandidate(slot_id=2, driver_name="B", car_class="GT3", position=2, score=50)]
    DriverAutopilot._apply_long_shot_bias(driver, candidates, confirmed_live=False)
    assert candidates[0].slot_id == 1
    DriverAutopilot._apply_long_shot_bias(driver, candidates, confirmed_live=True)
    assert candidates[0].slot_id == 2
    assert candidates[1].score == 25
    driver._client.get_replay_status.assert_not_called()
