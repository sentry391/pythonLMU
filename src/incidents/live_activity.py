"""Read-only, conservative quiet-period detection from live scoring.

No REST calls. No assumption that an expired shot protection means quiet.
Missing/ambiguous gaps, stale clock and non-green phases reset the window.
"""
import math
from incidents.models import Category, DriverStatus


class LiveActivity:
    QUIET_SECONDS = 30.0
    SAMPLE_SECONDS = 1.0
    MAX_SAMPLE_GAP = 3.0
    CLOSE_GAP = 2.0

    def __init__(self):
        self.reset()

    def reset(self):
        self._key = None
        self._last_et = None
        self._quiet_since = None
        self._positions = {}
        self._label = "unknown"

    def observe(self, state):
        et = state.game_time
        if (not math.isfinite(et) or et <= 0 or state.game_phase != 5
                or state.is_yellow_flag or state.is_full_course_yellow or state.is_safety_car):
            self.reset()
            return "unknown"
        key = (state.session, state.track_name)
        if (key != self._key or (self._last_et is not None
                and (et < self._last_et or et-self._last_et > self.MAX_SAMPLE_GAP))):
            self.reset()
            self._key = key
        if self._last_et is not None and et-self._last_et < self.SAMPLE_SECONDS:
            return self._label
        self._last_et = et
        cars = [d for d in state.drivers if d.status == DriverStatus.RUNNING
                and not d.is_pace_car and not d.is_pitting and not d.in_garage_stall]
        positions = {}
        valid = len(cars) >= 2
        close = False
        for d in cars:
            identity = (d.id, d.name.strip().casefold(), d.category)
            if (not d.name.strip() or d.category == Category.UNKNOWN
                    or d.position <= 0 or d.position_class <= 0 or identity in positions):
                valid = False
                continue
            positions[identity] = d.position_class
            # Overall gap is conservative: close traffic across classes also
            # merits live coverage. Zero may mean unavailable, not no battle.
            if d.position > 1:
                if not math.isfinite(d.gap_next) or d.gap_next <= 0:
                    valid = False
                elif d.gap_next <= self.CLOSE_GAP:
                    close = True
        changed = any(self._positions.get(k, v) != v for k, v in positions.items())
        roster_changed = set(positions) != set(self._positions)
        self._positions = positions
        if close or changed:
            self._quiet_since = None
            self._label = "active"
        elif not valid or roster_changed:
            self._quiet_since = None
            self._label = "unknown"
        else:
            if self._quiet_since is None:
                self._quiet_since = et
            self._label = "quiet" if et-self._quiet_since >= self.QUIET_SECONDS else "normal"
        return self._label
