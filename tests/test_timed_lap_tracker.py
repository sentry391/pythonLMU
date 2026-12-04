from models.race_car import RaceCar
from models.session_info import SessionInfo
from autopilot.timed_lap_tracker import TimedLapTracker


def car(slot, best, lap=2, last=None, cls="GT3", speed=180):
    return RaceCar(slot_id=slot, driver_name=f"Driver {slot}", car_class_raw=cls,
                   best_lap_time=best, last_lap_time=best if last is None else last,
                   laps_completed=lap, speed=speed)


def observe(tracker, cars, t, mode="QUALIFY1", live=True):
    return tracker.observe(cars, SessionInfo(session=mode, track_name="Spa",
                           current_event_time=t, game_phase=5), live)


def test_confirmed_qualifying_gain_against_parked_class_leader():
    tracker = TimedLapTracker()
    assert not observe(tracker, [car(1, 101), car(2, 100, speed=0), car(3, 95, cls="Hypercar")], 50)
    events = observe(tracker, [car(1, 99, lap=3), car(2, 100, speed=0), car(3, 95, cls="Hypercar")], 51)
    assert len(events) == 1
    e = events[0]
    assert (e.slot_id, e.previous_rank, e.current_rank) == (1, 2, 1)
    assert e.personal_best and e.class_best
    assert not observe(tracker, [car(1, 99, lap=3), car(2, 100, speed=0), car(3, 95, cls="Hypercar")], 52)


def test_delayed_scoring_and_no_invalid_lap():
    tracker = TimedLapTracker()
    observe(tracker, [car(1, 101), car(2, 100)], 50, "PRACTICE")
    assert not observe(tracker, [car(1, 101, lap=3), car(2, 100)], 51, "PRACTICE")
    assert not observe(tracker, [car(1, 101, lap=3, last=99), car(2, 100)], 51.5, "PRACTICE")
    e, = observe(tracker, [car(1, 99, lap=3), car(2, 100)], 52, "PRACTICE")
    assert e.mode == "practice" and e.class_best
    assert not observe(tracker, [car(1, 99, lap=4, last=98), car(2, 100)], 53, "PRACTICE")


def test_replay_and_new_session_reseed_without_false_event():
    tracker = TimedLapTracker()
    observe(tracker, [car(1, 101)], 50)
    assert not observe(tracker, [car(1, 99, lap=3)], 51, live=False)
    assert not observe(tracker, [car(1, 99, lap=3)], 52)
    assert not observe(tracker, [car(1, 98, lap=4)], 53, "PRACTICE")
    assert not tracker.recent()


def test_simultaneous_improvements_only_fastest_is_class_best():
    tracker = TimedLapTracker()
    observe(tracker, [car(1, 101), car(2, 100)], 50)
    events = observe(tracker, [car(1, 99, lap=3), car(2, 98, lap=3)], 51)
    assert len(events) == 2
    assert [e.slot_id for e in events if e.class_best] == [2]


def test_first_time_is_not_personal_improvement():
    tracker = TimedLapTracker()
    observe(tracker, [car(1, 0), car(2, 100)], 50)
    event, = observe(tracker, [car(1, 99, lap=3), car(2, 100)], 51)
    assert event.first_time and not event.personal_best
    assert event.previous_rank is None and event.current_rank == 1


def test_roster_change_does_not_claim_grid_gain():
    tracker = TimedLapTracker()
    observe(tracker, [car(1, 102), car(2, 100), car(3, 101)], 50)
    event, = observe(tracker, [car(1, 101.5, lap=3), car(2, 100)], 51)
    assert event.previous_rank is None
