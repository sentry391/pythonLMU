"""Bounded editorial hold for the closing seconds of a timed lap."""
import math
import threading
import time

from models.session_mode import classify_session, SessionMode


def _positive(value):
    return isinstance(value, (float, int)) and math.isfinite(value) and value > 0


class TimedShotTracker:
    LEAD_SECONDS = 12.0
    RESULT_SECONDS = 3.0
    MAX_SECONDS = 18.0
    FRESH_SECONDS = 2.0

    def __init__(self):
        self._lock = threading.Lock()
        self._session = None
        self._clock = None
        self._mode = SessionMode.UNKNOWN
        self._slot = None
        self._lap_key = None
        self._used = set()
        self._deadline = 0.0
        self._hard_deadline = 0.0
        self._result = False
        self._updated = 0.0

    def _release(self):
        self._slot = None
        self._lap_key = None
        self._deadline = 0.0
        self._hard_deadline = 0.0
        self._result = False

    def observe(self, cars, session, slot, live, eligible, achievements=(), now=None):
        now = time.monotonic() if now is None else now
        mode = classify_session(session)
        clock = getattr(session, "current_event_time", 0)
        key = (mode, getattr(session, "session", ""), getattr(session, "track_name", ""),
               getattr(session, "start_event_time", 0))
        with self._lock:
            self._mode = mode
            if key != self._session or (_positive(clock) and self._clock is not None and clock < self._clock - 0.5):
                self._used.clear()
                self._release()
                self._session = key
            if not live or not mode.timed or not _positive(clock) or getattr(session, "game_phase", 0) != 5:
                self._release()
                return
            self._clock = clock
            self._updated = now
            car = next((c for c in cars if c.slot_id == slot), None)
            if car is None or not eligible(car) or not _positive(car.speed) or car.speed < 30:
                self._release()
                return
            lap_key = (slot, car.driver_name, car.car_class_raw, car.laps_completed)
            if self._slot != slot or now >= self._deadline:
                self._release()
            if self._lap_key is not None:
                if lap_key[:3] != self._lap_key[:3]:
                    self._release()
                elif lap_key[3] == self._lap_key[3] + 1 and not self._result:
                    self._result = True
                    self._deadline = min(self._hard_deadline, now + self.RESULT_SECONDS)
                elif lap_key[3] not in (self._lap_key[3], self._lap_key[3] + 1):
                    self._release()
                if self._lap_key is not None:
                    return
            if lap_key in self._used:
                return
            estimate = car.estimated_lap_time
            elapsed = car.time_into_lap
            personal = car.best_lap_time
            times = [(c.slot_id, c.best_lap_time) for c in cars
                     if c.car_class_raw == car.car_class_raw and _positive(c.best_lap_time)]
            best = min((value for _, value in times), default=0)
            if not (_positive(estimate) and _positive(elapsed) and _positive(best)
                    and _positive(car.current_sector_time_1)
                    and 0.85 * best <= estimate <= 1.15 * best
                    and 0 < estimate - elapsed <= self.LEAD_SECONDS):
                return
            improves = not _positive(personal) or estimate < personal - 0.001
            if not improves:
                return
            if mode == SessionMode.QUALIFYING:
                gains = any(other != slot and estimate < value - 0.001
                            and (not _positive(personal) or value <= personal)
                            for other, value in times)
                if _positive(personal) and not gains and not estimate < best - 0.001:
                    return
            self._used = {k for k in self._used if k[:3] != lap_key[:3]}
            self._used.add(lap_key)
            self._slot, self._lap_key = slot, lap_key
            self._hard_deadline = now + self.MAX_SECONDS
            self._deadline = min(self._hard_deadline, now + estimate - elapsed + 4.0)

    def remaining(self, slot, now=None):
        """None means race/unknown; zero means timed session without a hold."""
        now = time.monotonic() if now is None else now
        with self._lock:
            if not self._mode.timed:
                return None
            if slot != self._slot or now - self._updated > self.FRESH_SECONDS:
                return 0.0
            return max(0.0, self._deadline - now)
