"""Session selection and preset isolation."""
from types import SimpleNamespace
import pytest
from autopilot.autopilot_settings import AutopilotMode as M, AutopilotSettings
from autopilot.session_profile import resolve_profile, profile_weights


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
