from incidents.live_activity import LiveActivity
from incidents.models import Category, DriverInfo, DriverStatus, GameState


def frame(et, gap=5, ranks=(1, 2)):
    return GameState(game_time=et, game_phase=5, session="RACE", track_name="Spa",
        drivers=[DriverInfo(id=i, name=str(i), category=Category.HYPERCAR,
                            status=DriverStatus.RUNNING, position=rank,
                            position_class=rank, gap_next=gap)
                 for i, rank in enumerate(ranks, 1)])


def test_quiet_requires_continuous_valid_samples_and_resets_on_battle():
    a = LiveActivity()
    for et in range(1, 32):
        assert a.observe(frame(et)) != "quiet"
    assert a.observe(frame(32)) == "quiet"
    assert a.observe(frame(33, gap=1)) == "active"
    assert a.observe(frame(34)) == "normal"


def test_invalid_gaps_rewind_and_missing_frames_do_not_create_quiet():
    a = LiveActivity()
    for et in range(1, 40):
        assert a.observe(frame(et, gap=0)) == "unknown"
    assert a.observe(frame(100)) == "unknown"
    assert a.observe(frame(101)) == "normal"
    assert a.observe(frame(2)) == "unknown"


def test_class_position_change_marks_activity_even_with_large_gap():
    a = LiveActivity()
    a.observe(frame(1))
    assert a.observe(frame(2, ranks=(2, 1))) == "active"
