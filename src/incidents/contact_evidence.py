"""Bounded live physical evidence around native contact timestamps."""
from collections import deque
from incidents import config as C
from incidents.models import Category
from dataclasses import dataclass
import math
from models.driver_identity import driver_identity
import threading
import time


@dataclass(frozen=True)
class Sample:
    et: float
    speed: float
    dents: tuple
    detached: bool
    yaw: float
    overall_position: int
    class_position: int
    category: Category


class ContactEvidence:
    MAX_READ_GAP = 0.5

    def __init__(self):
        self._lock = threading.Lock()
        self._frames = deque(maxlen=600)
        self._key = None

    def clear(self):
        with self._lock:
            self._frames.clear()
            self._key = None

    def note_missing_frame(self):
        """Keep history across a brief read miss, but never across a long gap."""
        with self._lock:
            if self._frames and time.monotonic() - self._frames[-1][0] > self.MAX_READ_GAP:
                self._frames.clear()
                self._key = None

    def observe(self, state):
        et = state.game_time
        if not math.isfinite(et) or state.game_phase != 5:
            self.clear()
            return
        key = (state.session, state.track_name)
        rows = {(d.id, driver_identity(d.name)): Sample(
            et, d.speed, tuple(d.dent_severity), d.has_detached_parts, d.yaw_rate,
            d.position, d.position_class, d.category)
            for d in state.drivers if d.name and not d.is_pitting
            and not d.in_garage_stall and not d.is_pace_car}
        with self._lock:
            if key != self._key or (self._frames and (et < self._frames[-1][1]
                    or time.monotonic() - self._frames[-1][0] > self.MAX_READ_GAP)):
                self._frames.clear()
            self._key = key
            # A reused slot is a new physical identity even if the driver name
            # matches. Remove only that slot's prior evidence, preserving others.
            resets = set(state.slot_resets or ())
            if resets:
                for _, _, old_rows in self._frames:
                    for identity in tuple(old_rows):
                        if identity[0] in resets:
                            del old_rows[identity]
            if self._frames and et == self._frames[-1][1]:
                return
            self._frames.append((time.monotonic(), et, rows))
            while self._frames and et - self._frames[0][1] > 15.0:
                self._frames.popleft()

    def assess(self, slot, name, et):
        if slot is None or not name or not math.isfinite(et):
            return {"status": "unresolved"}
        with self._lock:
            frames = [(wall, t, rows.copy()) for wall, t, rows in self._frames]
        if not frames or time.monotonic() - frames[-1][0] > 1.5:
            return {"status": "stale"}
        key = (slot, driver_identity(name))
        before = [rows[key] for _, t, rows in frames if et-2 <= t < et and key in rows]
        after = [rows[key] for _, t, rows in frames if et <= t <= et+3 and key in rows]
        if not before or not after:
            return {"status": "insufficient", "reason": "missing_before" if not before else "missing_after",
                    "samples_before": len(before), "samples_after": len(after),
                    "history_start_et": frames[0][1], "history_end_et": frames[-1][1]}
        baseline = before[-1]

        new_dent = any(any(b > a and b >= 2 for a,b in zip(baseline.dents,s.dents))
                       for s in after)
        detached = not baseline.detached and any(s.detached for s in after)
        speeds = [s.speed for s in after if math.isfinite(s.speed)]
        drop = max(0.0, baseline.speed-min(speeds)) if speeds and math.isfinite(baseline.speed) else None
        return {"status": "observed", "new_body_damage": new_dent,
                "new_detached_parts": detached, "speed_drop": drop,
                "before_et": baseline.et, "after_et": after[-1].et,
                "contact_et": et, "samples_before": len(before), "samples_after": len(after),
                "sporting_consequence": sporting_consequence(baseline, after[-1], et),
                "history_start_et": frames[0][1], "history_end_et": frames[-1][1],
                "max_abs_yaw": max((abs(s.yaw) for s in after if math.isfinite(s.yaw)), default=None),
                "baseline_abs_yaw": abs(baseline.yaw) if math.isfinite(baseline.yaw) else None,
                "spin_samples_after": sum(math.isfinite(s.yaw) and abs(s.yaw) >= C.SPIN_YAW_RATE_SEMI
                                          for s in after if s.et <= et+1.5),
                "early_speed_drop": max((baseline.speed-s.speed for s in after
                    if s.et <= et+1.5 and math.isfinite(s.speed)), default=None)
                    if math.isfinite(baseline.speed) else None}


def assess_consequences(evidence):
    """Conservative experimental labels, not a measured collision magnitude."""
    if evidence.get("status") != "observed":
        return "unknown"
    et = evidence.get("contact_et")
    before = evidence.get("before_et")
    after = evidence.get("after_et")
    if any(not isinstance(v, (float, int)) or not math.isfinite(v)
           for v in (et, before, after)):
        return "unknown"
    if et-before > 1 or after-et < 2:
        return "unknown"
    if evidence.get("new_detached_parts"):
        return "physical_damage"
    if evidence.get("new_body_damage"):
        return "physical_damage"
    if evidence.get("speed_drop") is not None and evidence["speed_drop"] >= 80:
        if (evidence.get("baseline_abs_yaw") is not None
                and evidence["baseline_abs_yaw"] < C.SPIN_YAW_RATE_CORRECTION
                and evidence.get("spin_samples_after", 0) >= 2
                and evidence.get("early_speed_drop") is not None
                and evidence["early_speed_drop"] >= 80):
            return "speed_loss_with_spin"
        return "large_speed_loss"
    return "no_strong_evidence"


def sporting_consequence(before, after, et):
    """Observed short-window rank change, not attribution to the collision."""
    if (not 0 < et-before.et <= 1 or not 2 <= after.et-et <= 3
            or before.category == Category.UNKNOWN or before.category != after.category
            or min(before.overall_position, after.overall_position,
                   before.class_position, after.class_position) <= 0):
        return {"status": "unknown"}
    loss = after.class_position - before.class_position
    return {"status": "observed", "category": before.category.name,
            "class_position_before": before.class_position,
            "class_position_after": after.class_position,
            "class_positions_lost": loss,
            "overall_position_before": before.overall_position,
            "overall_position_after": after.overall_position,
            "leader_lost_position": before.class_position == 1 and loss > 0,
            "podium_lost_position": before.class_position <= 3 and loss > 0,
            "before_et": before.et, "after_et": after.et,
            "attribution": "unverified"}
