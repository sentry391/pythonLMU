from incidents.native_contacts import NativeContact
from incidents.native_promotion import build_native_accident
from incidents.replay_manager import ReplayManager, ReplayIncidentEvent

def test_promotion_requires_new_damage_and_fresh_clock():
    c=NativeContact("Driver","Immovable",100)
    e={"status":"observed","contact_et":100,"before_et":99.8,"after_et":102.8,
       "new_body_damage":True}
    inc=build_native_accident(c,7,1,("single","driver","immovable"),e,104)
    assert inc.native_promoted and inc.magnitude==0
    assert build_native_accident(c,7,1,(),e,120) is None
    assert build_native_accident(c,7,1,(),dict(e,new_body_damage=False,speed_drop=100),104) is None

def test_automatic_correlated_duplicate():
    m=ReplayManager()
    for t in (100,103):
        m.queue_incident(ReplayIncidentEvent(driver_id=7,driver_name="Driver",
            game_time=t,target_generation=1,requires_recorded_target=True))
    assert len(m.get_queue())==1
    m.queue_incident(ReplayIncidentEvent(driver_id=7,driver_name="Driver",
        game_time=103,target_generation=2,requires_recorded_target=True))
    assert len(m.get_queue())==2


def test_shadow_target_prefers_damage_over_speed_loss():
    from incidents.native_promotion import preferred_contact_target
    base = dict(status="observed", contact_et=100, before_et=99.8, after_et=102.8)
    a = dict(base, speed_drop=140)
    b = dict(base, new_body_damage=True, speed_drop=20)
    result = preferred_contact_target([(7, "A", a), (8, "B", b)])
    assert result["slot"] == 8 and result["eligible_by_damage"]
    assert preferred_contact_target([(7, "A", a)])["eligible_by_damage"] is False
    assert preferred_contact_target([(7, "A", dict(base, speed_drop=10))]) is None


def test_shadow_target_is_stable_across_reciprocal_order_and_unknown_data():
    from incidents.native_promotion import preferred_contact_target
    e = dict(status="observed", contact_et=100, before_et=99.8, after_et=102.8,
             new_body_damage=True)
    rows = [(8, "B", e), (7, "A", e)]
    assert preferred_contact_target(rows) == preferred_contact_target(list(reversed(rows)))
    assert preferred_contact_target(rows)["slot"] == 7
    assert preferred_contact_target([(8, "B", None)]) is None
