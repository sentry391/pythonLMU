"""Read-only editorial diagnostics from existing scoring frames.

Game-time counters are estimates from sampled focus/camera state, not OBS
output confirmation. No commands, network calls, or adaptive model changes.
"""
from collections import defaultdict
import math
import threading
import uuid
from autopilot.editorial_report import utc_now

from models.class_mapper import ClassMapper
from models.session_mode import classify_session, SessionMode
from autopilot.lstm_training_recorder import LSTMTrainingRecorder


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def eligible(car):
    return (LSTMTrainingRecorder._eligible(car)
            and not LSTMTrainingRecorder._pit_lane(car)
            and finite(car.speed) and car.speed >= 30)


def identity(car):
    return (car.slot_id, car.driver_name, car.car_class_raw, getattr(car, "car_number", ""))


class EditorialMonitor:
    SAMPLE_SECONDS = 0.95
    MAX_GAP = 2.5
    SHORT_FOCUS_SECONDS = 5.0
    CLOSE_GAP = 1.0
    APPROACH_GAP = 3.0
    APPROACH_HORIZON = 10.0

    def __init__(self, report_sink=None):
        self._lock = threading.Lock()
        self._session = None
        self._report_sink = report_sink
        self._closed = False
        self._reset()

    def _reset(self):
        self._clock = None
        self._last_valid_clock = None
        self._report_id = None
        self._started = None
        self._last_checkpoint = 0.0
        self._focus = None
        self._camera = None
        self._shot_start = None
        self._prior_pairs = {}
        self._class_seconds = defaultdict(float)
        self._available_seconds = defaultdict(float)
        self._elapsed = 0.0
        self._focus_changes = self._short_focus = self._camera_changes = 0
        self._completed_seconds = 0.0
        self._battle_seconds = self._battle_focused_seconds = 0.0
        self._approach_seconds = self._approach_focused_seconds = 0.0

    def _interrupt(self):
        # Discontinuous/invalid samples cannot bridge shots or gap trends.
        self._clock = self._focus = self._camera = self._shot_start = None
        self._prior_pairs.clear()

    @staticmethod
    def _pairs(groups):
        pairs = {}
        for group in groups.values():
            ordered = sorted(group, key=lambda car: car.position)
            for ahead, behind in zip(ordered, ordered[1:]):
                a, b = ahead.time_behind_leader, behind.time_behind_leader
                if (ahead.laps_completed != behind.laps_completed or not finite(a) or not finite(b)
                        or a < 0 or b <= 0 or (a == 0 and ahead.position != 1)):
                    continue
                gap = b - a
                if 0 < gap <= EditorialMonitor.APPROACH_GAP:
                    pairs[(identity(ahead), identity(behind))] = gap
        return pairs

    def observe(self, cars, session, slot, camera, live):
        mode = classify_session(session)
        clock = getattr(session, "current_event_time", None)
        key = (mode, getattr(session, "session", ""), getattr(session, "track_name", ""),
               getattr(session, "start_event_time", 0))
        with self._lock:
            if self._closed:
                return
            # A missing session response is not a new sporting session.
            if mode != SessionMode.UNKNOWN and (key != self._session or
                    (live and finite(clock) and self._last_valid_clock is not None
                     and clock < self._last_valid_clock - 0.5)):
                self._publish("session_changed")
                self._reset()
                self._session = key
            if (not live or mode == SessionMode.UNKNOWN or not finite(clock) or clock <= 0
                    or getattr(session, "game_phase", None) != 5
                    or str(getattr(session, "yellow_flag_state", "") or "").strip().casefold() not in ("", "none", "0")):
                self._interrupt()
                return
            self._last_valid_clock = clock
            if self._clock is not None and clock - self._clock < self.SAMPLE_SECONDS:
                return
            groups = defaultdict(list)
            for car in cars:
                if eligible(car):
                    category = ClassMapper.normalize(car.car_class_raw)
                    if category not in ("Unknown", "PaceCar"):
                        groups[category].append(car)
            focus = next(((identity(car), category) for category, group in groups.items()
                          for car in group if car.slot_id == slot), None)
            if focus is None:
                self._interrupt()
                return
            pairs = self._pairs(groups) if mode == SessionMode.RACE else {}
            delta = clock - self._clock if self._clock is not None else 0
            if not 0 < delta <= self.MAX_GAP:
                self._interrupt()
                delta = 0
            if delta:
                # Attribute elapsed interval to the previous observed focus.
                self._elapsed += delta
                self._class_seconds[self._focus[1]] += delta
                for category in self._available:
                    self._available_seconds[category] += delta
                if focus != self._focus:
                    duration = clock - self._shot_start
                    self._focus_changes += 1
                    self._completed_seconds += duration
                    self._short_focus += int(duration < self.SHORT_FOCUS_SECONDS)
                    self._shot_start = clock
                if camera is not None and self._camera is not None and camera != self._camera:
                    self._camera_changes += 1
                close = {pair for pair, gap in pairs.items() if gap <= self.CLOSE_GAP}
                approaching = set()
                for pair, gap in pairs.items():
                    prior = self._prior_pairs.get(pair)
                    if prior is not None and self.CLOSE_GAP < gap < prior:
                        rate = (prior - gap) / delta
                        if (gap - self.CLOSE_GAP) / rate <= self.APPROACH_HORIZON:
                            approaching.add(pair)
                # Only count consecutive observable windows. Coverage is a proxy
                # at the sampled focus, not a confirmed on-screen battle.
                if close:
                    self._battle_seconds += delta
                    if any(focus[0] in pair for pair in close):
                        self._battle_focused_seconds += delta
                if approaching:
                    self._approach_seconds += delta
                    if any(focus[0] in pair for pair in approaching):
                        self._approach_focused_seconds += delta
            else:
                self._shot_start = clock
            self._clock, self._focus, self._camera = clock, focus, camera
            self._available = set(groups)
            self._prior_pairs = pairs
            if self._report_id is None:
                self._report_id = uuid.uuid4().hex
                self._started = utc_now()
            if self._elapsed - self._last_checkpoint >= 30:
                if self._publish("checkpoint"):
                    self._last_checkpoint = self._elapsed

    def _publish(self, reason):
        if self._report_sink is None or self._report_id is None or self._elapsed <= 0:
            return False
        return bool(self._report_sink({"schema_version": 1, "session_id": self._report_id,
                                      "mode": self._session[0].value,
                                      "started_utc": self._started, "updated_utc": utc_now(),
                                      "reason": reason, "metrics": self._stats_locked()}))

    def close(self):
        with self._lock:
            if not self._closed:
                self._publish("stopped")
                self._closed = True

    def stats(self):
        with self._lock:
            return self._stats_locked()

    def _stats_locked(self):
        return {"observed_seconds": self._elapsed,
                    "focus_changes": self._focus_changes,
                    "short_focus_changes": self._short_focus,
                    "camera_state_changes": self._camera_changes,
                    "mean_completed_focus_seconds": self._completed_seconds / self._focus_changes if self._focus_changes else None,
                    "class_seconds": dict(self._class_seconds),
                    "class_available_seconds": dict(self._available_seconds),
                    "close_battle_seconds": self._battle_seconds,
                    "close_battle_focused_seconds": self._battle_focused_seconds,
                    "approaching_battle_seconds": self._approach_seconds,
                    "approaching_battle_focused_seconds": self._approach_focused_seconds}
