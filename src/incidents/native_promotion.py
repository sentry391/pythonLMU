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
