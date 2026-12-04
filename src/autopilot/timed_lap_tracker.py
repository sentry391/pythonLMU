"""Confirmed timed-session achievements from fresh live scoring frames.

No camera commands. Compare a completed lap against the previous recorded
personal and class bests. Never interpret race position as qualifying rank.
"""
from collections import deque
from dataclasses import dataclass
import math
import threading

from models.session_mode import classify_session, SessionMode


@dataclass(frozen=True)
class LapAchievement:
    slot_id: int
    driver_name: str
    car_class: str
    lap: int
    game_time: float
    lap_time: float
    personal_best: bool
    first_time: bool
    class_best: bool
    previous_rank: int | None
    current_rank: int
    mode: str


@dataclass(frozen=True)
class _LapState:
    identity: tuple
    lap: int
    best: float
    last: float


def _time(value):
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) and value > 0 else 0.0


def _rank(board, cls, value, slot):
    return 1 + sum(1 for other, state in board.items()
                   if other != slot and state.identity[1] == cls and state.best > 0
                   and state.best < value - 0.001)


class TimedLapTracker:
    def __init__(self):
        self._lock = threading.Lock()
        self._key = None
        self._clock = None
        self._board = {}
        self._pending = {}
        self._events = deque(maxlen=30)

    def _reset(self, clear_events=True):
        self._key = None
        self._clock = None
        self._board = {}
        self._pending = {}
        if clear_events:
            self._events.clear()

    def recent(self):
        with self._lock:
            return tuple(self._events)

    def observe(self, cars, session, live):
        with self._lock:
            mode = classify_session(session)
            now = _time(getattr(session, "current_event_time", 0))
            if not live or not mode.timed or not now or not cars or getattr(session, "game_phase", 0) != 5:
                self._reset()
                return ()
            key = (mode, getattr(session, "session", ""), getattr(session, "track_name", ""),
                   getattr(session, "start_event_time", 0))
            board = {}
            for car in cars:
                if not car.driver_name or not car.car_class_raw or getattr(car, "disconnected", False):
                    continue
                board[car.slot_id] = _LapState(
                    (car.driver_name, car.car_class_raw, getattr(car, "car_number", "")),
                    car.laps_completed, _time(car.best_lap_time), _time(car.last_lap_time))
            if (key != self._key or self._clock is None or now < self._clock
                    or now - self._clock > 3.0):
                self._reset()
                self._key, self._clock, self._board = key, now, board
                return ()
            if now == self._clock:
                return ()
            previous = self._board
            for slot in list(self._pending):
                old, origin, deadline, lap = self._pending[slot]
                if (slot not in board or board[slot].identity != old.identity
                        or board[slot].lap != lap or now > deadline):
                    self._pending.pop(slot)
            # Freeze pre-crossing references for a bounded delayed REST update.
            for slot, cur in board.items():
                old = previous.get(slot)
                if old and old.identity == cur.identity and cur.lap == old.lap + 1:
                    self._pending[slot] = (old, previous, now + 2.0, cur.lap)
            events = []
            for slot, (old, origin, deadline, lap) in list(self._pending.items()):
                cur = board[slot]
                if not cur.best or not cur.last or abs(cur.best - cur.last) > 0.001:
                    continue
                if old.best and cur.best >= old.best - 0.001:
                    continue
                cls = cur.identity[1]
                prior_best = min((s.best for s in origin.values()
                                  if s.identity[1] == cls and s.best > 0), default=None)
                rank = _rank(board, cls, cur.best, slot)
                # If two cars improve in the same update, only the one(s)
                # actually holding the best time can be class-best.
                class_best = rank == 1 and (prior_best is None or cur.best < prior_best - 0.001)
                prior_roster = {(s, x.identity) for s, x in origin.items() if x.identity[1] == cls}
                current_roster = {(s, x.identity) for s, x in board.items() if x.identity[1] == cls}
                prior_rank = (_rank(origin, cls, old.best, slot)
                              if old.best and prior_roster == current_roster else None)
                event = LapAchievement(slot, cur.identity[0], cls, lap, now, cur.best,
                                       bool(old.best), not old.best, class_best,
                                       prior_rank, rank, mode.value)
                events.append(event)
                self._events.append(event)
                self._pending.pop(slot)
            self._board, self._clock = board, now
            return tuple(events)
