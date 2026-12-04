"""Editorial session policy regression tests."""
import pytest
from models.session_mode import SessionMode, classify_session
from models.session_info import SessionInfo
from models.race_car import RaceCar
from autopilot.driver_autopilot import DriverAutopilot


@pytest.mark.parametrize("name,expected", [
    ("PRACTICE1", SessionMode.PRACTICE),
    ("Warm Up", SessionMode.PRACTICE),
    ("Qualifying 2", SessionMode.QUALIFYING),
    ("QUALIFY1", SessionMode.QUALIFYING),
    ("RACE1", SessionMode.RACE),
    ("", SessionMode.UNKNOWN),
    ("unknown", SessionMode.UNKNOWN),
])
def test_session_names(name, expected):
    assert classify_session(SessionInfo(session=name)) == expected


def car(slot, best, estimate=0, cls="GT3", speed=180):
    return RaceCar(slot_id=slot, driver_name=str(slot), car_class_raw=cls,
                   best_lap_time=best, estimated_lap_time=estimate, speed=speed,
                   current_sector_time_1=30, time_into_lap=50)


def test_practice_rewards_personal_progress_qualifying_rewards_pole():
    # A large PB improvement without a grid gain versus a small improvement
    # that would beat the class leader's recorded time.
    personal = car(1, 105, 100.5)
    pole = car(2, 100.2, 99.9)
    leader = car(3, 100, speed=0)
    active = [personal, pole]
    reference = active + [leader]
    practice = DriverAutopilot._timed_session_candidates(active, SessionMode.PRACTICE, reference)
    qualifying = DriverAutopilot._timed_session_candidates(active, SessionMode.QUALIFYING, reference)
    practice_scores = {candidate.slot_id: candidate.score for candidate in practice}
    qualifying_scores = {candidate.slot_id: candidate.score for candidate in qualifying}
    assert practice_scores[1] > qualifying_scores[1]
    assert qualifying[0].slot_id == 2
    assert qualifying_scores[2] > practice_scores[2]
    assert {c.slot_id for c in qualifying} == {1, 2}


def test_garage_record_prevents_false_pole_and_other_class_not_counted():
    runner = car(1, 101, 100)
    garage = car(2, 99, speed=0)
    other = car(3, 90, cls="Hypercar", speed=0)
    with_garage = DriverAutopilot._timed_session_candidates([runner], SessionMode.QUALIFYING, [runner, garage])[0]
    with_other = DriverAutopilot._timed_session_candidates([runner], SessionMode.QUALIFYING, [runner, garage, other])[0]
    without_garage = DriverAutopilot._timed_session_candidates([runner], SessionMode.QUALIFYING, [runner])[0]
    assert with_other.score == with_garage.score
    assert without_garage.score > with_garage.score
