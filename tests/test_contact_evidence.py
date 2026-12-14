from incidents.contact_evidence import ContactEvidence
from incidents.models import GameState, DriverInfo

def frame(t, speed, dents, name="Driver", detached=False):
    return GameState(game_time=t, game_phase=5, session="RACE", track_name="Spa",
        drivers=[DriverInfo(id=7, name=name, speed=speed, dent_severity=dents,
                            has_detached_parts=detached)])

def test_new_damage_and_speed_loss():
    e = ContactEvidence()
    e.observe(frame(99, 150, [0]*8))
    e.observe(frame(101, 30, [2]+[0]*7, detached=True))
    result=e.assess(7,"Driver",100)
    assert result["new_body_damage"] and result["new_detached_parts"]
    assert result["speed_drop"] == 120

def test_old_damage_not_new_and_identity_checked():
    e=ContactEvidence()
    e.observe(frame(99, 150, [2]*8))
    e.observe(frame(101, 140, [2]*8))
    assert not e.assess(7,"Driver",100)["new_body_damage"]
    assert e.assess(7,"Other",100)["status"] == "insufficient"
    e.clear()
    assert e.assess(7,"Driver",100)["status"] == "stale"

def test_time_rewind_clears_previous_samples():
    e=ContactEvidence()
    e.observe(frame(99,150,[0]*8))
    e.observe(frame(101,30,[2]*8))
    e.observe(frame(98,150,[0]*8))
    assert e.assess(7,"Driver",100)["status"] == "insufficient"


def test_missing_history_reports_reason_and_bounds():
    e=ContactEvidence()
    e.observe(frame(101,140,[0]*8))
    result=e.assess(7,"Driver",100)
    assert result["reason"]=="missing_before"
    assert result["samples_before"]==0 and result["samples_after"]==1
    assert result["history_start_et"]==101
