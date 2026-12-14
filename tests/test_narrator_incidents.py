from incidents.models import Incident, IncidentType, Severity
from services.narrator_bridge import narrator_incidents

def test_recent_classified_accidents_only():
    inc = Incident(type=IncidentType.ACCIDENT, driver_id=7, driver_name="Driver",
        replay_generation=2, game_time=100, severity=Severity.SEVERE,
        magnitude=56.6, modifiers=[IncidentType.IMPACT])
    data=narrator_incidents([inc],2,105)
    assert data[0]["impactMagnitudeRaw"]==56.6
    assert data[0]["source"]=="SHM"
    inc.native_confirmed=True
    assert narrator_incidents([inc],2,106)[0]["eventId"]==data[0]["eventId"]
    assert narrator_incidents([inc],3,106)==[]
    assert narrator_incidents([inc],2,131)==[]
    inc.native_unverified=True
    assert narrator_incidents([inc],2,106)==[]

def test_estimated_severity_never_reports_raw_magnitude():
    inc=Incident(type=IncidentType.ACCIDENT, driver_id=7, driver_name="Driver",
        replay_generation=2, game_time=100, native_promoted=True,
        magnitude=1, modifiers=[IncidentType.IMPACT])
    item=narrator_incidents([inc],2,105)[0]
    assert item["severityEstimated"]
    assert item["source"]=="REST+damage"
    assert "impactMagnitudeRaw" not in item
