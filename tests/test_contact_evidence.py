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


def test_contact_speed_loss_with_spin_is_distinct_from_braking():
    from incidents.contact_evidence import assess_consequences
    from incidents import config as C
    e = ContactEvidence()
    e.observe(frame(99.9, 170, [0]*8))
    for t in (100.3, 100.6, 102.5):
        f = frame(t, 60, [0]*8)
        f.drivers[0].yaw_rate = C.SPIN_YAW_RATE_SEMI
        e.observe(f)
    result = e.assess(7, "Driver", 100)
    assert assess_consequences(result) == "speed_loss_with_spin"
    assert assess_consequences(dict(result, spin_samples_after=0)) == "large_speed_loss"
    assert assess_consequences(dict(result, baseline_abs_yaw=C.SPIN_YAW_RATE_SEMI)) == "large_speed_loss"


def test_history_retained_by_session_time_not_only_frame_count():
    e = ContactEvidence()
    for i in range(400):
        e.observe(frame(100+i/40, 120, [0]*8))
    assert e.assess(7, "Driver", 103)["status"] == "observed"


def test_sporting_consequence_uses_class_not_overall_position():
    from incidents.models import Category
    e = ContactEvidence()
    for et, overall, rank in ((99.8, 24, 1), (102.8, 27, 3)):
        f = frame(et, 100, [0]*8)
        d = f.drivers[0]
        d.category = Category.HYPERCAR
        d.position = overall
        d.position_class = rank
        e.observe(f)
    result = e.assess(7, "Driver", 100)["sporting_consequence"]
    assert result["class_positions_lost"] == 2
    assert result["leader_lost_position"]
    assert result["attribution"] == "unverified"


def test_sporting_consequence_rejects_missing_rank_or_changed_category():
    from incidents.models import Category
    from incidents.contact_evidence import Sample, sporting_consequence
    from dataclasses import replace
    a = Sample(99.8, 100, (), False, 0, 24, 1, Category.HYPERCAR)
    b = replace(a, et=102.8, class_position=0)
    assert sporting_consequence(a, b, 100)["status"] == "unknown"
    b = replace(a, et=102.8, category=Category.UNKNOWN)
    assert sporting_consequence(a, b, 100)["status"] == "unknown"
    b = replace(a, et=100.1)
    assert sporting_consequence(a, b, 100)["status"] == "unknown"
    b = replace(a, et=102.8, overall_position=25)
    assert sporting_consequence(a, b, 100)["class_positions_lost"] == 0


def test_slot_reset_invalidates_prior_physical_identity():
    e = ContactEvidence()
    e.observe(frame(99.5, 170, [0]*8))
    f = frame(101, 30, [2]*8)
    f.slot_resets = [7]
    e.observe(f)
    result = e.assess(7, "Driver", 100)
    assert result["status"] == "insufficient"
    assert result["reason"] == "missing_before"


def test_short_read_gap_preserves_contact_history(monkeypatch):
    from incidents import contact_evidence
    clock = [10.0]
    monkeypatch.setattr(contact_evidence.time, "monotonic", lambda: clock[0])
    e = ContactEvidence()
    e.observe(frame(99.9, 170, [0]*8))
    clock[0] += .1
    e.note_missing_frame()
    clock[0] += .1
    e.observe(frame(100.1, 30, [2]*8))
    result = e.assess(7, "Driver", 100)
    assert result["status"] == "observed"
    assert result["new_body_damage"]


def test_long_read_gap_discards_contact_history(monkeypatch):
    from incidents import contact_evidence
    clock = [10.0]
    monkeypatch.setattr(contact_evidence.time, "monotonic", lambda: clock[0])
    for notify in (True, False):
        e = ContactEvidence()
        e.observe(frame(99.9, 170, [0]*8))
        clock[0] += .6
        if notify:
            e.note_missing_frame()
        e.observe(frame(100.5, 30, [2]*8))
        result = e.assess(7, "Driver", 100)
        assert result["status"] == "insufficient"
        assert result["reason"] == "missing_before"
