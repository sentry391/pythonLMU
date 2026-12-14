from incidents.incident_fusion import editorial_candidate, trim_incident_history
from incidents.models import Incident, IncidentType


def contact(label="pending"):
    return Incident(type=IncidentType.IMPACT, native_unverified=True,
                    native_evaluation=label)


def test_default_editorial_view_hides_unconfirmed_and_minor_contacts():
    for label in ("pending", "unknown", "no_strong_evidence", "large_speed_loss"):
        assert not editorial_candidate(contact(label))
    for label in ("physical_damage", "speed_loss_with_spin"):
        assert editorial_candidate(contact(label))
    assert editorial_candidate(Incident(type=IncidentType.ACCIDENT))


def test_technical_flood_never_evicts_editorial_history():
    accident = Incident(type=IncidentType.ACCIDENT)
    damage = contact("physical_damage")
    rows = [accident, damage] + [contact() for _ in range(500)]
    trim_incident_history(rows)
    assert len(rows) == 152
    assert rows[0] is accident and rows[1] is damage


def test_independent_quotas_preserve_order_and_keep_latest():
    a, b, c = [Incident(type=IncidentType.ACCIDENT, id=i) for i in range(3)]
    x, y = contact(), contact("unknown")
    rows = [a, x, b, y, c]
    trim_incident_history(rows, editorial_limit=2, technical_limit=1)
    assert rows == [b, y, c]
