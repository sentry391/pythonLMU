"""Read-only local NarradorLMU protocol v1. No simulator requests."""
import math
import uuid


def make_narrator_provider(race_data, live_allowed, replay_snapshot=None, incident_snapshot=None):
    instance = uuid.uuid4().hex

    def snapshot():
        result = {"schema": "narrador.lmu.v1", "instance": instance, "status": "waiting"}
        if not live_allowed():
            replay = replay_snapshot() if replay_snapshot is not None else None
            if replay is not None and not live_allowed():
                return dict(result, status="replay", replay=replay)
            return dict(result, status="not_live")
        frame = race_data.get_narrator_snapshot()
        if frame is None:
            return result
        generation, age, session, rows = frame
        if session is None or not rows:
            return result
        cars = []
        for r in rows:
            car = dict(slotId=r.slot_id, driverName=r.driver_name,
                       carClass=r.car_class, position=r.position,
                       lapsCompleted=r.laps_completed, bestLapTime=r.best_lap_time,
                       lastLapTime=r.last_lap_time, pitting=r.pitting,
                       inGarageStall=r.in_garage_stall, disconnected=r.disconnected,
                       suspended=r.suspended, finishStatus=r.finish_status,
                       underYellow=r.under_yellow, lapsBehindNext=r.laps_behind_next,
                       lapsBehindLeader=r.laps_behind_leader,
                       timeBehindLeader=r.time_behind_leader,
                       timeBehindNext=r.time_behind_next,
                       vehicleName=r.vehicle_name, focus=r.is_focused is True,
                       hasFocus=r.has_focus is True)
            v = r.ve_fraction
            if (r.ve_available and isinstance(v, (int, float))
                    and not isinstance(v, bool) and math.isfinite(v) and 0 <= v <= 1):
                car["veFraction"] = v
            fuel = r.fuel_fraction
            if (r.fuel_available and type(fuel) in (int, float)
                    and math.isfinite(fuel) and 0 < fuel <= 1):
                car['fuelFraction'] = fuel
            cars.append(car)
        incidents = []
        if incident_snapshot is not None:
            incidents = narrator_incidents(incident_snapshot(), generation, session.current_event_time)
        if not live_allowed() or race_data.control_generation() != generation:
            return dict(result, status="not_live")
        return dict(result, status="live", generation=generation, age_s=age,
                    session=dict(session=session.session, trackName=session.track_name,
                                 currentEventTime=session.current_event_time,
                                 startEventTime=session.start_event_time,
                                 gamePhase=session.game_phase,
                                 yellowFlagState=session.yellow_flag_state,
                                 raining=getattr(session, "raining", 0.0),
                                 pathWetness=getattr(session, "average_path_wetness", 0.0)),
                    standings=cars, **({"incidents": incidents} if incident_snapshot is not None else {}))

    return snapshot


def narrator_incidents(rows, generation, live_time):
    """Expose recent classified accidents only; no guesses about impact units."""
    from incidents.models import IncidentType
    import hashlib
    if not math.isfinite(live_time):
        return []
    result = []
    for inc in rows:
        if (inc.type != IncidentType.ACCIDENT or inc.native_unverified
                or inc.replay_generation != generation or inc.driver_id < 0
                or not inc.driver_name.strip() or not math.isfinite(inc.game_time)
                or not 0 <= live_time-inc.game_time <= 30):
            continue
        identity = f"{generation}:{inc.driver_id}:{inc.driver_name.casefold()}:{inc.game_time:.6f}"
        item = dict(eventId=hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24],
                    slotId=inc.driver_id, driverName=inc.driver_name,
                    eventTime=inc.game_time, severity=inc.severity.name,
                    severityEstimated=inc.native_promoted,
                    source="REST+damage" if inc.native_promoted else
                           "REST+SHM" if inc.native_confirmed else "SHM",
                    involvedSlots=list(inc.involved_drivers))
        if not inc.native_promoted and math.isfinite(inc.magnitude) and inc.magnitude > 0:
            # Only a genuine impact modifier justifies reporting raw SDK magnitude.
            if IncidentType.IMPACT in inc.modifiers:
                item["impactMagnitudeRaw"] = inc.magnitude
        result.append(item)
    return sorted(result, key=lambda x:x["eventTime"])[-20:]
