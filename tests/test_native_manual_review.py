from types import SimpleNamespace as NS
from incidents.replay_target import native_manual_replay_reason


def test_native_manual_review_independent_of_severity():
    i = NS(driver_id=7, driver_name="Driver", game_time=100, replay_generation=2)
    row = NS(slot_id=7, driver_name="Driver", disconnected=False, suspended=False)
    frame = (2, 0, NS(current_event_time=110), [row])
    assert native_manual_replay_reason(i, frame, 60, 5) is None
    assert native_manual_replay_reason(i, frame, 10, 5) == "outside_history"
    assert native_manual_replay_reason(i, (3, *frame[1:]), 60, 5) == "target_session_changed"
    row.driver_name = "Other"
    assert native_manual_replay_reason(i, frame, 60, 5) == "target_identity_changed"
