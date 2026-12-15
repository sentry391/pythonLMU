"""Cached REST readiness for automatic sporting control, not a watch-mode detector."""
import math
from models.session_mode import classify_session, SessionMode


class SessionReadiness:
    """Caller serializes access. No I/O; timestamps use monotonic time."""
    def __init__(self):
        self.key = None
        self.clock = None
        self.last_good = None
        self.consecutive = 0
        self.generation = 0

    def observe(self, session, has_standings, now):
        clock = getattr(session, "current_event_time", None)
        mode = classify_session(session)
        valid_session = (mode != SessionMode.UNKNOWN
                         and isinstance(clock, (int, float)) and math.isfinite(clock)
                         and clock >= 0 and getattr(session, "game_phase", None) in (1, 2, 3, 4, 5, 6, 7, 8))
        if not valid_session:
            self.invalidate()
            return
        key = (mode, session.session, getattr(session, "track_name", ""),
               getattr(session, "start_event_time", 0))
        changed = key != self.key or (self.clock is not None and clock < self.clock - 0.5)
        if changed:
            self.invalidate()
            self.generation += 1
        if not has_standings:
            # A confirmed session transition must invalidate old replay history
            # even before the first new classification arrives.
            self.key, self.clock = key, clock
            self.invalidate()
            return
        if self.last_good is not None and now - self.last_good > 3.0:
            self.invalidate()
        self.key, self.clock = key, clock
        self.last_good = now
        self.consecutive = min(3, self.consecutive + 1)

    def invalidate(self):
        self.last_good = None
        self.consecutive = 0

    def ready(self, now):
        return self.consecutive >= 3 and self.last_good is not None and 0 <= now - self.last_good <= 3.0
