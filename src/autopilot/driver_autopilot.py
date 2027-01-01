"""Driver Autopilot - Automatic driver selection (Standard Version with EventBus)"""

import os
import random
import threading
import time
from typing import List, Callable, Optional, Dict, Any
from dataclasses import dataclass
from enum import Enum
from loguru import logger
from datetime import datetime

from models.race_car import RaceCar, CarClass
from incidents.models import Incident
from services.lmu_client import LmuClient
from services.race_data_service import RaceDataService
from services.pinned_car_service import PinnedCarService

# Import base class and learning mixin
from autopilot.driver_autopilot_core import DriverAutopilotCore
from autopilot.driver_autopilot_learning import DriverAutopilotLearningMixin, LEARNING_AVAILABLE

# Import learning components with fallback (matches camera_autopilot pattern)
try:
    from core.feature_extractor import FeatureExtractor
    from core.feedback_evaluator import FeedbackEvaluator
    from core.learning_engine import LearningEngine
    LEARNING_COMPONENTS_AVAILABLE = True
except ImportError:
    FeatureExtractor = None
    FeedbackEvaluator = None
    LearningEngine = None
    LEARNING_COMPONENTS_AVAILABLE = False

# Import EventBus
from core.event_bus import EventBus, EventType, Event

# Try to import enhanced components
try:
    from autopilot.race_phase_calculator import RacePhase
    ENHANCED_AVAILABLE = True
except ImportError:
    ENHANCED_AVAILABLE = False
    RacePhase = None

@dataclass
class TelemetrySnapshot:
    """Snapshot of race state for ML training data collection"""
    timestamp: datetime
    human_selected_slot_id: int
    human_selected_driver: str
    
    cars_data: List[Dict[str, Any]]
    autopilot_candidates: List[Dict[str, Any]]
    autopilot_top_choice_slot_id: int
    
    battle_intensities: Dict[int, float]
    gap_trends: Dict[str, float]
    position_scores: Dict[int, float]
    proximity_scores: Dict[int, float]
    
    race_phase: str
    total_cars: int
    
    lap_number: int
    session_type: str

try:
    from autopilot.vectorized_scorer import get_vectorized_scorer
    VECTORIZED_AVAILABLE = True
except ImportError:
    VECTORIZED_AVAILABLE = False
    get_vectorized_scorer = None

from autopilot.utils import safe_getattr, safe_setattr, safe_getattr_safe, safe_divide, safe_execute, validate_car_data, calculate_position_score, calculate_proximity_score

# Try to import LSTM predictor
try:
    from autopilot.lstm_predictor import LSTMPredictor, extract_features, TORCH_AVAILABLE
    from autopilot.lstm_integrator import LSTMIntegrator
    from autopilot.lstm_data_collector import LSTMDataCollector
    LSTM_AVAILABLE = True
except ImportError:
    LSTM_AVAILABLE = False
    TORCH_AVAILABLE = False
    LSTMPredictor = None
    LSTMIntegrator = None
    LSTMDataCollector = None
    extract_features = None

from autopilot.autopilot_settings import AutopilotSettings, AutopilotMode
from autopilot.session_profile import resolve_profile, profile_weights, long_shot_factor

WEIGHT_FIELDS = {
    "battle": "weight_battle",
    "overtake": "weight_overtake",
    "position": "weight_leader",
    "pace": "weight_best_lap",
    "storyline": "weight_storyline",
    "cluster_bonus": "weight_cluster",
    "trending": "weight_trending",
    "proximity": "weight_proximity",
    "prediction": "weight_prediction",
    "closing_laps": "weight_closing_laps",
    "urgency": "weight_urgency",
    "fuel": "weight_fuel",
    "consistency": "weight_consistency",
    "volatility": "weight_volatility",
}


@dataclass
class AutopilotCandidate:
    slot_id: int
    driver_name: str
    car_class: str
    position: int
    score: float
    # Sporting evidence, not an attribution of the entire ranking score.
    interest: str = "coverage"
    
    def __repr__(self):
        return f"{self.driver_name}(P{self.position}, {self.car_class}, {self.score:.2f})"


class DriverAutopilot(DriverAutopilotLearningMixin, DriverAutopilotCore):
    """
    Automatic driver selection for broadcasting.
    Integrates heuristic scoring, ML learning (via DriverAutopilotLearningMixin),
    and EventBus for event publishing.
    """
    
    def __init__(
        self, 
        client: LmuClient, 
        race_data: RaceDataService,
        pinned_car_service: PinnedCarService,
        interval: int = 10,
        use_enhanced: bool = True,
        learning_enabled: bool = True,
        ml_confidence_threshold: float = 0.2,
        shared_memory_reader=None,
    ):
        super().__init__(client, race_data, pinned_car_service, interval, use_enhanced)
        self._stop_event = threading.Event()

        # Boredom tracking (forces focus changes after long idle periods)
        self._boredom_streak = 0
        
        # Learning configuration
        self._learning_enabled = learning_enabled and LEARNING_AVAILABLE
        self._ml_confidence_threshold = ml_confidence_threshold
        
        # Shared memory reader for telemetry
        self._shared_memory_reader = shared_memory_reader
        
        # Learning components
        if self._learning_enabled:
            try:
                self._feature_extractor = FeatureExtractor()
                self._feedback_evaluator = FeedbackEvaluator()
                self._learning_engine = LearningEngine(
                    max_memory=2000,
                    model_dir="models/driver"
                )
                logger.info("[DriverAutopilot] Learning enabled")
            except Exception as e:
                logger.error(f"[DriverAutopilot] Failed to initialize learning: {e}")
                self._learning_enabled = False
                self._feature_extractor = None
                self._feedback_evaluator = None
                self._learning_engine = None
        else:
            self._feature_extractor = None
            self._feedback_evaluator = None
            self._learning_engine = None
            logger.info("[DriverAutopilot] Learning disabled")
        
        # Decision tracking (for learning)
        self._current_decision: Optional[Dict[str, Any]] = None
        self._previous_cars_state: Dict[int, Dict[str, Any]] = {}
        self._state_lock = threading.Lock()  # Thread safety for shared state
        
        # Vectorized scorer
        self._vectorized_scorer = get_vectorized_scorer() if VECTORIZED_AVAILABLE else None
        self._focus_start_time: Optional[datetime] = None
        self._action_detected = False
        self._decision_history: List[Dict[str, Any]] = []
        
        # Additional state for standard version
        self._settings = AutopilotSettings(AutopilotMode.BALANCED)
        self._mode = self._settings.mode
        self._iteration_count = 0
        self._last_class_compensation_update = datetime.now()
        self._class_compensation_frozen = False
        self._impact_detected = False
        self._impact_timer = None
        self._previous_positions: dict = {}
        self._accident_autofocus_enabled = True
        
        # LSTM integration (proactive predictions)
        self._lstm_default_enabled = LSTM_AVAILABLE and os.getenv("LMU_USE_LSTM", "false").lower() == "true"
        self._lstm_enabled = False
        self._lstm_predictor = None
        self._lstm_integrator = None
        self._lstm_collector = None
        self._lstm_focus_positions: Dict[int, int] = {}
        
        if self._lstm_default_enabled:
            self._try_init_lstm()
        
        # Cooldown tracking - stores last focus time per car slot_id
        self._last_focused_time: Dict[int, datetime] = {}
        
        # Preferred cars - boosted in scoring (broadcast targeting)
        self._preferred_cars: set = set()
        self._preferred_bonus: float = 8.0
        # Modo "mi coche" (Risan): bonus extra por coche, lo actualiza el panel.
        self._focus_bonus: dict = {}
        
        # Telemetry incident detector - DISABLED (module removed): only shared-
        # memory accident detection (check_impacts) is used. REST-based
        # detection (spins, contacts, gaps, stopped cars) was turned off and
        # the legacy `autopilot/telemetry_incident_detector.py` was deleted.
        self._incident_detector = None
        self._incident_thread = None
        self._incident_running = False
        
        # Class compensation (simple version)
        self._class_compensation = {
            "Hypercar": 1.0,
            "LMP2_ELMS": 1.0,
            "LMP2": 1.0,
            "LMP3": 1.0,
            "GTE": 1.0,
            "GT3": 1.0
        }
        
        # EventBus reference
        self._event_bus = EventBus()
        
        # Statistics
        self._stats_lock = threading.Lock()
        self._stats = {
            'total_decisions': 0,
            'ml_decisions': 0,
            'fallback_decisions': 0,
            'early_switches': 0,
            'avg_feedback': 0.0,
            'evaluations_done': 0,
            'overtakes_captured': 0,
            'time_improvements': 0
        }
        
        logger.info("[DriverAutopilot] Initialized (learning: {})".format(
            "enabled" if self._learning_enabled else "disabled"
        ))

    # ============== LSTM (RUNTIME ACTIVATION) ==============

    def lstm_unavailable_reason(self) -> str:
        if not LSTM_AVAILABLE or not TORCH_AVAILABLE:
            return "PyTorch no disponible"
        if not os.path.isfile("models/lstm/lstm_model.pt"):
            return "Falta el modelo LSTM entrenado"
        return ""

    def _try_init_lstm(self) -> bool:
        """(Re)build LSTM components. Idempotent and attached to the module gate."""
        reason = self.lstm_unavailable_reason()
        if reason:
            logger.info(f"[DriverAutopilot] LSTM unavailable: {reason}")
            self._lstm_enabled = False
            return False
        try:
            self._lstm_predictor = LSTMPredictor(
                sequence_length=30,
                prediction_horizon=10,
            )

            model_path = "models/lstm/lstm_model.pt"
            if not self._lstm_predictor.load_model(model_path):
                logger.warning(
                    "[DriverAutopilot] No valid LSTM checkpoint; "
                    "continuing with conventional decisions"
                )
                self._lstm_enabled = False
                self._lstm_predictor = None
                self._lstm_integrator = None
                self._lstm_collector = None
                return False

            self._lstm_integrator = LSTMIntegrator(
                lstm_predictor=self._lstm_predictor,
                hybrid_decision_system=None,
                lstm_weight=0.25,
                min_confidence=0.6
            )

            # Data collector for training
            self._lstm_collector = LSTMDataCollector(
                save_dir="data/lstm_training",
                sequence_length=30,
                batch_size=50
            )

            self._lstm_enabled = True
            self._lstm_focus_positions = {}
            logger.info("[DriverAutopilot] LSTM integration enabled")
            return True
        except Exception as e:
            logger.error(f"[DriverAutopilot] Failed to initialize LSTM: {e}")
            self._lstm_enabled = False
            self._lstm_predictor = None
            self._lstm_integrator = None
            self._lstm_collector = None
            return False

    def enable_lstm(self) -> bool:
        """Enable LSTM integration at runtime (builds components if needed)."""
        if self._lstm_enabled and self._lstm_integrator:
            return True
        return self._try_init_lstm()

    def disable_lstm(self) -> bool:
        """Disable LSTM integration and release its components."""
        self._lstm_enabled = False
        self._lstm_predictor = None
        self._lstm_integrator = None
        self._lstm_collector = None
        self._lstm_focus_positions = {}
        return True

    @property
    def is_bored(self) -> bool:
        """Whether the autopilot is bored and should force a focus change."""
        return self._boredom_streak > 0

    def _update_boredom(self) -> None:
        """Update boredom state based on recent focus activity."""
        if self._focus_change_count > 0:
            self._boredom_streak = 0
        else:
            self._boredom_streak = 1 if self._interval >= 20 else 0
    
    # ============== PUBLIC METHODS ==============
    
    def set_mode(self, mode: AutopilotMode):
        """Set autopilot mode."""
        self._mode = mode
        # Preserve custom weights, class filters and cooldown across modes.
        self._settings.mode = mode
        # Publish mode change event
        self._event_bus.publish(
            EventType.DRIVER_AUTOPILOT_STARTED if self._active else EventType.DRIVER_AUTOPILOT_STOPPED,
            {"mode": mode.value},
            "DriverAutopilot"
        )
        logger.info(f"[DriverAutopilot] Mode: {mode.value}")
    
    def get_mode(self) -> AutopilotMode:
        """Get current mode."""
        return self._mode
    
    def get_mode_name(self) -> str:
        """Get current mode display name."""
        mode = getattr(self, "_mode", None)
        if mode is None:
            return "Unknown"
        return getattr(mode, "value", str(mode))
    
    def _profile_context(self):
        session = self.get_session_info_from_buffer()
        calculator = getattr(self, "_phase_calculator", None)
        phase = calculator.current_phase if calculator else None
        tracker = getattr(self, "_battle_tracker", None)
        intense = bool(tracker and any(getattr(b, "is_intense", False)
                                      for b in tracker.get_all_active_battles()))
        return session, phase, intense

    def get_effective_profile(self):
        if self._mode != AutopilotMode.AUTO_SESSION:
            return self.get_mode_name()
        return resolve_profile(*self._profile_context())[1]

    def _effective_weights(self):
        return profile_weights(self._mode, self._settings, *self._profile_context())

    # ============== PREFERRED CARS ==============
    
    def is_preferred_car(self, slot_id: int) -> bool:
        """Check if a car is a preferred broadcast target."""
        return int(slot_id) in self._preferred_cars
    
    def add_preferred_car(self, slot_id: int):
        """Add a preferred car (boosted in scoring)."""
        self._preferred_cars.add(int(slot_id))
    
    def remove_preferred_car(self, slot_id: int):
        """Remove a preferred car."""
        self._preferred_cars.discard(int(slot_id))
    
    def toggle_preferred_car(self, slot_id: int) -> bool:
        """Toggle preferred status; returns new state (True = preferred)."""
        slot_id = int(slot_id)
        if slot_id in self._preferred_cars:
            self._preferred_cars.discard(slot_id)
            return False
        self._preferred_cars.add(slot_id)
        return True
    
    def get_preferred_cars(self) -> List[int]:
        """Get preferred car slot ids."""
        return sorted(self._preferred_cars)
    
    def clear_preferred_cars(self):
        """Clear all preferred cars."""
        self._preferred_cars.clear()
    
    # ============== CLASS FILTERS ==============
    
    def get_enabled_classes(self) -> set:
        """Get enabled car classes for candidate selection."""
        settings = getattr(self, "_settings", None)
        if settings is None:
            return set()
        return set(getattr(settings, "enabled_classes", set()))
    
    def set_enabled_classes(self, classes):
        """Set enabled car classes for candidate selection."""
        settings = getattr(self, "_settings", None)
        if settings is None:
            return
        settings.enabled_classes = set(classes)
    
    # ============== CUSTOM WEIGHTS ==============
    
    def set_custom_weight(self, key: str, value: float):
        """Set a single custom weight by key (see get_weights())."""
        field = WEIGHT_FIELDS.get(key)
        if field is None:
            return
        settings = getattr(self, "_settings", None)
        if settings is None:
            return
        setattr(settings, field, float(value))
    
    def get_custom_weights(self) -> Dict[str, float]:
        """Get current custom weights as dict."""
        settings = getattr(self, "_settings", None)
        if settings is None:
            return {}
        return settings.get_weights()

    def get_cooldown_config(self) -> Dict[str, Any]:
        """Get the active cooldown configuration (seconds, intensity, toggles)."""
        settings = getattr(self, "_settings", None)
        if settings is None:
            return {
                "cooldown_seconds": 40,
                "intensity_threshold": 0.8,
                "enabled": True,
                "hard_exclude": True
            }
        return settings.get_cooldown_config()
    
    def _apply_preferred_bias(self, candidates: List[AutopilotCandidate]) -> List[AutopilotCandidate]:
        """Boost preferred cars in the candidate scores."""
        focus_bonus = self._focus_bonus
        if (not self._preferred_cars and not focus_bonus) or not candidates:
            return candidates
        for c in candidates:
            if c.slot_id in self._preferred_cars:
                c.score += self._preferred_bonus
            c.score += focus_bonus.get(c.slot_id, 0.0)
        return sorted(candidates, key=lambda x: x.score, reverse=True)

    def set_focus_bonus(self, bonus):
        """Sustituye el bonus del modo 'mi coche' ({slot: puntos}); {} lo desactiva."""
        self._focus_bonus = dict(bonus or {})
    
    def _apply_class_filter(self, candidates: List[AutopilotCandidate]) -> List[AutopilotCandidate]:
        """Filter candidates by enabled classes (no-op if none enabled)."""
        enabled = self.get_enabled_classes()
        if not enabled or not candidates:
            return candidates
        filtered = [c for c in candidates if c.car_class in enabled]
        return filtered if filtered else candidates
    
    def _session_mode(self):
        from models.session_mode import classify_session
        return classify_session(self.get_session_info_from_buffer())

    def _is_timed_session(self) -> bool:
        return DriverAutopilot._session_mode(self).timed

    @staticmethod
    def _timed_session_candidates(cars, mode=None, reference_cars=None):
        """Practice rewards personal progress; qualifying rewards grid gains."""
        import math
        from models.session_mode import SessionMode
        mode = mode or SessionMode.PRACTICE
        class_times = {}
        for car in reference_cars if reference_cars is not None else cars:
            best = car.best_lap_time
            if math.isfinite(best) and best > 0:
                class_times.setdefault(car.car_class_raw, []).append((best, car.slot_id))
        candidates = []
        for car in cars:
            if not math.isfinite(car.speed) or car.speed < 30:
                continue
            times = class_times.get(car.car_class_raw, [])
            best = min((t for t, _ in times), default=None)
            personal = car.best_lap_time
            valid_pb = math.isfinite(personal) and personal > 0
            score = 45.0
            interest = "coverage"
            if best and valid_pb:
                score += 12.0 * max(0.0, 1.0 - (personal - best) / (best * 0.05))
            estimate = car.estimated_lap_time
            if (best and math.isfinite(estimate) and 0.85 * best <= estimate <= 1.15 * best
                    and car.current_sector_time_1 > 0 and car.time_into_lap > 10
                    and car.time_into_lap < estimate):
                improving = not valid_pb or estimate < personal - 0.001
                if improving:
                    interest = "lap_improvement"
                    if estimate < best - 0.001:
                        interest = "class_best_attempt"
                    if mode == SessionMode.QUALIFYING:
                        # Compare within the class, including records from cars
                        # currently in the garage. No cross-class grid gains.
                        gains = sum(1 for t, slot in times
                                    if slot != car.slot_id and estimate < t - 0.001
                                    and (not valid_pb or t <= personal))
                        if gains and interest != "class_best_attempt":
                            interest = "grid_gain_attempt"
                        score += 8.0 + min(24.0, 6.0 * gains)
                        if estimate < best - 0.001:
                            score += 26.0
                        if gains or estimate < best - 0.001:
                            score += 8.0 * min(1.0, car.time_into_lap / estimate)
                    else:
                        score += 20.0
                        if valid_pb:
                            score += min(18.0, (personal - estimate) / best * 400)
                        if estimate < best - 0.001:
                            score += 8.0
            candidates.append(AutopilotCandidate(
                slot_id=car.slot_id, driver_name=car.driver_name,
                car_class=car.car_class.value if car.car_class else car.car_class_raw,
                position=car.position, score=score, interest=interest))
        return sorted(candidates, key=lambda candidate: candidate.score, reverse=True)

    def get_top_candidates_with_score(self) -> List[AutopilotCandidate]:
        """Get top candidates with scores using vectorized scoring."""
        cars = self.get_cars_from_buffer()
        if not cars:
            return []
        
        reference_cars = cars
        cars = self._filter_problematic_cars(cars)
        if not cars:
            return []
        
        if self._is_timed_session():
            candidates = self._timed_session_candidates(cars, DriverAutopilot._session_mode(self), reference_cars)
            if self._mode in (AutopilotMode.AUTO_SESSION, AutopilotMode.WHOLE_GRID):
                self._apply_timed_coverage(candidates, cars)
        elif self._vectorized_scorer and self._use_enhanced:
            candidates = self._get_top_candidates_vectorized(cars)
        else:
            candidates = []
            if self._use_enhanced:
                # Batch the enhanced board analysis ONCE instead of letting
                # _calculate_score re-fetch cars and recompute phase/battles/
                # class/overtake predictions once PER CAR for the same board
                # (O(n^2) -> O(n)).
                enhanced_scores = self._calculate_enhanced_scores(cars)
                for car in cars:
                    candidates.append(AutopilotCandidate(
                        slot_id=car.slot_id,
                        driver_name=car.driver_name,
                        car_class=car.car_class.value if car.car_class else car.car_class_raw,
                        position=car.position,
                        score=enhanced_scores.get(car.slot_id, 50.0)
                    ))
            else:
                for car in cars:
                    score = self._calculate_score_basic(car)
                    candidates.append(AutopilotCandidate(
                        slot_id=car.slot_id,
                        driver_name=car.driver_name,
                        car_class=car.car_class.value if car.car_class else car.car_class_raw,
                        position=car.position,
                        score=score
                    ))
            candidates = sorted(candidates, key=lambda x: x.score, reverse=True)
        
        candidates = self._apply_preferred_bias(candidates)
        candidates = self._apply_class_filter(candidates)
        # Apply after score clipping, so high-scoring classes cannot completely
        # hide a neglected class. Existing sporting shot protection still wins.
        if self._mode == AutopilotMode.AUTO_SESSION and not self._is_timed_session():
            from models.session_mode import SessionMode
            tracker = getattr(self, "_class_focus_tracker", None)
            if tracker and self._session_mode() == SessionMode.RACE:
                for candidate in candidates:
                    candidate.score = max(0.0, candidate.score + 60.0 * tracker.get_adjustment(candidate.car_class))
                candidates.sort(key=lambda c: c.score, reverse=True)
        return candidates

    def _apply_long_shot_bias(self, candidates, confirmed_live=None):
        """Prefer a viable alternative after a long unprotected sporting shot."""
        if self._mode not in (AutopilotMode.AUTO_SESSION, AutopilotMode.WHOLE_GRID):
            return
        if len(candidates) < 2 or not self._active or self._impact_detected or self._pinned_car.is_pinned:
            return
        session = self.get_session_info_from_buffer()
        if not session or self._is_fcy_active(session):
            return
        slot = self._last_focus_slot
        current = next((c for c in candidates if c.slot_id == slot), None)
        if current is None or not any(c.slot_id != slot and c.score > 0 for c in candidates):
            return
        elapsed = (datetime.now() - self._last_focus_change_time).total_seconds()
        protected = self.sporting_replay_protection_remaining() > 0
        factor = long_shot_factor(session, elapsed, protected)
        if factor < 1.0:
            # Only consult the API on a real decision and when a penalty is
            # needed. The enhanced loop passes its existing replay status.
            if confirmed_live is None:
                try:
                    confirmed_live = self._client.get_replay_status() is False
                except Exception:
                    confirmed_live = False
            if not confirmed_live:
                return
            current.score *= factor
            candidates.sort(key=lambda c: c.score, reverse=True)
    
    def _apply_timed_coverage(self, candidates, cars):
        """Bounded class compensation and practice rotation; no forced cut."""
        tracker = getattr(self, "_class_focus_tracker", None)
        session = self.get_session_info_from_buffer()
        now = datetime.now()
        delta = (now - self._last_class_compensation_update).total_seconds()
        self._last_class_compensation_update = now
        if (tracker and session and session.game_phase == 5
                and self._active and not self._impact_detected and not self._is_fcy_active(session)):
            eligible = {c.slot_id for c in candidates}
            classes = [c.car_class_raw for c in cars if c.slot_id in eligible]
            tracker.update_compensations(classes, max(0.0, min(delta, 2.0)))
            for candidate in candidates:
                candidate.score += 60.0 * tracker.get_adjustment(candidate.car_class)
        from models.session_mode import SessionMode
        if DriverAutopilot._session_mode(self) == SessionMode.PRACTICE:
            for candidate in candidates:
                last = self._last_focused_time.get(candidate.slot_id)
                if last is None:
                    candidate.score += 15.0
                elif candidate.slot_id == self._last_focus_slot:
                    elapsed = (now - self._last_focus_change_time).total_seconds()
                    candidate.score -= min(25.0, max(0.0, elapsed - 20.0) * 0.5)
                else:
                    candidate.score += min(15.0, max(0.0, (now - last).total_seconds()) / 8.0)
        candidates.sort(key=lambda c: c.score, reverse=True)

    def _is_fcy_active(self, session_info) -> bool:
        """Full-course yellow active (supports int from shared memory or str from REST)."""
        if session_info.game_phase != 5:
            return False
        yellow_state = getattr(session_info, 'yellow_flag_state', 0)
        if isinstance(yellow_state, str):
            return yellow_state not in ("", "None", "0", "NONE")
        return bool(yellow_state)

    def _get_top_candidates_vectorized(self, cars: List[RaceCar]) -> List[AutopilotCandidate]:
        """Get top candidates using NumPy vectorized scoring."""
        self._iteration_count += 1
        
        self._update_phase_and_battles(cars)
        
        delta_seconds = (datetime.now() - self._last_class_compensation_update).total_seconds()
        self._last_class_compensation_update = datetime.now()
        
        car_classes = list(set(c.safe_get('car_class_raw', '') for c in cars if c.safe_get('car_class_raw')))
        
        session_info = self.get_session_info_from_buffer()
        is_fcy = False
        if session_info and hasattr(session_info, 'game_phase'):
            is_fcy = self._is_fcy_active(session_info)
        
        with self._state_lock:
            impact = self._impact_detected
            frozen = self._class_compensation_frozen
        
        should_freeze = is_fcy or impact
        
        if should_freeze and not frozen:
            with self._state_lock:
                self._class_compensation_frozen = True
            focused_class = self._current_focus_car.safe_get('car_class_raw') if self._current_focus_car else None
            if focused_class and self._class_focus_tracker:
                self._class_focus_tracker.freeze_accumulation(focused_class)
                logger.info("[ClassCompensation] FREEZED - FCY/Impact detected")
        
        if not should_freeze and frozen:
            with self._state_lock:
                self._class_compensation_frozen = False
            focused_class = self._current_focus_car.safe_get('car_class_raw') if self._current_focus_car else None
            if focused_class and self._class_focus_tracker:
                self._class_focus_tracker.unfreeze_accumulation(focused_class)
                logger.info("[ClassCompensation] UNFREEZED")
        
        if self._class_focus_tracker:
            self._class_focus_tracker.register_classes(car_classes)
            self._class_focus_tracker.update_compensations(car_classes, delta_seconds)
        
        if self._overtake_predictor:
            for c in cars:
                self._overtake_predictor.update_lap_data(c)
        
        weights = {}
        phase = None
        if self._phase_calculator:
            weights = self._phase_calculator.get_phase_weights()
            phase = self._phase_calculator.current_phase
        
        mode_weights = self._effective_weights()
        if mode_weights:
            for key, value in mode_weights.items():
                if key in weights:
                    weights[key] = weights[key] * value
                else:
                    weights[key] = value
        
        battle_intensities = {}
        if self._battle_tracker:
            for car in cars:
                battle = self._battle_tracker.get_battle_for_car(car.slot_id)
                if battle:
                    battle_intensities[car.slot_id] = battle.intensity_score
        
        overtake_predictions = {}
        if self._overtake_predictor:
            predictions = self._overtake_predictor.get_all_predictions(cars, calculate_trends=True)
            for pred in predictions:
                if pred.is_imminent:
                    overtake_predictions[pred.chaser_id] = pred.likelihood
        
        class_adjustments = {}
        if self._class_focus_tracker:
            for car_class in car_classes:
                class_adjustments[car_class] = self._class_focus_tracker.get_adjustment(car_class)
        
        focus_time = (datetime.now() - self._last_focus_change_time).total_seconds()
        
        cooldown_config = self._settings.get_cooldown_config() if self._settings else {
            "cooldown_seconds": 40,
            "intensity_threshold": 0.8,
            "enabled": True,
            "hard_exclude": True
        }
        
        cooldown_last_focused = {
            slot_id: ts.timestamp() for slot_id, ts in self._last_focused_time.items()
        }
        
        scored = self._vectorized_scorer.calculate_all_scores(
            cars=cars,
            weights=weights,
            phase=phase,
            battle_intensities=battle_intensities,
            overtake_predictions=overtake_predictions,
            focus_slot=self._last_focus_slot,
            focus_time_seconds=focus_time,
            class_adjustments=class_adjustments,
            cooldown_last_focused=cooldown_last_focused,
            cooldown_seconds=cooldown_config.get("cooldown_seconds", 40.0),
            cooldown_intensity_threshold=cooldown_config.get("intensity_threshold", 0.8),
            cooldown_enabled=cooldown_config.get("enabled", True)
        )
        
        slot_to_car = {c.slot_id: c for c in cars}
        
        cooldown_seconds_val = cooldown_config.get("cooldown_seconds", 40.0)
        cooldown_hard_exclude = cooldown_config.get("hard_exclude", True)
        current_time = datetime.now().timestamp()
        
        candidates = []
        for slot_id, score in scored:
            car = slot_to_car.get(slot_id)
            if not car:
                continue
            
            # Keep the current shot eligible, and honor the intense-battle exception.
            if (cooldown_config.get("enabled", True) and cooldown_hard_exclude
                    and slot_id != self._last_focus_slot
                    and battle_intensities.get(slot_id, 0.0) < cooldown_config.get("intensity_threshold", 0.8)
                    and slot_id in self._last_focused_time):
                last_focused = self._last_focused_time[slot_id]
                # Safe cooldown calculation - handle both datetime and float timestamps
                try:
                    if hasattr(last_focused, 'timestamp'):
                        last_ts = last_focused.timestamp()
                    else:
                        last_ts = last_focused
                    seconds_since = current_time - last_ts
                    if seconds_since < cooldown_seconds_val:
                        continue
                except Exception:
                    # If error, continue (skip cooldown check)
                    pass
            
            candidates.append(AutopilotCandidate(
                slot_id=slot_id,
                driver_name=car.driver_name,
                car_class=car.car_class.value if car.car_class else car.car_class_raw,
                position=car.position,
                score=score,
                interest=("overtake_attempt" if overtake_predictions.get(slot_id, 0) > 0
                          else "battle" if battle_intensities.get(slot_id, 0) > 0
                          else "coverage")
            ))
        
        return candidates
    
    def get_top3_candidates(self) -> List[AutopilotCandidate]:
        """Get top 3 candidates."""
        return self.get_top_candidates_with_score()[:3]
    
    def get_class_compensations(self) -> dict:
        """Get class compensation factors."""
        return self._class_compensation.copy()
    
    def get_incidents(self) -> List[Incident]:
        """Get recent incidents."""
        return []
    
    # ============== SCORING METHODS ==============
    
    def _calculate_score(self, car: RaceCar) -> float:
        """Calculate priority score for a car (thin wrapper, kept for API compat)."""
        if self._use_enhanced:
            return self._calculate_score_enhanced(car)
        return self._calculate_score_basic(car)
    
    def _calculate_score_enhanced(self, car: RaceCar) -> float:
        """Enhanced score for a single car (delegates to the batched board scan)."""
        cars = self.get_cars_from_buffer()
        if not cars:
            return 50.0
        scores = self._calculate_enhanced_scores(cars)
        return scores.get(car.slot_id, 50.0)
    
    def _calculate_enhanced_scores(self, cars: List[RaceCar]) -> Dict[int, float]:
        """Enhanced scoring for the whole board, computed ONCE per batch.

        This is the batched form of the old _calculate_score_enhanced, which
        ran the full board analysis (phase, battles, class compensation and
        overtake prediction) once per car, turning the candidate loop into an
        O(n^2) re-fetch of the same data. Here every board-wide step runs a
        single time and {slot_id: score} is returned.
        """
        if not cars:
            return {}
        
        self._iteration_count += 1
        
        # Update phase and battles
        self._update_phase_and_battles(cars)
        
        # Update class focus tracker
        delta_seconds = (datetime.now() - self._last_class_compensation_update).total_seconds()
        self._last_class_compensation_update = datetime.now()
        
        car_classes = list(set(c.car_class_raw for c in cars if c.car_class_raw))
        
        # Check FCY from session info
        session_info = self.get_session_info_from_buffer()
        is_fcy = False
        if session_info and hasattr(session_info, 'game_phase'):
            is_fcy = self._is_fcy_active(session_info)
        
        # Freeze/unfreeze compensation (thread-safe)
        with self._state_lock:
            impact = self._impact_detected
            frozen = self._class_compensation_frozen
        
        should_freeze = is_fcy or impact
        
        if should_freeze and not frozen:
            with self._state_lock:
                self._class_compensation_frozen = True
            focused_class = self._current_focus_car.car_class_raw if self._current_focus_car else None
            if focused_class and self._class_focus_tracker:
                self._class_focus_tracker.freeze_accumulation(focused_class)
                logger.info("[ClassCompensation] FREEZED - FCY/Impact detected")
        
        if not should_freeze and frozen:
            with self._state_lock:
                self._class_compensation_frozen = False
            focused_class = self._current_focus_car.car_class_raw if self._current_focus_car else None
            if focused_class and self._class_focus_tracker:
                self._class_focus_tracker.unfreeze_accumulation(focused_class)
                logger.info("[ClassCompensation] UNFREEZED")
        
        # Update compensations
        if self._class_focus_tracker:
            self._class_focus_tracker.register_classes(car_classes)
            self._class_focus_tracker.update_compensations(car_classes, delta_seconds)
        
        # Update overtake predictor
        if self._overtake_predictor:
            for c in cars:
                self._overtake_predictor.update_lap_data(c)
        
        # Get weights
        weights = {}
        phase = None
        if self._phase_calculator:
            weights = self._phase_calculator.get_phase_weights()
            phase = self._phase_calculator.current_phase
        
        for key, value in self._effective_weights().items():
            weights[key] = weights.get(key, 1.0) * value

        # Overtake predictions for the whole board, shared by every car
        predictions = None
        if self._overtake_predictor:
            predictions = self._overtake_predictor.get_all_predictions(cars, calculate_trends=True)
        
        scores: Dict[int, float] = {}
        for car in cars:
            score = 50.0
            
            # Proximity score
            proximity = self._calculate_proximity_score(car, cars)
            score += proximity * weights.get("proximity", 1.0) * 10
            
            # Position score
            position_score = self._calculate_position_score(car, cars, phase)
            score += position_score * weights.get("position", 1.0) * 10
            
            # Battle bonus
            if self._battle_tracker:
                battle = self._battle_tracker.get_battle_for_car(car.slot_id)
                if battle:
                    battle_score = battle.intensity_score * weights.get("battle", 1.0)
                    score += battle_score * 20
            
            # Overtake prediction bonus
            if predictions is not None:
                for pred in predictions:
                    if pred.chaser_id == car.slot_id and pred.is_imminent:
                        score += 20 * pred.likelihood * weights.get("overtake", 1.0)
            
            # Pitting penalty
            if car.pitting:
                score -= 30
            
            # Speed penalty - penalize stopped cars (use both sources)
            speed = getattr(car, 'speed', None)
            if speed is None or speed <= 0:
                speed = getattr(car, '_telemetry_speed', 0)
            
            if speed is None or speed <= 0:
                score -= 200
            
            # Focus time adjustment
            focus_time = (datetime.now() - self._last_focus_change_time).total_seconds()
            if car.slot_id == self._last_focus_slot:
                if focus_time < 5:
                    score *= 0.6
                elif focus_time < 10:
                    score *= 0.8
                elif focus_time > 40:
                    score *= 1.2
            
            # Class compensation
            class_adjustment = self._get_class_adjustment(car)
            score += class_adjustment * 10
            
            # Random noise
            score += random.uniform(-1, 1)
            
            scores[car.slot_id] = max(0, min(100, score))
        
        return scores
    
    def _calculate_score_basic(self, car: RaceCar) -> float:
        """Basic scoring without enhanced features."""
        # Preserve the established basic Balanced scoring scale. Other modes
        # still apply their explicit weights, including Custom.
        weights = {} if self._mode == AutopilotMode.BALANCED else self._effective_weights()
        base_score = (100 - car.position * 5) * weights.get("position", 1.0)
        
        # Class compensation
        car_class = car.car_class.value if car.car_class else car.car_class_raw
        comp = self._class_compensation.get(car_class, 1.0)
        
        # Battle bonus
        battle_bonus = 0
        if 0 < car.time_behind_next < 3.0:
            battle_bonus = 20
        
        if car.position <= 3 and car.time_behind_leader < 5:
            battle_bonus += 15
        
        # Pitting penalty
        if car.pitting:
            base_score -= 30
        
        # Speed penalty - penalize cars confirmed stopped (speed known and <= 0)
        speed = getattr(car, 'speed', None)
        if speed is None:
            speed = getattr(car, '_telemetry_speed', None)

        if speed is not None and speed <= 0:
            base_score -= 200  # Strong penalty for stopped cars
        
        return max(0, (base_score * comp) + battle_bonus * weights.get("battle", 1.0))
    
    # ============== CANDIDATE SELECTION ==============
    
    def _select_candidate(self, candidates: Optional[List[AutopilotCandidate]] = None, allow_ml: bool = True, confirmed_live=None) -> Optional[AutopilotCandidate]:
        """Select best candidate to focus on.

        Accepts an optional pre-computed candidate list so callers that already
        adjusted scores (e.g. LSTM integration) do not have them discarded by a
        second get_top_candidates_with_score() re-fetch (H5).
        """
        if candidates is None:
            cars = self.get_cars_from_buffer()
            if not cars:
                return None
            
            # Filter out problematic cars
            cars = self._filter_problematic_cars(cars)
            if not cars:
                return None
            
            # Update phase and battles
            self._update_phase_and_battles(cars)
            
            # Get all candidates with scores
            candidates = self.get_top_candidates_with_score()
            if not candidates:
                return None
        
        # Revalidate scored candidates against current data before ML or random selection.
        latest = self.get_cars_from_buffer()
        if latest:
            allowed = {car.slot_id for car in self._filter_problematic_cars(latest)}
            candidates = [candidate for candidate in candidates if candidate.slot_id in allowed]
        if not candidates:
            return None
        if self._current_focus_in_pits():
            return candidates[0]
        self._apply_long_shot_bias(candidates, confirmed_live)

        # Use ML if enabled
        if (allow_ml and self._mode != AutopilotMode.AUTO_SESSION and not self._is_timed_session()
                and self._learning_enabled and self._learning_engine):
            ml_candidate = self._select_with_ml(candidates)
            if ml_candidate:
                with self._stats_lock:
                    self._stats['ml_decisions'] += 1
                return ml_candidate
        
        with self._stats_lock:
            self._stats['fallback_decisions'] += 1
        
        # Random mode - select random from top 5
        if self._random_mode and self._mode != AutopilotMode.AUTO_SESSION:
            top5 = candidates[:5]
            return random.choice(top5) if top5 else None
        
        # Check if should change from current focus
        if self._last_focus_slot is not None and self._last_focus_slot >= 0:
            current_score = 0
            for c in candidates:
                if c.slot_id == self._last_focus_slot:
                    current_score = c.score
                    break
            
            best = candidates[0]
            
            # Only change if conditions are met
            if self._should_change_car(self._last_focus_slot, best.slot_id, best.score, current_score):
                return best
            
            # Stay with current
            for c in candidates:
                if c.slot_id == self._last_focus_slot:
                    return c
            
            return None
        
        # No current focus - select best
        return candidates[0]
    
    def _select_with_ml(self, candidates: List[AutopilotCandidate]) -> Optional[AutopilotCandidate]:
        """Select candidate using ML prediction."""
        if not self._learning_engine or not candidates:
            return None
        
        try:
            cars = self.get_cars_from_buffer()
            if not cars:
                return None
            
            # Get features for current focused car or first candidate
            focused_car = self._current_focus_car if self._current_focus_car else candidates[0]
            features = self._extract_features_for_car(focused_car, cars)
            
            # Pass candidate slot IDs to ML for proper scoring
            candidate_slots = [c.slot_id for c in candidates]
            
            # Get ML prediction
            predicted_slot, confidence = self._learning_engine.predict_best_driver(
                features,
                self._last_focus_slot,
                candidate_slots
            )
            
            if predicted_slot is not None and confidence > 0.0 and confidence >= self._ml_confidence_threshold:
                # Find candidate with predicted slot and verify it's not stopped/pitting
                for c in candidates:
                    if c.slot_id == predicted_slot:
                        # Verify car is not stopped or pitting
                        car = next((x for x in cars if x.slot_id == predicted_slot), None)
                        if car:
                            speed = getattr(car, 'speed', 0) or getattr(car, '_telemetry_speed', 0) or 0
                            if speed <= 0 or self._is_pit_or_garage(car):
                                logger.info(f"[DriverAutopilot] ML selected car {predicted_slot} is stopped/pitting, using fallback")
                                break
                        logger.info(f"[DriverAutopilot] ML selected: slot={predicted_slot} conf={confidence:.2f}")
                        return c
                # Slot not in candidates - log warning, fall through to fallback
                logger.info(f"[DriverAutopilot] ML recommended slot {predicted_slot} not in candidates, using fallback")
            
        except Exception as e:
            logger.warning(f"[DriverAutopilot] ML prediction error: {e}")
        
        # Return None to use fallback (standard scoring)
        return None
    
    # ============== RUN LOOP ==============
    
    def resume_after_replay(self):
        """Return ownership of the live shot to the automatic director.

        ReplayManager has independently changed LMU's focus. The cached
        pre-replay slot is no longer evidence of the visible live shot.
        Forget it so even the same sporting candidate is explicitly selected.
        Keep operator pin and mode preferences unchanged.
        """
        if self._active:
            return
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError("Previous driver worker has not stopped")
        self._last_focus_slot = None
        self._current_focus_car = None
        self._current_decision = None
        self._lstm_focus_positions.clear()
        self.current_focus_interest = None
        logger.info("[DriverAutopilot] Live return: invalidated previous focus; selecting a fresh shot")
        self.start()

    def start(self):
        """Start the autopilot."""
        if self._active:
            return
        
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError("Previous driver worker has not stopped")
        self._stop_event.clear()
        # Start the data producer from parent class
        super().start()
        
        self._active = True
        
        # Use learning loop if enabled, otherwise use standard loop
        if self._learning_enabled:
            self._thread = threading.Thread(target=self._run_loop_v2, daemon=True)
        else:
            self._thread = threading.Thread(target=self._run_loop_sync, daemon=True)
        
        self._thread.start()
        
        # Publish event
        self._event_bus.publish(
            EventType.DRIVER_AUTOPILOT_STARTED,
            {"interval": self._interval, "mode": self._mode.value, "learning": self._learning_enabled},
            "DriverAutopilot"
        )
        logger.info(f"[DriverAutopilot] Started (learning: {self._learning_enabled})")
    
    def stop(self):
        """Stop the autopilot."""
        if not self._active:
            return
        
        self._active = False
        self._stop_event.set()
        if self._thread:
            if self._thread is not threading.current_thread():
                self._thread.join(timeout=2)
            if self._thread.is_alive():
                logger.warning("[DriverAutopilot] Worker still stopping")
                self._data_producer.stop()
                return
            self._thread = None
        # Evaluate current decision before stopping
        if self._current_decision:
            self._evaluate_current_decision()
        
        # Save models if learning enabled
        if self._learning_enabled and self._learning_engine:
            self._learning_engine.save()
        
        # Stop data producer from parent class
        super().stop()
        
        # Publish event
        self._event_bus.publish(
            EventType.DRIVER_AUTOPILOT_STOPPED,
            None,
            "DriverAutopilot"
        )
        logger.info("[DriverAutopilot] Stopped")
    
    def _forward_incident(self, incident):
        """Forward incident from detector to callbacks."""
        logger.info(
            f"[DriverAutopilot] Forwarding incident: {getattr(incident, 'type_str', getattr(incident, 'type', '?'))} "
            f"- slot={getattr(incident, 'driver_id', getattr(incident, 'slot_id', 0))} "
            f"event_time={getattr(incident, 'game_time', 0.0):.1f}s")
        for callback in self._incident_detected_callbacks:
            try:
                callback(incident)
            except Exception as e:
                logger.error(f"[DriverAutopilot] Incident callback error: {e}")
    
    def _automatic_control_allowed(self):
        gate = getattr(getattr(self, "_race_data", None), "automatic_control_allowed", None)
        return bool(gate()) if callable(gate) else True

    def _refresh_control_generation(self):
        getter = getattr(self._race_data, "control_generation", None)
        generation = getter() if callable(getter) else None
        if generation is None or generation == getattr(self, "_control_generation", None):
            return
        previous_generation = getattr(self, "_control_generation", None)
        self._control_generation = generation
        # A slot number can be reused by a different driver after a session change.
        if previous_generation is not None:
            if self._pinned_car.is_pinned:
                self._pinned_car.unpin()
            self.clear_preferred_cars()
        self._last_focus_slot = None
        self._current_focus_car = None
        self._current_decision = None
        self.current_focus_interest = None
        self._last_focused_time.clear()
        self._lstm_focus_positions.clear()
        self._previous_cars_state.clear()
        self._previous_positions.clear()
        self._reset_impact()
        if self._class_focus_tracker:
            self._class_focus_tracker.reset()
        if self._phase_calculator:
            self._phase_calculator.reset()
        if self._battle_tracker:
            self._battle_tracker.update_battles([])
        if self._overtake_predictor:
            self._overtake_predictor.reset_gap_history()
        self._last_class_compensation_update = datetime.now()

    def _run_loop_sync(self):
        """Synchronous version of run loop for threading."""
        while self._active:
            try:
                if not self._automatic_control_allowed():
                    self._stop_event.wait(0.5)
                    continue
                self._refresh_control_generation()
                # Check pinned car first
                if self._pinned_car.is_pinned:
                    pinned_id = self._pinned_car.pinned_car_id
                    if pinned_id != self._last_focus_slot and not self._stop_event.is_set():
                        self._focus_on_car(pinned_id)
                else:
                    # Select and focus on best candidate
                    candidate = self._select_candidate()
                    if candidate and candidate.slot_id != self._last_focus_slot and not self._stop_event.is_set():
                        self._focus_sporting_candidate(candidate.slot_id, candidate.interest)
                
                # Wait interval
                interval = self._get_next_interval()
                self._wait_for_next_decision(interval)
                
            except Exception as e:
                logger.error(f"[DriverAutopilot] Error: {e}")
                self._stop_event.wait(1)
    
    def _run_loop_v2(self):
        """Enhanced run loop with learning capabilities (matching old V2 behavior)."""
        self._focus_start_time = datetime.now()
        self._save_previous_state()
        
        while self._active:
            try:
                if not self._automatic_control_allowed():
                    self._current_decision = None
                    self._stop_event.wait(0.5)
                    continue
                self._refresh_control_generation()
                # Evaluate previous decision with real feedback
                if self._current_decision:
                    self._evaluate_current_decision()
                
                # Check minimum interval before making changes
                if self._last_focus_slot is not None and self._last_focus_change_time:
                    elapsed = (datetime.now() - self._last_focus_change_time).total_seconds()
                    if elapsed < self._interval and not self._current_focus_in_pits():
                        # Still in minimum interval, just sleep and continue
                        remaining = self._interval - elapsed
                        self._wait_for_next_decision(min(remaining, self._interval))
                        continue
                
                # Check pinned car first
                if self._pinned_car.is_pinned:
                    pinned_id = self._pinned_car.pinned_car_id
                    if pinned_id != self._last_focus_slot:
                        self._save_previous_state()
                        self._focus_on_car(pinned_id)
                        self._record_decision(pinned_id)
                else:
                    # Get candidates with scores
                    candidates = self.get_top_candidates_with_score()
                    if not candidates:
                        logger.debug("[DriverAutopilot] No candidates after filter")
                        self._stop_event.wait(self._interval)
                        continue
                    
                    # Check if we're in replay mode - skip ML/LSTM during replay
                    replay_status = None
                    try:
                        replay_status = self._client.get_replay_status()
                    except Exception:
                        pass
                    is_replay = replay_status is True
                    
                    # Skip LSTM and ML during replay (data is not real)
                    if is_replay:
                        logger.debug("[DriverAutopilot] In replay mode - skipping ML/LSTM")
                    elif (self._mode != AutopilotMode.AUTO_SESSION and not self._is_timed_session()
                          and self._lstm_enabled and self._lstm_integrator):
                        try:
                            cars = self.get_cars_from_buffer()
                            # Filter to only cars on track for LSTM predictions
                            cars = [c for c in cars if getattr(c, 'is_on_track', True)]
                            session_info = self.get_session_info_from_buffer()
                            
                            # Update LSTM state and collect data for all cars
                            for car in cars:
                                battle = self._battle_tracker.get_battle_for_car(car.slot_id) if self._battle_tracker else None
                                battle_intensity = battle.intensity_score if battle else 0.0
                                
                                # Update predictor
                                self._lstm_predictor.update_car_state(car, cars, session_info, battle_intensity)
                                
                                # Collect training data
                                if self._lstm_collector:
                                    features = {
                                        'position': car.position,
                                        'time_behind_leader': car.time_behind_leader,
                                        'time_behind_next': car.time_behind_next,
                                        'last_lap_time': car.last_lap_time,
                                        'best_lap_time': car.best_lap_time,
                                        'lap_distance': car.lap_distance,
                                        'speed': car.speed,
                                        'fuel_fraction': car.fuel_fraction,
                                        'battery_percent': safe_getattr_safe(car, 'battery_percent', 0.0),
                                        'tire_wear_front': safe_getattr_safe(car, 'tire_wear_front', 0.0),
                                        'tire_wear_rear': safe_getattr_safe(car, 'tire_wear_rear', 0.0),
                                        'is_pitting': car.pitting if hasattr(car, 'pitting') else False,
                                        'position_change': safe_getattr_safe(car, 'position_change', 0),
                                        'battle_intensity': battle_intensity,
                                        'penalties': safe_getattr_safe(car, 'penalties', 0),
                                        'cuts': safe_getattr_safe(car, 'cuts', 0),
                                        'car_class_raw': safe_getattr_safe(car, 'car_class_raw'),
                                    }
                                    # Same normalized vector the live inference
                                    # path uses, so training inputs == inference inputs.
                                    feature_vector = None
                                    if extract_features is not None:
                                        try:
                                            feature_vector = extract_features(
                                                car, cars, session_info, battle_intensity
                                            ).tolist()
                                        except Exception:
                                            feature_vector = None
                                    self._lstm_collector.record_frame(
                                        car.slot_id, features, feature_vector=feature_vector
                                    )
                            
                            # Adjust candidate scores with LSTM predictions
                            lstm_scores = self._lstm_integrator.get_integrated_driver_scores(
                                candidates,
                                self._last_focus_slot,
                                {}
                            )
                            
                            for c in candidates:
                                if c.slot_id in lstm_scores:
                                    c.score = lstm_scores[c.slot_id]
                            
                            # Re-sort candidates by adjusted scores
                            candidates.sort(key=lambda x: x.score, reverse=True)
                        except Exception as e:
                            logger.debug(f"[DriverAutopilot] LSTM adjustment error: {e}")
                    
                    # Use selection logic from _select_candidate instead of always taking first
                    candidate = self._select_candidate(candidates=candidates, allow_ml=not is_replay,
                                                       confirmed_live=replay_status is False)
                    if not candidate:
                        logger.debug("[DriverAutopilot] No candidate selected")
                        self._stop_event.wait(self._interval)
                        continue
                    
                    # Check if should change
                    should_change = True
                    current_score = 0
                    
                    # Check if current focused car is pitting - force switch if in boxes
                    current_car_is_pitting = self._current_focus_in_pits()
                    if self._last_focus_slot is not None and self._last_focus_slot >= 0:
                        # Get current car data
                        cars_all = self.get_cars_from_buffer()
                        for c in cars_all:
                            if c.slot_id == self._last_focus_slot:
                                current_car_is_pitting = current_car_is_pitting or self._is_pit_or_garage(c)
                                break
                        
                        for c in candidates:
                            if c.slot_id == self._last_focus_slot:
                                current_score = c.score
                                break
                        
                        # Force switch if current car is pitting
                        if current_car_is_pitting:
                            logger.info(f"[DriverAutopilot] Current car is pitting - forcing switch")
                            should_change = True
                        elif current_score > 0:
                            should_change = self._should_change_car(
                                self._last_focus_slot, 
                                candidate.slot_id, 
                                candidate.score, 
                                current_score
                            )
                    
                    if candidate.slot_id != self._last_focus_slot and should_change and not self._stop_event.is_set():
                        logger.info(
                            "[DriverAutopilot] CHANGING to slot {} from {} | score={:.2f} "
                            "previous_score={:.2f} class={} position={} candidates={}",
                            candidate.slot_id, self._last_focus_slot, candidate.score,
                            current_score, candidate.car_class, candidate.position,
                            [(c.slot_id, round(c.score, 2)) for c in candidates[:5]],
                        )
                        self._save_previous_state()
                        if not self._focus_sporting_candidate(candidate.slot_id, candidate.interest):
                            self._stop_event.wait(0.5)
                            continue
                        
                        # Don't record ML decisions during replay
                        try:
                            if not self._client.is_replay_active():
                                self._record_decision(candidate.slot_id)
                        except Exception:
                            self._record_decision(candidate.slot_id)
                
                # Run incident detection
                # DISABLED: only shared-memory accident detection (check_impacts) via
                # the telemetry service is used. REST-based detection (spins, contacts,
                # gaps, stopped cars) and duplicate shared-memory detection are off.
                
                interval = self._get_next_interval()
                self._wait_for_next_decision(interval)
                
            except Exception as e:
                logger.error(f"[DriverAutopilot] Error: {e}")
                self._stop_event.wait(1)
    
    # ============== MANUAL OVERRIDE HANDLING ==============
    
    # ============== FOCUS METHODS (OVERRIDE) ==============
     
    def _focus_on_car(self, slot_id: int, interest: Optional[str] = None):
        """Focus on a specific car and publish event."""
        if not self._automatic_control_allowed():
            return
        # Safe previous class extraction - handle None _current_focus_car
        previous_class = None
        if self._current_focus_car:
            try:
                if hasattr(self._current_focus_car, 'car_class_raw'):
                    previous_class = self._current_focus_car.car_class_raw
            except Exception:
                pass

        # Record outcome for previous focus car (LSTM training) with safe data extraction
        if self._lstm_collector and self._last_focus_slot and self._last_focus_slot != slot_id:
            prev_car = self._race_data.get_car_by_slot(self._last_focus_slot)
            if prev_car:
                stored_pos = self._lstm_focus_positions.get(self._last_focus_slot)
                prev_pos = safe_getattr_safe(prev_car, 'position', 0)
                
                # Real signal: positions gained/lost while the car was focused.
                position_change = 0
                overtake_occurred = False
                if stored_pos is not None and stored_pos > 0:
                    position_change = stored_pos - prev_pos
                    overtake_occurred = position_change > 0
                
                self._lstm_collector.record_outcome(self._last_focus_slot, {
                    'event': 'focus_change',
                    'position_change': position_change,
                    'overtake_occurred': overtake_occurred,
                    'pitted': safe_getattr_safe(prev_car, 'pitting', False),
                    'was_focused': True
                })
        
        if not self._automatic_control_allowed():
            return
        success = self._client.focus_driver(slot_id)
        if success:
            self._last_focus_slot = slot_id
            self._last_focus_change_time = datetime.now()
            # Publish context only after an accepted focus command.
            self.current_focus_interest = (slot_id, interest) if interest else None
            
            self._last_focused_time[slot_id] = datetime.now()
            
            # Update feature extractor for ML
            if self._feature_extractor:
                self._feature_extractor.update_focus_time()
            
            car = self._race_data.get_car_by_slot(slot_id)
            if car:
                self._current_focus_car = car
                
                # Track the position at focus time for the LSTM trainer
                if self._lstm_collector and self._lstm_enabled:
                    self._lstm_focus_positions[slot_id] = safe_getattr_safe(car, 'position', 0)
                
                # Update class focus tracker with safe attribute access
                if self._use_enhanced and self._class_focus_tracker:
                    new_class = safe_getattr_safe(car, 'car_class_raw')
                    self._class_focus_tracker.on_focus_changed(new_class, previous_class)
                
                self._notify_focus_change(car)
                
                # Publish focus changed event with safe attribute access
                self._event_bus.publish(
                    EventType.FOCUS_CHANGED,
                    {
                        "slot_id": safe_getattr_safe(car, 'slot_id', 0),
                        "driver_name": safe_getattr_safe(car, 'driver_name', ''),
                        "position": safe_getattr_safe(car, 'position', 0),
                        "car_class": safe_getattr_safe(car, 'car_class_raw', ''),
                        "sporting_interest": interest
                    },
                    "DriverAutopilot"
                )
                
                if self._use_enhanced:
                    phase_name = "Unknown"
                    if self._phase_calculator:
                        try:
                            phase_name = self._phase_calculator.current_phase.value
                        except Exception:
                            pass
                    logger.info(f"[DriverAutopilot] Focus: {car.driver_name} ({car.car_class}) Phase: {phase_name}")
    
    # ============== IMPACT DETECTION ==============
    
    def set_accident_autofocus(self, enabled: bool) -> None:
        """Enable or disable accident autofocus (focus on impacted car)."""
        self._accident_autofocus_enabled = bool(enabled)
        logger.info(f"[DriverAutopilot] Accident autofocus {'ON' if enabled else 'OFF'}")
    
    def is_accident_autofocus(self) -> bool:
        return self._accident_autofocus_enabled
    
    def on_impact_detected(self, magnitude: float, slot_id: int = 0):
        """Handle impact detection from telemetry.

        When accident autofocus is enabled, the autopilot freezes the class
        compensation (preventing focus drift) and focuses the impacted car.
        Regardless of the flag, the ACCIDENT_DETECTED event is always published
        so consumers (UI overlay, logging) can react.
        """
        self._event_bus.publish(
            EventType.ACCIDENT_DETECTED,
            {"magnitude": magnitude, "slot_id": slot_id},
            "DriverAutopilot"
        )
        logger.info(
            f"[DriverAutopilot] Impact detected: mag={magnitude:.2f} slot={slot_id} "
            f"autofocus={'ON' if self._accident_autofocus_enabled else 'OFF'}"
        )
        
        if not self._active or not self._accident_autofocus_enabled or not self._automatic_control_allowed():
            return
        
        with self._state_lock:
            self._impact_detected = True
            if self._impact_timer:
                self._impact_timer.cancel()
            timer = threading.Timer(10.0, self._reset_impact)
            timer.daemon = True
            self._impact_timer = timer
        
        try:
            if slot_id > 0:
                self._focus_on_car(slot_id)
        except Exception as e:
            logger.debug(f"[DriverAutopilot] Autofocus on impact failed: {e}")
        
        timer.start()
    
    def _reset_impact(self):
        """Reset impact detection flag."""
        with self._state_lock:
            self._impact_detected = False
            self._impact_timer = None

    # ============== TRACK LIMITS & FUEL EVENTS ==============

    def _autofocus_violator(self, slot_id: int):
        """Focus a driver that triggered a track-limit or fuel event.

        Reuses the accident-autofocus gate: when disabled, the event is
        still published but the camera keeps its current subject.
        """
        if not self._active or not self._accident_autofocus_enabled or slot_id < 0 or not self._automatic_control_allowed():
            return
        if self._impact_detected:
            return
        # Secondary events are editorial suggestions, not emergency cuts.
        now = time.monotonic()
        if now - getattr(self, "_last_secondary_focus", -1e9) < 30.0:
            return
        if self.sporting_replay_protection_remaining() > 0:
            return
        try:
            car = self._race_data.get_car_by_slot(slot_id)
            if car is None or not self._filter_problematic_cars([car]):
                return
            self._last_secondary_focus = now
            self._focus_on_car(slot_id)
        except Exception as e:
            logger.debug(f"[DriverAutopilot] Autofocus on violation failed: {e}")

    def on_track_limit_detected(self, event):
        """Handle a track-limit violation (cuts/penalty/invalidated lap).

        Publishes the event on the internal bus so consumers (camera
        autopilot, UI overlay, replay manager) can react. When accident
        autofocus is enabled the offending car is focused as well.
        """
        slot_id = getattr(event, 'slot_id', 0)
        vtype = getattr(event, 'violation_type', 'cut') or 'cut'
        steps = getattr(event, 'steps', 0)
        flag = getattr(event, 'flag', 0)
        driver_name = getattr(event, 'driver_name', '')

        event_type = EventType.PENALTY_CHANGED if vtype == 'penalty' else EventType.CUTS_CHANGED
        self._event_bus.publish(
            event_type,
            {
                "slot_id": slot_id,
                "driver_name": driver_name,
                "violation_type": vtype,
                "steps": steps,
                "flag": flag,
                "race_time": getattr(event, 'race_time', 0.0),
            },
            "DriverAutopilot"
        )
        logger.info(
            f"[DriverAutopilot] Track limit: slot={slot_id} '{driver_name}' "
            f"type={vtype} steps={steps}"
        )
        self._autofocus_violator(slot_id)

    def on_fuel_low(self, event):
        """Handle a low-fuel / pit-stop prediction event.

        Publishers FUEL_LOW on the internal bus so consumers (UI overlay,
        camera autopilot) can react; focus is only moved when the accident
        autofocus gate is enabled (shared preference).
        """
        slot_id = getattr(event, 'slot_id', 0)
        driver_name = getattr(event, 'driver_name', '')
        self._event_bus.publish(
            EventType.FUEL_LOW,
            {
                "slot_id": slot_id,
                "driver_name": driver_name,
                "fuel_liters": getattr(event, 'fuel_liters', 0.0),
                "fuel_capacity": getattr(event, 'fuel_capacity', 0.0),
                "fuel_percent": getattr(event, 'fuel_percent', 0.0),
                "laps_left": getattr(event, 'laps_left', 0.0),
                "predicted_stop_lap": getattr(event, 'predicted_stop_lap', 0),
                "scheduled_stops": getattr(event, 'scheduled_stops', 0),
            },
            "DriverAutopilot"
        )
        logger.info(
            f"[DriverAutopilot] Fuel low: slot={slot_id} '{driver_name}' "
            f"fuel={getattr(event, 'fuel_percent', 0.0):.1f}% "
            f"laps_left={getattr(event, 'laps_left', 0.0):.1f}"
        )
        self._autofocus_violator(slot_id)
    
    # ============== HELPER METHODS ==============
    
    @staticmethod
    def _is_pit_or_garage(car) -> bool:
        """Explicit pit/garage signals take priority over sporting scores."""
        if getattr(car, 'in_garage_stall', False) or getattr(car, 'pitting', False):
            return True
        status = getattr(car, 'pit_status', '') or ''
        status = str(getattr(status, 'value', status)).lower()
        status = ''.join(ch for ch in status if ch.isalnum())
        if status in ('2', '3', '4') or any(
            status.endswith(state) for state in
            ('entering', 'stopped', 'pitting', 'exiting', 'inpit', 'inpitbox', 'pitlane', 'garage')
        ):
            return True
        sector = str(getattr(car, 'sector', '') or '').upper()
        if 'PIT' in sector or 'GARAGE' in sector:
            return True
        # A stationary car before its first lap can still be in the garage
        # when REST has not populated the explicit flags yet.
        return (getattr(car, 'laps_completed', 0) <= 0
                and getattr(car, 'lap_distance', 0) <= 0
                and (getattr(car, 'speed', 0) or 0) <= 1)

    def _filter_problematic_cars(self, cars: List[RaceCar]) -> List[RaceCar]:
        """Exclude pit-lane and garage cars from all sporting selection modes."""
        return [c for c in cars if c.driver_name
                and not self._is_pit_or_garage(c)
                and not getattr(c, 'is_out_of_race', False)
                and not getattr(c, 'disconnected', False)]

    def _wait_for_next_decision(self, interval: float):
        """Interrupt normal shot timing for a pit entry using cached race data.

        No REST requests, scoring or ML inference are performed during this wait.
        A car already in the pits at the start of the wait does not cause a
        busy loop when no alternative is available.
        """
        deadline = time.monotonic() + max(0.0, interval)
        was_in_pits = self._current_focus_in_pits()
        while not self._stop_event.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0 or self._stop_event.wait(min(0.5, remaining)):
                return
            in_pits = self._current_focus_in_pits()
            if (in_pits and not was_in_pits
                    and not self._pinned_car.is_pinned
                    and not self._impact_detected):
                logger.info("[DriverAutopilot] Pit entry detected during shot; reconsidering focus")
                return
            was_in_pits = in_pits

    def _current_focus_in_pits(self) -> bool:
        if self._last_focus_slot is None:
            return False
        car = self._race_data.get_car_by_slot(self._last_focus_slot)
        return car is not None and self._is_pit_or_garage(car)

    def _focus_sporting_candidate(self, slot_id: int, interest: str = "coverage") -> bool:
        """Recheck the newest available data before issuing an automatic focus."""
        if not self._automatic_control_allowed():
            return False
        protection = getattr(self, "_timed_protection_remaining", None)
        if callable(protection) and slot_id != self._last_focus_slot:
            remaining = protection(self._last_focus_slot)
            if remaining is not None and remaining > 0 and not self._current_focus_in_pits():
                return False
        car = self._race_data.get_car_by_slot(slot_id)
        if car is None or not self._filter_problematic_cars([car]):
            logger.info(f"[DriverAutopilot] Rejected automatic focus slot={slot_id}: unavailable or pit/garage")
            return False
        self._focus_on_car(slot_id, interest)
        return self._last_focus_slot == slot_id

    # ============== LEARNING METHODS ==============
    # (extracted to DriverAutopilotLearningMixin in driver_autopilot_learning.py)