"""Conservative native accident promotion; physical magnitude remains unknown."""
import math
from incidents.models import Incident, IncidentType, Severity
from incidents.contact_evidence import assess_consequences

def build_native_accident(contact, slot, generation, group, evidence, live_time):
    if (slot is None or slot < 0 or generation is None or not contact.player.strip()
            or not math.isfinite(live_time) or not math.isfinite(contact.et)
            or not 3 <= live_time-contact.et <= 12
            or assess_consequences(evidence) != "physical_damage"):
        return None
    # Damage is evidence of consequences, not a measured force. Use a
    # conservative editorial classification and let existing filters decide.
    return Incident(type=IncidentType.ACCIDENT, severity=Severity.MODERATE,
                    driver_id=slot, driver_name=contact.player, game_time=contact.et,
                    description="LMU contact + new physical damage (estimated severity)",
                    active=False, replay_generation=generation,
                    native_confirmed=True, native_promoted=True, native_group=group,
                    native_first_et=contact.et, native_last_et=contact.et)


def preferred_contact_target(participants):
    """Shadow selection only: rank observed consequences, not collision force.

    Participants are (slot, name, evidence). Unknown and minor contacts
    cannot be proposed as replay candidates. Ties use a stable slot order.
    """
    ranks = {"physical_damage": 3, "speed_loss_with_spin": 2, "large_speed_loss": 1}
    candidates = []
    for slot, name, evidence in participants:
        if slot is None or slot < 0 or not name.strip() or evidence is None:
            continue
        consequence = assess_consequences(evidence)
        if consequence not in ranks:
            continue
        speed = evidence.get("speed_drop")
        speed = speed if isinstance(speed, (int, float)) and math.isfinite(speed) else 0
        score = (ranks[consequence], bool(evidence.get("new_detached_parts")),
                 bool(evidence.get("new_body_damage")), speed, -slot)
        candidates.append((score, dict(slot=slot, driver_name=name, consequence=consequence,
                                      eligible_by_damage=consequence == "physical_damage")))
    return max(candidates, key=lambda x: x[0])[1] if candidates else None
