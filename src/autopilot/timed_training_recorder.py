"""Experimental timed-session samples with confirmed achievement labels.

Distinct feature schema and directories: never feed these to the race model.
Positive labels come exclusively from the live TimedLapTracker. A window
with an unconfirmed lap crossing is discarded rather than called negative.
"""
import json
import math
import os
from collections import deque
from pathlib import Path
import tempfile
import threading
import uuid

from loguru import logger
from models.session_mode import classify_session
from autopilot.lstm_training_recorder import LSTMTrainingRecorder
from autopilot.lstm_predictor import extract_features


class TimedTrainingRecorder:
    def __init__(self, directory="data/lstm_training/timed_v1", event_sink=None):
        self.directory = Path(directory)
        self._event_sink = event_sink
        self._lock = threading.Lock()
        self.enabled = False
        self.total_samples = 0
        self._batch = []
        self._key = None
        self._session_id = None
        self._clock = None
        self._last_live_clock = None
        self._tracks = {}

    def _new_segment(self):
        self._tracks.clear()
        self._clock = self._last_live_clock = self._key = self._session_id = None

    def new_segment(self):
        with self._lock:
            self._new_segment()

    def set_enabled(self, enabled):
        with self._lock:
            if self.enabled != bool(enabled):
                self._new_segment()
            self.enabled = bool(enabled)
            if not self.enabled:
                self._flush()

    def close(self):
        self.set_enabled(False)

    def _emit_learning(self, action, mode, *payload):
        if self._event_sink is not None:
            try:
                self._event_sink(action, mode, self._session_id, *payload)
            except Exception:
                # The optional shadow learner must not interrupt recording.
                pass


    @staticmethod
    def _time(value):
        return float(value) if isinstance(value, (int, float)) and math.isfinite(value) and value > 0 else 0.0

    def observe(self, cars, session, live, achievements=()):
        with self._lock:
            if not self.enabled:
                return
            mode = classify_session(session)
            now = self._time(getattr(session, "current_event_time", 0))
            yellow = str(getattr(session, "yellow_flag_state", "") or "").strip().casefold()
            if live and not mode.timed and mode.value != "unknown":
                self._new_segment()
            if not live or not mode.timed or not now or not cars or getattr(session, "game_phase", 0) != 5 or yellow not in ("", "none", "0"):
                self._tracks.clear()
                self._clock = None
                return
            key = (mode.value, getattr(session, "track_name", ""), getattr(session, "session", ""), getattr(session, "start_event_time", 0))
            if key != self._key or (self._last_live_clock is not None and now < self._last_live_clock - 0.5):
                self._tracks.clear()
                self._key = key
                self._session_id = uuid.uuid4().hex
                self._clock = None
            self._last_live_clock = now
            if self._clock is not None and now - self._clock > 1.5:
                self._tracks.clear()
            # Ambiguous slots cannot produce reliable identity or timing labels.
            eligible = [c for c in cars if LSTMTrainingRecorder._eligible(c)]
            slots = [c.slot_id for c in eligible]
            if len(set(slots)) != len(slots):
                self._tracks.clear()
                self._clock = None
                return
            active = {c.slot_id: c for c in eligible
                      if not LSTMTrainingRecorder._pit_lane(c) and self._time(c.speed) >= 30}
            for slot in list(self._tracks):
                if slot not in active or self._tracks[slot]["identity"] != LSTMTrainingRecorder._identity(active[slot]):
                    self._tracks.pop(slot)
            # Ingest confirmed achievements even between 1 Hz input frames.
            for event in achievements:
                track = self._tracks.get(event.slot_id)
                if track and track["pending"] and event.mode == mode.value:
                    pending = track["pending"]
                    if event.driver_name == track["identity"][1] and event.car_class == track["identity"][2] and event.lap == pending["lap"] + 1 and pending["time"] < event.game_time <= min(now, pending["time"] + 12):
                        pending["achievement"] = event
            if self._clock is not None and now - self._clock < 0.95:
                return
            self._clock = now
            for slot, car in active.items():
                try:
                    self._record(car, cars, session, now, mode.value)
                except (TypeError, ValueError, AttributeError, OverflowError):
                    self._tracks.pop(slot, None)
            if len(self._batch) >= 100:
                self._flush()

    def shadow_session_id(self, session):
        """Read a fresh session identity without blocking the telemetry thread."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            now = getattr(session, "current_event_time", None)
            if (not self.enabled or self._clock is None or not isinstance(now, (int, float))
                    or not math.isfinite(now) or not 0 <= now - self._clock <= 1.5):
                return None
            mode = classify_session(session)
            key = (mode.value, getattr(session, "track_name", ""), getattr(session, "session", ""),
                   getattr(session, "start_event_time", 0))
            if not mode.timed or key != self._key:
                return None
            return self._session_id
        finally:
            self._lock.release()

    def compare_candidates(self, candidates, session):
        """Nonblocking snapshot of current anonymous forecast IDs."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if not self.enabled or self._event_sink is None or self._clock is None:
                return False
            now = getattr(session, "current_event_time", None)
            if not isinstance(now, (int, float)) or not math.isfinite(now) or not 0 <= now - self._clock <= 1.5:
                return False
            mode = classify_session(session)
            key = (mode.value, getattr(session, "track_name", ""), getattr(session, "session", ""),
                   getattr(session, "start_event_time", 0))
            if not mode.timed or key != self._key:
                return False
            pairs = []
            for candidate in candidates[:5]:
                track = self._tracks.get(candidate.slot_id)
                if (not track or not track["pending"]
                        or track["identity"][1] != candidate.driver_name):
                    return False
                pairs.append(((track["id"], track["pending"]["time"]), float(candidate.score)))
            if len(pairs) < 2:
                return False
            stamp = pairs[0][0][1]
            if any(sample[1] != stamp for sample, score in pairs) or not 0 <= now - stamp <= 1.5:
                return False
            if getattr(self, "_last_comparison", None) == (self._session_id, stamp):
                return False
            self._last_comparison = (self._session_id, stamp)
            self._emit_learning("compare", mode.value, pairs, now)
            return True
        finally:
            self._lock.release()

    def _record(self, car, cars, session, now, mode):
        slot = car.slot_id
        track = self._tracks.setdefault(slot, {"identity": LSTMTrainingRecorder._identity(car),
            "id": uuid.uuid4().hex, "frames": deque(maxlen=30), "pending": None})
        vector = extract_features(car, cars, session, 0.0).tolist()
        # Extra timing features are deliberately not the race model schema.
        times = [self._time(c.best_lap_time) for c in cars if c.car_class_raw == car.car_class_raw and self._time(c.best_lap_time)]
        best = min(times, default=0.0)
        personal = self._time(car.best_lap_time)
        rank = 1 + sum(t < personal - 0.001 for t in times) if personal else 0
        vector += [self._time(car.estimated_lap_time)/200, self._time(car.time_into_lap)/200,
                   self._time(car.current_sector_time_1)/200, self._time(car.current_sector_time_2)/200,
                   best/200, rank/max(1, len(times))]
        if len(vector) != 38 or not all(math.isfinite(x) for x in vector):
            self._tracks.pop(slot, None)
            return
        pending = track["pending"]
        if pending and now - pending["time"] >= 10:
            event = pending["achievement"]
            # Use only clearly observed non-crossings or confirmed achievements.
            # Wait briefly for delayed scoring; never synthesize an unknown label.
            crossed = car.laps_completed != pending["lap"]
            if event is not None or not crossed or now - pending["time"] >= 12:
                valid_crossing = event is not None and car.laps_completed == pending["lap"] + 1
                if now - pending["time"] <= 12 and (valid_crossing or (event is None and not crossed)):
                    outcome = {"personal_best": bool(event and event.personal_best),
                               "first_time": bool(event and event.first_time),
                               "class_best": bool(event and event.class_best),
                               "horizon_seconds": now - pending["time"]}
                    if mode == "qualifying":
                        if not event:
                            outcome["grid_gain"] = 0
                        elif event.previous_rank is not None:
                            outcome["grid_gain"] = max(0, event.previous_rank - event.current_rank)
                    if len(self._batch) < 200:
                        self._batch.append({"schema_version": "timed_v1", "mode": mode,
                            "track": self._key[1], "session_id": self._session_id,
                            "car_id": track["id"], "car_class": car.car_class_raw,
                            "sequence": pending["sequence"], "outcome": outcome})
                        self.total_samples += 1
                        self._emit_learning("resolve", mode, (track["id"], pending["time"]), outcome, now)
                track["pending"] = None
        track["frames"].append({"game_time": now, "feature_vector": vector})
        if track["pending"] is None and len(track["frames"]) == 30 and 27 <= now - track["frames"][0]["game_time"] <= 35:
            track["pending"] = {"time": now, "lap": car.laps_completed,
                                "sequence": list(track["frames"]), "achievement": None}
            if self._event_sink is not None:
                self._emit_learning("predict", mode, (track["id"], now),
                                    [f["feature_vector"] for f in track["pending"]["sequence"]], now)

    def _flush(self):
        for mode in ("practice", "qualifying"):
            rows = [r for r in self._batch if r["mode"] == mode]
            if not rows:
                continue
            temp = None
            try:
                directory = self.directory / mode
                directory.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                                 suffix=".tmp", delete=False) as handle:
                    temp = handle.name
                    json.dump(rows, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp, directory / ("training_batch_" + uuid.uuid4().hex + ".json"))
                temp = None
                self._batch = [r for r in self._batch if r["mode"] != mode]
            except (OSError, ValueError, TypeError) as exc:
                logger.warning(f"[TimedTraining] Save failed: {exc}")
            finally:
                if temp is not None:
                    try:
                        os.unlink(temp)
                    except OSError:
                        pass
