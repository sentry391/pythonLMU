"""Read-only local NarradorLMU protocol v1. No simulator requests."""
import math
import uuid


def make_narrator_provider(race_data, live_allowed, replay_snapshot=None):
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
            cars.append(car)
        if not live_allowed() or race_data.control_generation() != generation:
            return dict(result, status="not_live")
        return dict(result, status="live", generation=generation, age_s=age,
                    session=dict(session=session.session, trackName=session.track_name,
                                 currentEventTime=session.current_event_time,
                                 startEventTime=session.start_event_time,
                                 gamePhase=session.game_phase,
                                 yellowFlagState=session.yellow_flag_state),
                    standings=cars)

    return snapshot
