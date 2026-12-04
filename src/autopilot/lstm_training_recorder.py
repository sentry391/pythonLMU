"""Opt-in, model-independent recording of live race sequences.

Schema v2 deliberately separates future observations from model inputs.
No camera commands, model inference, or extra REST requests are made.
"""
import json
import math
import os
import tempfile
import threading
import uuid
from collections import deque
from pathlib import Path

from loguru import logger

from autopilot.lstm_predictor import extract_features


class LSTMTrainingRecorder:
    SEQUENCE_LENGTH = 30
    HORIZON = 10.0
    MAX_BATCH = 100

    def __init__(self, directory="data/lstm_training/v2", event_sink=None):
        self.directory = Path(directory)
        self._event_sink = event_sink
        self._lock = threading.Lock()
        self.enabled = False
        self.total_samples = 0
        self._batch = []
        self._tracks = {}
        self._last_time = None
        self._session_key = None
        self._session_id = None
        self._last_live_clock = None
        self._roster = None

    @staticmethod
    def _identity(car):
        return (car.slot_id, car.driver_name, car.car_class_raw, getattr(car, "car_number", ""))

    @staticmethod
    def _eligible(car):
        return (bool(car.driver_name) and car.position > 0
                and not getattr(car, "disconnected", False)
                and not getattr(car, "is_out_of_race", False)
                and not getattr(car, "in_garage_stall", False)
                and "pacecar" not in str(car.car_class_raw).replace(" ", "").casefold()
                and "safetycar" not in str(car.car_class_raw).replace(" ", "").casefold())

    @staticmethod
    def _pit_lane(car):
        # Use positive pit evidence, never infer pit entry from zero speed.
        status = str(getattr(car, "pit_status", "") or "").casefold()
        status = "".join(ch for ch in status if ch.isalnum())
        sector = str(getattr(car, "sector", "") or "").casefold()
        return bool(getattr(car, "pitting", False) or "pit" in sector
                    or status in ("2", "3", "4")
                    or any(status.endswith(s) for s in ("entering", "stopped", "pitting", "exiting", "inpit", "inpitbox", "pitlane")))

    def _reset_sequence(self):
        self._tracks.clear()
        self._last_time = None
        self._roster = None

    def _new_segment(self):
        self._reset_sequence()
        self._session_key = self._session_id = self._last_live_clock = None

    def new_segment(self):
        """Start a new recording/learning segment without losing saved samples."""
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


    def observe(self, cars, session, live):
        with self._lock:
            if not self.enabled:
                return
            name = str(getattr(session, "session", "") or "").casefold()
            now = getattr(session, "current_event_time", 0)
            yellow = str(getattr(session, "yellow_flag_state", "") or "").strip().casefold()
            from models.session_mode import classify_session, SessionMode
            mode = classify_session(session)
            if live and mode.timed:
                self._new_segment()
            if (not live or not cars or mode != SessionMode.RACE
                    or getattr(session, "game_phase", None) != 5
                    or yellow not in ("", "none", "0")
                    or not isinstance(now, (float, int))
                    or not math.isfinite(now) or now <= 0):
                self._reset_sequence()
                return
            key = (getattr(session, "track_name", ""), name,
                   getattr(session, "start_event_time", 0))
            if key != self._session_key or (self._last_live_clock is not None and now < self._last_live_clock - 0.5):
                self._reset_sequence()
                self._session_key = key
                self._session_id = uuid.uuid4().hex
            self._last_live_clock = now
            eligible = [car for car in cars if self._eligible(car)]
            roster = frozenset(self._identity(car) for car in eligible)
            # Roster changes invalidate position-change labels. Do not treat
            # disappearance, retirement or reuse of a slot as a sporting gain.
            if (self._roster is not None and roster != self._roster
                    or self._last_time is not None and now - self._last_time > 1.5):
                self._reset_sequence()
            self._roster = roster
            if self._last_time is not None and now - self._last_time < 0.95:
                return
            self._last_time = now
            present = {car.slot_id for car in eligible}
            for slot in list(self._tracks):
                if slot not in present:
                    self._tracks.pop(slot)
            for car in eligible:
                try:
                    self._observe_car(car, eligible, session, now)
                except (TypeError, ValueError, AttributeError, OverflowError):
                    self._tracks.pop(car.slot_id, None)
            if len(self._batch) >= self.MAX_BATCH:
                self._flush()

    def shadow_session_id(self, session):
        """Read a fresh session identity without blocking the telemetry thread."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            now = getattr(session, "current_event_time", None)
            if (not self.enabled or self._last_time is None or not isinstance(now, (int, float))
                    or not math.isfinite(now) or not 0 <= now - self._last_time <= 1.5):
                return None
            from models.session_mode import classify_session, SessionMode
            key = (getattr(session, "track_name", ""), str(getattr(session, "session", "") or "").casefold(),
                   getattr(session, "start_event_time", 0))
            if classify_session(session) != SessionMode.RACE or key != self._session_key:
                return None
            return self._session_id
        finally:
            self._lock.release()

    def compare_candidates(self, candidates, session):
        """Nonblocking snapshot of current anonymous forecast IDs."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if not self.enabled or self._event_sink is None or self._last_time is None:
                return False
            now = getattr(session, "current_event_time", None)
            if not isinstance(now, (int, float)) or not math.isfinite(now) or not 0 <= now - self._last_time <= 1.5:
                return False
            from models.session_mode import classify_session, SessionMode
            key = (getattr(session, "track_name", ""), str(getattr(session, "session", "") or "").casefold(),
                   getattr(session, "start_event_time", 0))
            if classify_session(session) != SessionMode.RACE or key != self._session_key:
                return False
            pairs = []
            for candidate in candidates[:5]:
                track = self._tracks.get(candidate.slot_id)
                if (not track or not track["pending"]
                        or track["identity"][0] != candidate.driver_name):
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
            self._emit_learning("compare", "race", pairs, now)
            return True
        finally:
            self._lock.release()

    def _observe_car(self, car, cars, session, now):
        slot = car.slot_id
        if not car.driver_name or car.position <= 0 or getattr(car, "disconnected", False) or getattr(car, "is_out_of_race", False):
            self._tracks.pop(slot, None)
            return
        identity = (car.driver_name, car.car_class_raw, getattr(car, "car_number", ""))
        track = self._tracks.get(slot)
        if track is None or track["identity"] != identity:
            track = {"identity": identity, "id": uuid.uuid4().hex,
                     "frames": deque(maxlen=self.SEQUENCE_LENGTH), "pending": None}
            self._tracks[slot] = track
        # The existing 32-feature extractor is shared with inference. Battle
        # tracker intensity is intentionally not fabricated in the recorder.
        vector = extract_features(car, cars, session, 0.0).tolist()
        if len(vector) != 32 or not all(math.isfinite(x) for x in vector):
            self._tracks.pop(slot, None)
            return
        pitting = self._pit_lane(car)
        pending = track["pending"]
        if pending is not None:
            pending["pitted"] |= pitting
            if now - pending["time"] >= self.HORIZON:
                if now - pending["time"] <= self.HORIZON + 2.0:
                    outcome = {
                        "position_change": pending["position"] - car.position,
                        "pitted": pending["pitted"],
                        "horizon_seconds": now - pending["time"],
                    }
                    # A gain in position is observable; it is not proof of an
                    # on-track overtake. Other heads require reliable labels.
                    if car.laps_completed > pending["laps"] and car.last_lap_time > 0 and pending["last_lap"] > 0:
                        outcome["lap_time_change"] = (car.last_lap_time - pending["last_lap"]) / pending["last_lap"]
                    if len(self._batch) < self.MAX_BATCH * 2:
                        self._batch.append({
                            "schema_version": 2, "session_id": self._session_id,
                            "track": self._session_key[0], "car_id": track["id"],
                            "car_class": car.car_class_raw, "sequence": pending["sequence"],
                            "outcome": outcome,
                        })
                        self.total_samples += 1
                        self._emit_learning("resolve", "race", (track["id"], pending["time"]), outcome, now)
                track["pending"] = None
        track["frames"].append({"game_time": now, "feature_vector": vector})
        if (track["pending"] is None and not pitting and len(track["frames"]) == self.SEQUENCE_LENGTH
                and 27.0 <= now - track["frames"][0]["game_time"] <= 35.0):
            track["pending"] = {"time": now, "position": car.position,
                                "laps": car.laps_completed, "last_lap": car.last_lap_time,
                                "pitted": False, "sequence": list(track["frames"])}
            if self._event_sink is not None:
                self._emit_learning("predict", "race", (track["id"], now),
                                    [f["feature_vector"] for f in track["pending"]["sequence"]], now)

    def _flush(self):
        if not self._batch:
            return
        temp = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            target = self.directory / ("training_batch_" + uuid.uuid4().hex + ".json")
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory,
                                             suffix=".tmp", delete=False) as handle:
                temp = handle.name
                json.dump(self._batch, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, target)
            temp = None
            self._batch.clear()
        except (OSError, ValueError, TypeError) as exc:
            logger.warning(f"[LSTMTraining] Batch not saved: {exc}")
        finally:
            if temp is not None:
                try:
                    os.unlink(temp)
                except OSError:
                    pass
