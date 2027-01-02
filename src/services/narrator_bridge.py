"""Read-only local NarradorLMU protocol v1. No simulator requests."""
import math
import uuid


def optional_fields(source, fields):
    """Only copy finite measurements and plain text from the cached LMU frame."""
    result = {}
    for key, attr in fields.items():
        value = getattr(source, attr, None)
        if isinstance(value, str) and value.strip():
            result[key] = value.strip()[:100]
        elif type(value) in (int, float) and math.isfinite(value):
            result[key] = value
    return result


CAR_FIELDS = {
    "carNumber": "display_car_number", "estimatedLapTime": "estimated_lap_time",
    "timeIntoLap": "time_into_lap", "currentSectorTime1": "current_sector_time_1",
    "bestSectorTime1": "best_sector_time_1", "currentSectorTime2": "current_sector_time_2",
    "lastSectorTime2": "last_sector_time_2",
    "totalPitStops": "total_pit_stops", "lastPitStopTime": "last_pit_stop_time",
    "penalties": "penalties", "frontCompound": "tire_compound_name_front",
    "rearCompound": "tire_compound_name_rear", "tyreCompound": "actual_tyre_compound",
    "frontWear": "tire_wear_front", "rearWear": "tire_wear_rear",
    "lapDistance": "lap_distance", "pitState": "pit_status",
}
SESSION_FIELDS = {
    "maxTime": "max_time", "remaining": "time_remaining_in_game_phase", "endEventTime": "end_event_time",
    "numberOfVehicles": "number_of_vehicles", "trackLength": "lap_distance",
}


def weather_fields(session):
    raw = getattr(session, "narrator_conditions", None) or {}
    result = {}
    for key in ("raining", "averagePathWetness", "minPathWetness", "maxPathWetness",
                "ambientTemp", "trackTemp"):
        value = raw.get(key)
        if type(value) in (int, float) and math.isfinite(value):
            result[key] = value
    for key, attr in (("ambientTemp", "ambient_temp"), ("trackTemp", "track_temp")):
        value = getattr(session, attr, None)
        if key not in raw and type(value) in (int, float) and value and math.isfinite(value):
            result[key] = value
    wind = getattr(session, "wind_speed", None)
    speed = wind.get("velocity") if isinstance(wind, dict) else None
    if type(speed) in (int, float) and 0 <= speed <= 250/3.6:
        result["windKmh"] = speed * 3.6
    return result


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
            car.update(optional_fields(r, CAR_FIELDS))
            if getattr(r, "forced_pit_stop", False) is True:
                car["forcedPitStop"] = True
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
        extra = optional_fields(session, SESSION_FIELDS)
        extra.update(weather_fields(session))
        return dict(result, status="live", generation=generation, age_s=age,
                    session=dict(session=session.session, trackName=session.track_name,
                                 currentEventTime=session.current_event_time,
                                 startEventTime=session.start_event_time,
                                 gamePhase=session.game_phase,
                                 yellowFlagState=session.yellow_flag_state, **extra),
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
        if len(inc.participants) > 1:
            item["participants"] = [car.payload() for car in inc.participants]
        if not inc.native_promoted and math.isfinite(inc.magnitude) and inc.magnitude > 0:
            # Only a genuine impact modifier justifies reporting raw SDK magnitude.
            if IncidentType.IMPACT in inc.modifiers:
                item["impactMagnitudeRaw"] = inc.magnitude
        result.append(item)
    return sorted(result, key=lambda x:x["eventTime"])[-20:]
