from incidents.incident_fusion import editorial_candidate, native_review_candidate, trim_incident_history
from incidents.models import Incident, IncidentType


def contact(label="pending"):
    return Incident(type=IncidentType.IMPACT, native_unverified=True,
                    native_evaluation=label)


def test_default_editorial_view_hides_unconfirmed_and_minor_contacts():
    for label in ("pending", "unknown", "no_strong_evidence", "large_speed_loss"):
        assert not editorial_candidate(contact(label))
    for label in ("physical_damage", "speed_loss_with_spin"):
        assert not editorial_candidate(contact(label))
        assert native_review_candidate(contact(label))
    for label in ("pending", "unknown", "no_strong_evidence", "large_speed_loss"):
        assert not native_review_candidate(contact(label))
    assert editorial_candidate(Incident(type=IncidentType.ACCIDENT))


def test_technical_flood_never_evicts_editorial_history():
    accident = Incident(type=IncidentType.ACCIDENT)
    damage = contact("physical_damage")
    rows = [accident, damage] + [contact() for _ in range(500)]
    trim_incident_history(rows)
    assert len(rows) == 151
    assert rows[0] is accident


def test_independent_quotas_preserve_order_and_keep_latest():
    a, b, c = [Incident(type=IncidentType.ACCIDENT, id=i) for i in range(3)]
    x, y = contact(), contact("unknown")
    rows = [a, x, b, y, c]
    trim_incident_history(rows, editorial_limit=2, technical_limit=1)
    assert rows == [b, y, c]


def test_repeat_last_skips_all_native_only_contacts():
    import threading
    from types import SimpleNamespace
    from unittest.mock import Mock
    from main_imgui import BroadcastBackend
    accident = Incident(type=IncidentType.ACCIDENT)
    backend = SimpleNamespace(_incidents_lock=threading.Lock(),
        _incidents=[accident, contact("physical_damage"), contact("no_strong_evidence")],
        replay_incident=Mock())
    BroadcastBackend.force_replay_last(backend)
    backend.replay_incident.assert_called_once_with(accident)


def test_minor_native_contact_replay_rejected_before_target_validation():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from main_imgui import BroadcastBackend
    backend = SimpleNamespace(_mock=True, replay_manager=Mock())
    BroadcastBackend.replay_incident(backend, contact("no_strong_evidence"))
    assert not backend.replay_manager.mock_calls
    assert "sin consecuencias" in backend.last_status
