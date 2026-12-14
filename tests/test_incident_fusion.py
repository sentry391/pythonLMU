from incidents.incident_fusion import add_incident, extend_contact
from incidents.models import Incident, IncidentType, Severity
from incidents.native_contacts import NativeContact

def physical():
    return Incident(type=IncidentType.ACCIDENT, driver_id=58, driver_name="Driver",
                    game_time=7867.8, replay_generation=3, severity=Severity.MODERATE,
                    magnitude=31.99, replay_priority=4)

def native():
    return Incident(type=IncidentType.IMPACT, driver_id=58, driver_name="Driver",
                    game_time=7867.88, replay_generation=3, native_unverified=True,
                    native_group=("single","driver","immovable"), native_last_et=7867.88)

def test_fusion_both_arrival_orders():
    for first, second in [(physical(),native()),(native(),physical())]:
        rows=[]
        add_incident(rows,first)
        assert add_incident(rows,second)
        assert len(rows)==1
        result=rows[0]
        assert result.native_confirmed and not result.native_unverified
        assert result.severity==Severity.MODERATE and result.magnitude==31.99
        assert result.game_time==7867.8 and result.replay_priority==4
        assert extend_contact(rows,NativeContact("Driver","Immovable",7872.82),
                              3,result.native_group)
        assert rows[0].native_last_et==7872.82

def test_fusion_rejects_wrong_session_identity_or_time():
    for field,value in [("replay_generation",4),("driver_name","Other"),
                        ("driver_id",61),("game_time",7870),("replay_generation",None)]:
        rows=[physical()]
        n=native()
        setattr(n,field,value)
        assert not add_incident(rows,n)
        assert len(rows)==2

def test_ambiguous_match_is_not_merged():
    rows=[physical(),physical()]
    assert not add_incident(rows,native())
    assert len(rows)==3


def test_display_recency_expires_without_mutating_incident():
    from incidents.incident_fusion import display_active
    inc = physical()
    assert display_active(inc, 7870)
    assert not display_active(inc, 7890)
    assert not display_active(inc, 7800)
    assert inc.active
