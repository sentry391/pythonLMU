"""Bounded live physical evidence around native contact timestamps."""
from collections import deque
from dataclasses import dataclass
import math
import threading
import time


@dataclass(frozen=True)
class Sample:
    et: float
    speed: float
    dents: tuple
    detached: bool
    yaw: float


class ContactEvidence:
    def __init__(self):
        self._lock = threading.Lock()
        self._frames = deque(maxlen=150)
        self._key = None

    def clear(self):
        with self._lock:
            self._frames.clear()
            self._key = None

    def observe(self, state):
        et = state.game_time
        if not math.isfinite(et) or state.game_phase != 5:
            self.clear()
            return
        key = (state.session, state.track_name)
        rows = {(d.id, d.name.strip().casefold()): Sample(
            et, d.speed, tuple(d.dent_severity), d.has_detached_parts, d.yaw_rate)
            for d in state.drivers if d.name and not d.is_pitting
            and not d.in_garage_stall and not d.is_pace_car}
        with self._lock:
            if key != self._key or (self._frames and et < self._frames[-1][1]):
                self._frames.clear()
            self._key = key
            if self._frames and et == self._frames[-1][1]:
                return
            self._frames.append((time.monotonic(), et, rows))

    def assess(self, slot, name, et):
        if slot is None or not name or not math.isfinite(et):
            return {"status": "unresolved"}
        with self._lock:
            frames = list(self._frames)
        if not frames or time.monotonic() - frames[-1][0] > 1.5:
            return {"status": "stale"}
        key = (slot, name.strip().casefold())
        before = [rows[key] for _, t, rows in frames if et-2 <= t < et and key in rows]
        after = [rows[key] for _, t, rows in frames if et <= t <= et+3 and key in rows]
        if not before or not after:
            return {"status": "insufficient"}
        baseline = before[-1]
        new_dent = any(any(b > a and b >= 2 for a,b in zip(baseline.dents,s.dents))
                       for s in after)
        detached = not baseline.detached and any(s.detached for s in after)
        speeds = [s.speed for s in after if math.isfinite(s.speed)]
        drop = max(0.0, baseline.speed-min(speeds)) if speeds and math.isfinite(baseline.speed) else None
        return {"status": "observed", "new_body_damage": new_dent,
                "new_detached_parts": detached, "speed_drop": drop,
                "before_et": baseline.et, "after_et": after[-1].et}
