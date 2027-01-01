"""Read-only replay target validation using the coherent live REST cache."""
import re


def named_driver(value):
    name = str(value or "").strip()
    if not name or name.casefold() == "unknown" or re.fullmatch(r"slot\s*#?\s*-?\d+", name, re.I):
        return ""
    return name


def capture_incident_target(race_data, incident):
    """Freeze identity at detection, rather than relabelling an old slot."""
    frame = race_data.get_narrator_snapshot()
    expected = named_driver(getattr(incident, "driver_name", ""))
    slot = incident.driver_id
    incident.replay_generation = None
    incident.participants = ()
    if frame is not None:
        generation, _, _, rows = frame
        matches = [r for r in rows if r.slot_id == slot]
        if len(matches) == 1:
            row = matches[0]
            name = named_driver(row.driver_name)
            if name and not row.disconnected and not row.suspended and (not expected or expected == name):
                incident.driver_name = name
                from incidents.participants import standing_car
                incident.replay_generation = generation
                cars = [standing_car(row)]
                for partner in dict.fromkeys(incident.involved_drivers):
                    others = [r for r in rows if r.slot_id == partner]
                    if (partner >= 0 and partner != slot and len(others) == 1
                            and named_driver(others[0].driver_name)
                            and not others[0].disconnected and not others[0].suspended):
                        cars.append(standing_car(others[0]))
                incident.participants = tuple(cars)
                return
    incident.driver_name = expected or f"Slot {slot}"


def make_replay_target_validator(race_data):
    def validate(event):
        if event.driver_id < 0:
            return "invalid_slot" if event.requires_recorded_target else None
        frame = race_data.get_narrator_snapshot()
        if frame is None:
            return "target_data_unready"
        generation, _, _, rows = frame
        if event.target_generation is not None and event.target_generation != generation:
            return "target_session_changed"
        matches = [r for r in rows if r.slot_id == event.driver_id]
        if len(matches) != 1:
            return "target_missing_or_ambiguous"
        row = matches[0]
        if row.disconnected or row.suspended:
            return "target_disconnected"
        name = named_driver(row.driver_name)
        if not name:
            return "target_unnamed"
        expected = named_driver(event.driver_name)
        if event.requires_recorded_target and (not expected or event.target_generation is None):
            return "target_not_recorded"
        if expected and expected != name:
            return "target_identity_changed"
        event.driver_name = name
        event.target_generation = generation
        return None
    return validate


def native_manual_replay_reason(incident, frame, max_depth, lead_in):
    """Manual review is independent of severity; verify identity and time bounds.

    Native timestamps are still experimental, so this is not proof of cursor
    alignment. Never silently clamp an expired contact to different footage.
    """
    import math
    if frame is None:
        return "target_data_unready"
    generation, _, session, rows = frame
    if incident.replay_generation is None or incident.replay_generation != generation:
        return "target_session_changed"
    name = named_driver(incident.driver_name)
    matches = [r for r in rows if r.slot_id == incident.driver_id]
    if incident.driver_id < 0 or len(matches) != 1 or not name:
        return "target_not_recorded"
    row = matches[0]
    if row.disconnected or row.suspended or named_driver(row.driver_name) != name:
        return "target_identity_changed"
    et = incident.game_time
    live = session.current_event_time
    if not all(math.isfinite(x) for x in (et, live, max_depth, lead_in)):
        return "invalid_clock"
    if et <= 0 or live < et:
        return "contact_not_reached"
    if max(0.0, et-max(0.0, lead_in)) < max(0.0, live-max_depth):
        return "outside_history"
    return None
