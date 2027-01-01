"""IncidentDetector (port of broadcast/IncidentDetector.h/cpp).

Master green-flag gate: the engine only activates when
ScoringInfoV01::mGamePhase == 5 (green flag). No other phase opens the engine
(0-4 pre-session/grid/formation/countdown, 6 FCY/SC, 7 stopped, 8 over, 9
paused). On the transition into green all detector state is reset and the very
first green frame is a reference-only frame that emits nothing.
"""
from __future__ import annotations

import logging
from typing import Dict, List

from incidents import config as C
from incidents.diagnostics import shared_diagnostics
from incidents.car_history import CarHistory, Snapshot
from incidents.classifier import IncidentClassifier
from incidents.detectors import (
    ContactDetector,
    DamageDetector,
    ImpactDetector,
    MechanicalDetector,
    SpinDetector,
    StoppedDetector,
    SuddenStopDetector,
    SurfaceDetector,
    WheelLockDetector,
)
from incidents.models import GameState, Incident
from incidents.multi_car import MultiCarDetector
from incidents.score_engine import IncidentScoreEngine

logger = logging.getLogger(__name__)


class IncidentDetector:
    def __init__(self) -> None:
        self._history: Dict[int, CarHistory] = {}
        self._detectors: List = []
        self._min_interval = 5.0
        self._next_id = 1
        self._game_time = 0.0
        self._session_key = None

        self._last_phase = -1
        self._first_call = True
        self._grace_frame = False

        self._classifier = IncidentClassifier()
        self._score_engine = IncidentScoreEngine()
        self._multi_car = MultiCarDetector()

        # Register all detectors (port of the C++ broadcast incident pipeline).
        self._detectors = [
            ImpactDetector(),
            ContactDetector(),
            SurfaceDetector(),
            SuddenStopDetector(),
            SpinDetector(),
            DamageDetector(),
            StoppedDetector(),
            MechanicalDetector(),
            WheelLockDetector(),
        ]

    def set_min_incident_interval(self, seconds: float) -> None:
        self._min_interval = seconds

    def get_min_incident_interval(self) -> float:
        return self._min_interval

    def add_detector(self, detector) -> None:
        self._detectors.append(detector)

    def _reset_detection_state(self) -> None:
        self._history.clear()
        for det in self._detectors:
            det.reset()
        self._classifier.reset()
        self._multi_car.reset()
        self._next_id = 1

    def reseed(self) -> None:
        """Reset frame references after replay, retaining episode deduplication."""
        self._history.clear()
        for det in self._detectors:
            det.reset()
        self._classifier.reseed_damage()
        self._multi_car.discard_pending()
        self._grace_frame = True

    def analyze(self, state: GameState) -> List[Incident]:
        session_key = (state.track_name, state.session)
        if ((self._session_key is not None and session_key != self._session_key)
                or state.game_time < self._game_time - 0.5):
            self._reset_detection_state()
            self._last_phase = -1
        self._session_key = session_key
        self._game_time = state.game_time
        phase = state.game_phase

        entered_green = (self._last_phase != C.GREEN_FLAG_PHASE and
                         phase == C.GREEN_FLAG_PHASE)

        if self._first_call:
            self._first_call = False
            if phase != C.GREEN_FLAG_PHASE:
                self._last_phase = phase
                logger.info("[IncidentDetection] DISABLED - Session not green")
                return []

        if entered_green:
            self._reset_detection_state()
            self._grace_frame = True
            logger.info("[IncidentDetection] ENABLED - Green flag")
            logger.info("[IncidentDetection] RESET - Green flag transition")
        elif self._last_phase == C.GREEN_FLAG_PHASE and phase != C.GREEN_FLAG_PHASE:
            self._last_phase = phase
            logger.info("[IncidentDetection] DISABLED - Green flag lost")
            return []

        if phase != C.GREEN_FLAG_PHASE:
            return []
        self._last_phase = phase

        for slot_id in state.slot_resets:
            self._history.pop(slot_id, None)
            self._classifier.reset_driver(slot_id)
            self._multi_car.reset_driver(slot_id)
            for det in self._detectors:
                det.reset_driver(slot_id)

        grace_frame = self._grace_frame
        self._grace_frame = False

        raw: List[Incident] = []

        for d in state.drivers:
            if (d.is_pitting or d.in_garage_stall or d.pit_state in (2, 3, 4)
                    or d.is_pace_car):
                self._history.pop(d.id, None)
                for det in self._detectors:
                    det.reset_driver(d.id)
                continue
            hist = self._history.get(d.id)
            if hist is None:
                hist = CarHistory()
                self._history[d.id] = hist

            hist.snapshots.append(Snapshot(state.game_time, d.speed, d.position, d.gap_leader))
            while (len(hist.snapshots) > C.HISTORY_MAX_SAMPLES or
                   state.game_time - hist.snapshots[0].game_time > C.HISTORY_WINDOW_SECONDS):
                hist.snapshots.pop(0)

            for det in self._detectors:
                result = det.detect(d.id, d, hist, state)
                if result is not None:
                    raw.append(result)

            hist.last_position = d.position
            hist.last_gap_leader = d.gap_leader
            hist.last_gap_next = d.gap_next
            hist.last_speed = d.speed
            hist.last_laps = d.laps_completed
            hist.last_track_pos = d.lap_distance
            hist.last_status = d.status
            hist.last_penalty_count = d.penalty_count
            hist.last_penalty_type = d.penalty_type
            hist.last_is_full_course_yellow = state.is_full_course_yellow
            hist.last_is_yellow_flag = state.is_yellow_flag
            hist.last_is_safety_car = state.is_safety_car

        # The grace frame seeds references AND hysteresis but must NOT touch the
        # classifier: emitting bookkeeping there would wrongly suppress a real
        # incident on the first racing frame (e.g. a T1 accident).
        if grace_frame:
            self._classifier.process([], state)
            return []

        self._multi_car.observe_contacts(raw, state.game_time)
        incidents = self._classifier.process(raw, state)

        incidents = self._multi_car.update(incidents, state.game_time)

        for inc in incidents:
            inc.replay_priority = IncidentScoreEngine.severity_to_priority(
                inc.type, inc.severity, bool(inc.involved_drivers))

        incidents.sort(key=lambda i: i.game_time)

        for inc in incidents:
            inc.id = self._next_id
            self._next_id += 1
            shared_diagnostics().record('incident_detected', incident_id=inc.id,
                slot=inc.driver_id, event_time=inc.game_time, severity=inc.severity.name,
                participants=inc.involved_drivers, priority=inc.replay_priority,
                magnitude=inc.magnitude, score=inc.score,
                evidence=[m.name for m in inc.modifiers], description=inc.description,
                session=state.session, track=state.track_name, live_time=state.game_time)

        return incidents
