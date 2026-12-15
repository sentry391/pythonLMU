"""Offline regression tests for observed incident consequences."""
from narrador_lmu.incident_news import IncidentConsequences


def frame(memory, t, swapped=False, incident=False, generation=1, green=True, pit=False):
    cars = [
        dict(slotId=1, driverName='Driver A', carClass='GT3', position=2 if swapped else 1, vehicleName='Car A', pitting=pit, inGarageStall=False),
        dict(slotId=2, driverName='Driver B', carClass='GT3', position=1 if swapped else 2, vehicleName='Car B'),
    ]
    rows = [dict(eventId='incident-a', driverName='Driver A', slotId=1,
                 eventTime=106, severity='SEVERE', severityEstimated=False,
                 source='SHM')] if incident else []
    result = memory.observe(('test', generation), dict(session='RACE1',
        trackName='Spa', currentEventTime=t, gamePhase=5 if green else 6,
        _bridge_incidents=rows), cars)
    memory.test_pit = memory.observe_pits(cars, t)
    return result


def seed(m):
    frame(m, 100)
    frame(m, 103)
    assert frame(m, 106, swapped=True, incident=True) is None
    assert frame(m, 109, swapped=True, incident=True) is None
    assert frame(m, 112, swapped=True, incident=True) is None
    assert frame(m, 115, swapped=True, incident=True) is None


def test_confirmed_loss_and_expiry():
    m = IncidentConsequences()
    seed(m)
    result = frame(m, 118, swapped=True, incident=True)
    assert result is not None
    key, before, after = result
    assert key[0] == 1
    assert (before, after) == (1, 2)
    m.mark_shown(key, 118, after)
    for t in (121, 124, 127):
        assert frame(m, t, swapped=True, incident=True) == result
    assert frame(m, 130, swapped=True, incident=True) is None


def test_no_preincident_history_no_loss_claim():
    m = IncidentConsequences()
    for t in (106, 109, 112, 115, 118):
        assert frame(m, t, swapped=True, incident=True) is None


def test_generation_change_invalidates_history():
    m = IncidentConsequences()
    seed(m)
    assert frame(m, 118, swapped=True, incident=True, generation=2) is None


def test_replay_reset_discards_old_evidence():
    m = IncidentConsequences()
    seed(m)
    m.reset()
    assert frame(m, 118, swapped=True, incident=True) is None


def test_recovered_position_not_reported_as_loss():
    m = IncidentConsequences()
    seed(m)
    assert frame(m, 118, incident=True) is None
    assert frame(m, 121, incident=True) is None


def test_frozen_clock_cannot_confirm_loss():
    m = IncidentConsequences()
    seed(m)
    assert frame(m, 118, swapped=True, incident=True) is not None
    assert frame(m, 118, swapped=True, incident=True) is None


def test_replay_preserves_baseline_but_requires_fresh_confirmation():
    m = IncidentConsequences()
    seed(m)
    m.pause_for_replay('test')
    m.pause_for_replay('test')
    assert frame(m, 140, swapped=True) is None
    result = frame(m, 143, swapped=True)
    assert result is not None
    assert result[1:] == (1, 2)


def test_replay_generation_change_discards_baseline():
    m = IncidentConsequences()
    seed(m)
    m.pause_for_replay('test')
    assert frame(m, 140, swapped=True, generation=2) is None
    assert frame(m, 143, swapped=True, generation=2) is None


def test_replay_excessive_gap_discards_baseline():
    m = IncidentConsequences()
    seed(m)
    m.pause_for_replay('test')
    assert frame(m, 206, swapped=True) is None
    assert frame(m, 209, swapped=True) is None


def test_replay_other_instance_discards_baseline():
    m = IncidentConsequences()
    seed(m)
    m.pause_for_replay('other')
    assert frame(m, 140, swapped=True) is None
    assert frame(m, 143, swapped=True) is None


def test_contextual_pit_entry_and_exit():
    m = IncidentConsequences()
    seed(m)
    frame(m, 118, swapped=True, pit=True)
    assert m.test_pit is None
    frame(m, 121, swapped=True, pit=True)
    assert m.test_pit[1] == 'entry'
    frame(m, 124, swapped=True)
    assert m.test_pit is None
    frame(m, 127, swapped=True)
    assert m.test_pit[1] == 'exit'


def test_pit_without_incident_has_no_context():
    m = IncidentConsequences()
    for t, pit in ((100, False), (103, False), (106, True), (109, True)):
        frame(m, t, pit=pit)
        assert m.test_pit is None


def test_pit_transition_requires_advancing_clock():
    m = IncidentConsequences()
    seed(m)
    frame(m, 118, swapped=True, pit=True)
    frame(m, 118, swapped=True, pit=True)
    assert m.test_pit is None
