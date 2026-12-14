from incidents.models import Incident, IncidentType
from incidents.native_contacts import NativeContact
from incidents.incident_fusion import apply_contact_evaluation, contact_evaluation_label


def test_evaluation_changes_display_without_promoting_contact():
    group = ("single", "driver", "immovable")
    row = Incident(type=IncidentType.IMPACT, driver_id=7, driver_name="Driver",
                   game_time=100, native_last_et=104, replay_generation=1,
                   native_unverified=True, native_group=group)
    rows = [row]
    contact = NativeContact("Driver", "Immovable", 102)
    assert apply_contact_evaluation(rows, contact, 1, group, "speed_loss_with_spin")
    assert contact_evaluation_label(rows[0]) == "Spin candidate"
    assert rows[0].native_unverified and rows[0].type == IncidentType.IMPACT
    assert apply_contact_evaluation(rows, contact, 1, group, "no_strong_evidence")
    assert rows[0].native_evaluation == "speed_loss_with_spin"
    assert not apply_contact_evaluation(rows, contact, 2, group, "physical_damage")
    assert not apply_contact_evaluation(rows, NativeContact("Driver", "Immovable", 110),
                                        1, group, "physical_damage")
