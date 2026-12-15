"""Conservative display-only fusion of native and physical accident records."""
from dataclasses import replace
import math
from incidents.models import IncidentType


def _same_driver(a, b):
    return (a.replay_generation is not None
            and a.replay_generation == b.replay_generation
            and a.driver_id >= 0 and a.driver_id == b.driver_id
            and bool(a.driver_name.strip())
            and a.driver_name.strip().casefold() == b.driver_name.strip().casefold())


def _matches(physical, native):
    return (physical.type == IncidentType.ACCIDENT and not physical.native_unverified
            and native.native_unverified and _same_driver(physical, native)
            and math.isfinite(physical.game_time) and math.isfinite(native.game_time)
            and abs(physical.game_time-native.game_time) <= 1.0)


def _merge(physical, native):
    # Preserve the physical classification, time, identity, score and replay policy.
    return replace(physical, native_confirmed=True, native_group=native.native_group,
                   native_first_et=native.game_time,
                   native_last_et=max(physical.native_last_et, native.native_last_et))


def add_incident(rows, incident):
    """Update the list under its owner's lock, regardless of arrival order."""
    if incident.native_unverified:
        matches = [i for i, row in enumerate(rows) if _matches(row, incident)]
        if len(matches) == 1:
            i = matches[0]
            rows[i] = _merge(rows[i], incident)
            return True
    elif incident.type == IncidentType.ACCIDENT:
        matches = [i for i, row in enumerate(rows) if _matches(incident, row)]
        if len(matches) == 1:
            i = matches[0]
            rows[i] = _merge(incident, rows[i])
            return True
    rows.append(incident)
    return False


def extend_contact(rows, contact, generation, group):
    """Extend only the latest matching episode, never change replay eligibility."""
    for i in range(len(rows)-1, -1, -1):
        row = rows[i]
        if (row.replay_generation == generation and row.native_group == group
                and (row.native_unverified or row.native_confirmed)
                and 0 <= contact.et-row.native_last_et <= 5):
            description = row.description
            if row.native_unverified:
                description = f"LMU: {contact.player} / {contact.contact_with} (multiple contacts; unverified)"
            rows[i] = replace(row, native_last_et=contact.et, description=description)
            return True
    return False


def display_active(incident, session_time):
    """Display recency, not a claim that the vehicle is still crashing."""
    if not incident.active or not math.isfinite(session_time):
        return False
    last = max(incident.game_time, incident.native_last_et)
    return math.isfinite(last) and 0 <= session_time-last <= 10.0


# Strongest observed consequence wins within a grouped contact episode.
_EVALUATION_RANK = {"pending": 0, "unknown": 1, "no_strong_evidence": 2,
                    "large_speed_loss": 3, "speed_loss_with_spin": 4,
                    "physical_damage": 5}


def apply_contact_evaluation(rows, contact, generation, group, consequence):
    """Update display metadata only, never promote a replay target."""
    if consequence not in _EVALUATION_RANK or not group or generation is None:
        return False
    matches = [i for i, row in enumerate(rows)
               if row.native_unverified and row.replay_generation == generation
               and row.native_group == group
               and row.game_time <= contact.et <= row.native_last_et]
    if len(matches) != 1:
        return False
    i = matches[0]
    row = rows[i]
    if _EVALUATION_RANK[consequence] >= _EVALUATION_RANK.get(row.native_evaluation, 0):
        rows[i] = replace(row, native_evaluation=consequence)
    return True


def contact_evaluation_label(incident):
    return {"pending": "Pending", "unknown": "Unverified",
            "no_strong_evidence": "Evaluated", "large_speed_loss": "Speed loss",
            "speed_loss_with_spin": "Spin candidate",
            "physical_damage": "Damage observed"}.get(incident.native_evaluation, "Unverified")


def editorial_candidate(incident):
    """Only classified accidents belong to the broadcast incident list."""
    return not incident.native_unverified and incident.type == IncidentType.ACCIDENT


def native_review_candidate(incident):
    """Auxiliary evidence, never automatic replay authority.

    Speed loss alone can be ordinary braking. Require corroborated spin or
    substantial physical damage before offering optional manual review.
    """
    return (incident.native_unverified
            and incident.native_evaluation in ("physical_damage", "speed_loss_with_spin"))


def trim_incident_history(rows, editorial_limit=50, technical_limit=150):
    """Independent quotas: minor contacts cannot evict useful incidents."""
    editorial = technical = 0
    kept = []
    for row in reversed(rows):
        if editorial_candidate(row):
            if editorial >= editorial_limit:
                continue
            editorial += 1
        else:
            if technical >= technical_limit:
                continue
            technical += 1
        kept.append(row)
    rows[:] = reversed(kept)
