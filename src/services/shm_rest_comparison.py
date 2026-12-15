"""Read-only comparison of near-coincident live scoring data.

A disagreement is evidence to investigate, not proof either source is wrong.
No names, credentials or REST payloads are persisted by this diagnostic.
"""
import math
from collections import Counter
from models.driver_identity import driver_identity
from models.class_mapper import ClassMapper


def compare_sources(standings, session, frame):
    if not standings or session is None or frame is None:
        return {"status": "unavailable"}
    et = session.current_event_time
    if not math.isfinite(et) or not math.isfinite(frame.game_time):
        return {"status": "invalid_clock"}
    delta = abs(et-frame.game_time)
    if (delta > .75 or frame.track_name.strip().casefold() != session.track_name.strip().casefold()
            or frame.game_phase != session.game_phase):
        return {"status": "not_aligned", "clock_delta_s": round(delta, 3)}
    rest = [r for r in standings if not r.disconnected and not r.suspended
            and ClassMapper.normalize(r.car_class) != "PaceCar"]
    shm = [d for d in frame.drivers if not d.is_pace_car]
    if (len({r.slot_id for r in rest}) != len(rest) or
            len({d.id for d in shm}) != len(shm)):
        return {"status": "ambiguous_slots"}
    by_slot = {d.id: d for d in shm}
    counts = Counter()
    mismatches = []
    for row in rest:
        d = by_slot.get(row.slot_id)
        if d is None:
            counts["missing_shm"] += 1
            continue
        if not row.driver_name or not d.name or driver_identity(row.driver_name) != driver_identity(d.name):
            counts["identity_mismatch"] += 1
            continue
        counts["matched"] += 1
        fields = []
        checks = (
            ("position", row.position, d.position, 0, True),
            ("laps", row.laps_completed, d.laps_completed, 0, False),
            ("best_lap", row.best_lap_time, d.best_lap_time, .01, True),
            ("last_lap", row.last_lap_time, d.last_lap_time, .01, True),
            ("gap_next", row.time_behind_next, d.gap_next, .5, True),
            ("gap_leader", row.time_behind_leader, d.gap_leader, .5, True),
        )
        for field, a, b, tol, positive in checks:
            if (not all(isinstance(v,(int,float)) and math.isfinite(v) for v in (a,b))
                    or positive and (a <= 0 or b <= 0)):
                counts[field+"_unavailable"] += 1
                continue
            counts[field+"_compared"] += 1
            if abs(a-b) > tol:
                counts[field+"_different"] += 1
                fields.append(field)
        if ClassMapper.normalize(row.car_class) != ClassMapper.normalize(d.car_class):
            counts["class_different"] += 1
            fields.append("class")
        if fields and len(mismatches) < 10:
            mismatches.append({"slot": row.slot_id, "fields": fields})
    return {"status": "observed", "clock_delta_s": round(delta, 3),
            "rest_rows": len(rest), "shm_rows": len(shm),
            "shm_only": len(set(by_slot)-{r.slot_id for r in rest}),
            "counts": dict(counts), "mismatches": mismatches}
