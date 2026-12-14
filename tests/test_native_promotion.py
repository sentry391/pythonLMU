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
