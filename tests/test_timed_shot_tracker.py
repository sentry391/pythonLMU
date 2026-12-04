from autopilot.timed_shot_tracker import TimedShotTracker
from models.race_car import RaceCar
from models.session_info import SessionInfo


def frame(tracker, t, mode="QUALIFY1", lap=2, estimate=100, elapsed=90,
          personal=101, leader=100.5, live=True, allowed=True, slot=0):
    cars = [
        RaceCar(slot_id=0, driver_name="A", car_class_raw="GT3", speed=180,
                laps_completed=lap, best_lap_time=personal, estimated_lap_time=estimate,
                time_into_lap=elapsed, current_sector_time_1=30),
        RaceCar(slot_id=2, driver_name="B", car_class_raw="GT3", best_lap_time=leader),
    ]
    tracker.observe(cars, SessionInfo(session=mode, track_name="Spa",
                    game_phase=5, current_event_time=t), slot, live,
                    lambda car: allowed, now=t)


def test_protect_slot_zero_through_finish_then_release():
    tracker = TimedShotTracker()
    frame(tracker, 100)
    assert tracker.remaining(0, now=100) == 14
    frame(tracker, 110, lap=3, elapsed=1)
    assert tracker.remaining(0, now=110) == 3
    frame(tracker, 112, lap=3, elapsed=3)
    assert tracker.remaining(0, now=112) == 1
    frame(tracker, 113, lap=3, elapsed=4)
    assert tracker.remaining(0, now=113) == 0


def test_hold_does_not_rearm_on_same_lap():
    tracker = TimedShotTracker()
    for t in range(100, 120):
        frame(tracker, t)
    assert tracker.remaining(0, now=119) == 0


def test_pit_replay_and_stale_data_release_hold():
    for kwargs in ({"live": False}, {"allowed": False}, {"slot": 2}):
        tracker = TimedShotTracker()
        frame(tracker, 100)
        assert tracker.remaining(0, now=103) == 0
        frame(tracker, 101, **kwargs)
        assert tracker.remaining(0, now=101) == 0


def test_qualifying_requires_rank_or_pole_opportunity():
    tracker = TimedShotTracker()
    frame(tracker, 100, personal=102, leader=99)
    assert tracker.remaining(0, now=100) == 0
    frame(tracker, 101, mode="PRACTICE", personal=102, leader=99)
    assert tracker.remaining(0, now=101) > 0
    frame(tracker, 102, mode="RACE")
    assert tracker.remaining(0, now=102) is None
