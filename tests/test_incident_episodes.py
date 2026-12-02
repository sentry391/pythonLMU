"""Regression tests for accident episode classification."""
from incidents.classifier import IncidentClassifier
from incidents.models import DriverInfo, DriverStatus, GameState, Incident, IncidentType


def frame(t, speed=0.0):
    return GameState(game_time=t, game_phase=5, drivers=[
        DriverInfo(id=7, speed=speed, status=DriverStatus.RUNNING)
    ])


def impact(t):
    return Incident(driver_id=7, type=IncidentType.IMPACT, game_time=t, magnitude=50.0)


def accident(t):
    return Incident(driver_id=7, type=IncidentType.ACCIDENT, game_time=t, magnitude=1.0)


def test_stationary_accident_not_repeated():
    classifier = IncidentClassifier()
    assert len(classifier.process([impact(100)], frame(100))) == 1
    for t in (110, 125, 160):
        assert classifier.process([accident(t)], frame(t)) == []


def test_new_physical_impact_on_stationary_car():
    classifier = IncidentClassifier()
    assert classifier.process([impact(100)], frame(100))
    assert classifier.process([impact(100)], frame(110)) == []
    assert classifier.process([impact(112)], frame(112))


def test_recovery_keeps_cooldown_and_impact_identity():
    classifier = IncidentClassifier()
    assert classifier.process([impact(100)], frame(100))
    assert classifier.process([], frame(101, 80)) == []
    assert classifier.process([accident(102)], frame(102, 80)) == []
    assert classifier.process([impact(100)], frame(110, 80)) == []
    assert classifier.process([accident(112)], frame(112))


def test_slot_reset_clears_previous_episode():
    classifier = IncidentClassifier()
    assert classifier.process([impact(100)], frame(100))
    classifier.reset_driver(7)
    assert classifier.process([impact(101)], frame(101))
