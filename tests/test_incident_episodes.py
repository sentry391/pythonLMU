"""Regression tests for accident episode classification."""
from incidents.classifier import IncidentClassifier
from incidents.models import DriverInfo, DriverStatus, GameState, Incident, IncidentType


def frame(t, speed=0.0):
    return GameState(game_time=t, game_phase=5, drivers=[
        DriverInfo(id=7, speed=speed, status=DriverStatus.RUNNING)
    ])


def impact(t):
    return Incident(driver_id=7, type=IncidentType.IMPACT, game_time=t, magnitude=50.0)


def confirmed_impact(t):
    return [impact(t), Incident(driver_id=7, type=IncidentType.SPIN,
                               game_time=t, magnitude=0.85)]


def accident(t):
    return Incident(driver_id=7, type=IncidentType.ACCIDENT, game_time=t, magnitude=1.0)


def test_stationary_accident_not_repeated():
    classifier = IncidentClassifier()
    assert len(classifier.process(confirmed_impact(100), frame(100))) == 1
    for t in (110, 125, 160):
        assert classifier.process([accident(t)], frame(t)) == []


def test_new_physical_impact_on_stationary_car():
    classifier = IncidentClassifier()
    assert classifier.process(confirmed_impact(100), frame(100))
    assert classifier.process([impact(100)], frame(110)) == []
    assert classifier.process(confirmed_impact(112), frame(112))


def test_recovery_keeps_cooldown_and_impact_identity():
    classifier = IncidentClassifier()
    assert classifier.process(confirmed_impact(100), frame(100))
    assert classifier.process([], frame(101, 80)) == []
    assert classifier.process([accident(102)], frame(102, 80)) == []
    assert classifier.process([impact(100)], frame(110, 80)) == []
    assert classifier.process([accident(112)], frame(112))


def test_slot_reset_clears_previous_episode():
    classifier = IncidentClassifier()
    assert classifier.process(confirmed_impact(100), frame(100))
    classifier.reset_driver(7)
    assert classifier.process(confirmed_impact(101), frame(101))


def test_old_damage_does_not_confirm_light_impact():
    classifier = IncidentClassifier()
    state = frame(100, 100)
    state.drivers[0].damage_accumulated_impact = 20.0
    state.drivers[0].has_detached_parts = True
    classifier.process([], state)
    state.game_time = 101
    event = impact(101)
    event.magnitude = 2.0
    assert classifier.process([event], state) == []


def test_new_detached_part_escalates_light_impact():
    from incidents.models import Severity
    classifier = IncidentClassifier()
    state = frame(100, 100)
    classifier.process([], state)
    state.game_time = 101
    state.drivers[0].wheel_detached[0] = True
    event = impact(101)
    event.magnitude = 2.0
    result = classifier.process([event], state)
    assert len(result) == 1
    assert result[0].severity >= Severity.SEVERE


def test_contact_participants_survive_classification():
    classifier = IncidentClassifier()
    event = impact(100)
    event.involved_drivers = [8, 9, 8, 7]
    result = classifier.process([event, confirmed_impact(100)[1]], frame(100))
    assert result[0].involved_drivers == [8, 9]


def test_normalized_accident_evidence_is_not_raw_impact():
    from incidents.models import Severity
    classifier = IncidentClassifier()
    result = classifier.process([accident(100)], frame(100))
    assert result[0].severity >= Severity.MODERATE
    assert IncidentType.IMPACT not in result[0].modifiers


def test_damage_reseed_does_not_treat_replay_damage_as_new():
    classifier = IncidentClassifier()
    classifier.process([], frame(100, 100))
    classifier.reseed_damage()
    state = frame(120, 100)
    state.drivers[0].damage_accumulated_impact = 20
    classifier.process([], state)
    state.game_time = 121
    event = impact(121)
    event.magnitude = 2
    assert classifier.process([event], state) == []


def test_multicar_across_frames_uses_strongest_protagonist():
    from incidents.multi_car import MultiCarDetector
    from incidents.models import Severity, Vector3
    tracker = MultiCarDetector()
    first = Incident(driver_id=1, type=IncidentType.ACCIDENT, game_time=100,
                     severity=Severity.LIGHT, world_pos=Vector3(100, 0, 100))
    second = Incident(driver_id=2, type=IncidentType.ACCIDENT, game_time=100.2,
                      severity=Severity.CRITICAL, score=85,
                      world_pos=Vector3(110, 0, 100), involved_drivers=[3])
    assert tracker.update([first], 100) == []
    assert tracker.update([second], 100.2) == []
    result = tracker.update([], 100.8)
    assert len(result) == 1
    assert result[0].driver_id == 2
    assert result[0].severity == Severity.CRITICAL
    assert result[0].game_time == 100
    assert result[0].involved_drivers == [1, 3]
    assert tracker.update([first], 101) == []


def test_multicar_does_not_merge_unknown_or_distant_positions():
    from incidents.multi_car import MultiCarDetector
    from incidents.models import Vector3
    tracker = MultiCarDetector()
    a = Incident(driver_id=1, game_time=100)
    b = Incident(driver_id=2, game_time=100.1)
    assert len(tracker.group([a, b])) == 2
    a.world_pos = Vector3(100, 0, 100)
    b.world_pos = Vector3(900, 0, 900)
    assert len(tracker.group([a, b])) == 2


def test_multicar_session_reset_discards_pending_events():
    from incidents.multi_car import MultiCarDetector
    tracker = MultiCarDetector()
    assert tracker.update([impact(100)], 100) == []
    tracker.reset()
    assert tracker.update([], 101) == []


def test_offtrack_with_new_body_damage_without_impact():
    classifier = IncidentClassifier()
    state = frame(100, 100)
    classifier.process([], state)
    state.game_time = 101
    state.drivers[0].dent_severity[0] = 2
    event = Incident(driver_id=7, type=IncidentType.OFF_TRACK, game_time=101, magnitude=0.8)
    result = classifier.process([event], state)
    assert len(result) == 1
    assert result[0].type == IncidentType.ACCIDENT
    assert IncidentType.IMPACT not in result[0].modifiers
    state.game_time = 102
    assert classifier.process([event], state) == []

def test_offtrack_without_new_damage_is_not_accident():
    classifier = IncidentClassifier()
    state = frame(100, 100)
    state.drivers[0].dent_severity[0] = 2
    classifier.process([], state)
    state.game_time = 101
    event = Incident(driver_id=7, type=IncidentType.OFF_TRACK, game_time=101, magnitude=0.8)
    assert classifier.process([event], state) == []


def test_raw_impact_and_multicar_contact_without_consequences_are_not_accidents():
    c = IncidentClassifier()
    e = impact(100)
    e.magnitude = 4348
    e.involved_drivers = [8]
    assert c.process([e], frame(100, 150)) == []
    assert c.process([], frame(103, 150)) == []


def test_delayed_new_damage_confirms_pending_impact():
    from incidents.models import Severity
    c = IncidentClassifier()
    c.process([], frame(99, 150))
    e = impact(100)
    e.magnitude = 1000
    assert c.process([e], frame(100, 150)) == []
    state = frame(101, 100)
    state.drivers[0].dent_severity[0] = 2
    result = c.process([], state)
    assert len(result) == 1
    assert result[0].game_time == 100
    assert result[0].severity == Severity.MODERATE


def test_confirmed_spin_does_not_inherit_critical_sdk_magnitude():
    from incidents.models import Severity
    c = IncidentClassifier()
    events = confirmed_impact(100)
    events[0].magnitude = 2000
    assert c.process(events, frame(100, 100))[0].severity == Severity.MODERATE
