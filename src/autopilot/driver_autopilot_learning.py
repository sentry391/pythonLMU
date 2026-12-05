"""Driver Autopilot Learning Mixin - ML/Learning methods extracted from driver_autopilot.py"""
import os
import threading
from datetime import datetime
from typing import List, Optional, Dict, Any
from loguru import logger

from models.race_car import RaceCar
from autopilot.utils import safe_getattr_safe

LEARNING_AVAILABLE = False
FeatureExtractor = None
FeedbackEvaluator = None
LearningEngine = None
RaceState = None
try:
    from core.feature_extractor import RaceState
    from core.feature_extractor import FeatureExtractor
    from core.feedback_evaluator import FeedbackEvaluator
    from core.learning_engine import LearningEngine
    LEARNING_AVAILABLE = True
except ImportError:
    pass

TELEMETRY_EXPORT_DIR = "data/telemetry_snapshots"


class DriverAutopilotLearningMixin:
    """Mixin con métodos de aprendizaje/ML para DriverAutopilot."""

    # ============== LEARNING METHODS ==============

    def _save_previous_state(self):
        """Save current cars state before making a decision."""
        cars = self.get_cars_from_buffer()
        new_state = {}
        for car in cars:
            new_state[car.slot_id] = {
                'position': car.position,
                'time_behind_leader': car.time_behind_leader,
                'time_behind_next': car.time_behind_next,
                'lap_distance': car.lap_distance
            }
        with self._state_lock:
            self._previous_cars_state = new_state

    def _record_decision(self, slot_id: int):
        """Record a decision for learning."""
        with self._stats_lock:
            self._stats['total_decisions'] += 1

        if not self._learning_enabled or not self._learning_engine:
            return

        cars = self.get_cars_from_buffer()
        current_car = next((c for c in cars if c.slot_id == slot_id), None)

        if not current_car:
            return

        features = self._extract_features_for_car(current_car, cars)

        self._current_decision = {
            'slot_id': slot_id,
            'timestamp': datetime.now(),
            'features': features,
            'cars_state': cars
        }

    def _should_switch_early(self) -> bool:
        """Check if should switch early based on race conditions."""
        if not self._learning_enabled or not self._learning_engine:
            return False

        cars = self.get_cars_from_buffer()
        if not cars or not self._current_focus_car:
            return False

        try:
            current = next((c for c in cars if c.slot_id == self._current_focus_car.slot_id), None)
            if not current:
                return True

            with self._state_lock:
                prev_state = self._previous_cars_state.get(current.slot_id)
            if prev_state:
                prev_pos = prev_state.get('position', current.position)
                pos_loss = current.position - prev_pos
                if pos_loss >= 3:
                    return True
                if current.time_behind_leader > prev_state.get('time_behind_leader', 0) + 10:
                    return True
        except Exception:
            pass

        return False

    def _early_switch(self):
        """Perform an early switch."""
        self._stats['early_switches'] += 1
        candidate = self._select_candidate()
        if candidate:
            self._focus_on_car(candidate.slot_id)

    def _evaluate_current_decision(self):
        """Evaluate the previous decision."""
        if not self._current_decision or not self._learning_engine:
            return

        try:
            slot_id = self._current_decision['slot_id']
            cars = self.get_cars_from_buffer()
            current_car = next((c for c in cars if c.slot_id == slot_id), None)

            if not current_car:
                return

            feedback = self._simple_evaluate(current_car, cars)

            self._update_stats(feedback)

            self._learning_engine.record_decision(
                decision_type="driver",
                features=self._current_decision['features'],
                decision=slot_id,
                feedback=feedback
            )

            self._decision_history.append({
                'slot_id': slot_id,
                'timestamp': datetime.now(),
                'position': current_car.position,
                'battle_intensity': 0.0,
                'feedback': feedback
            })

            if len(self._decision_history) > 2000:
                self._decision_history = self._decision_history[-1000:]

            self._current_decision = None

        except Exception as e:
            logger.error(f"[DriverAutopilot] Evaluation error: {e}")

    def _simple_evaluate(self, car: RaceCar, cars: List[RaceCar]) -> float:
        """Simple evaluation of driver focus quality (0.0-1.0)."""
        feedback = 0.5

        if car.pitting:
            feedback -= 0.3

        position_ratio = car.position / max(len(cars), 1)
        if position_ratio < 0.3:
            feedback += 0.2
        elif position_ratio > 0.7:
            feedback -= 0.1

        if car.time_behind_next < 2.0:
            feedback += 0.2
        elif car.time_behind_next < 5.0:
            feedback += 0.1

        return max(0.0, min(1.0, feedback))

    def _update_stats(self, feedback: float):
        """Update statistics with new feedback."""
        with self._stats_lock:
            current_avg = self._stats['avg_feedback']
            count = self._stats['evaluations_done']
            self._stats['avg_feedback'] = (current_avg * count + feedback) / (count + 1)
            self._stats['evaluations_done'] = count + 1

    def _extract_features_for_car(self, car: RaceCar, cars: List[RaceCar]) -> Dict[str, float]:
        """Extract features using FeatureExtractor or fallback."""
        if self._feature_extractor and RaceState is not None:
            try:
                cars_dict = [
                    {
                        'slot_id': c.slot_id,
                        'position': c.position,
                        'time_behind_leader': c.time_behind_leader,
                        'time_behind_next': c.time_behind_next,
                        'lap_distance': c.lap_distance,
                        'speed': getattr(c, 'speed', 0.0),
                        'pitting': bool(getattr(c, 'pitting', False)),
                        'laps_completed': getattr(c, 'laps_completed', 0)
                    }
                    for c in cars
                ]
                race_state = RaceState(
                    cars=cars_dict,
                    session_time=0,
                    lap_number=max((c.laps_completed for c in cars), default=0),
                    track_status="green",
                    weather="dry",
                    is_racing=True
                )
                features = self._feature_extractor.extract(race_state, car.slot_id)
                if features:
                    return features
            except Exception as e:
                logger.debug(f"[DriverAutopilot] Feature extractor error: {e}")
        return self._get_basic_features(car, cars)

    def _get_basic_features(self, car: RaceCar, cars: List[RaceCar]) -> Dict[str, float]:
        """Basic feature extraction without ML."""
        features = {
            'position': float(car.position) / max(len(cars), 1),
            'time_behind_leader': getattr(car, 'time_behind_leader', 0.0) or 0.0,
            'time_behind_next': getattr(car, 'time_behind_next', 0.0) or 0.0,
            'lap_distance': getattr(car, 'lap_distance', 0.0) or 0.0,
            'is_pitting': 1.0 if getattr(car, 'pitting', False) else 0.0,
        }

        battle_intensity = 0.0
        if self._battle_tracker:
            battle = self._battle_tracker.get_battle_for_car(car.slot_id)
            if battle:
                battle_intensity = battle.intensity_score
        features['battle_intensity'] = battle_intensity

        return features

    def get_learning_stats(self) -> Dict[str, Any]:
        """Get learning statistics."""
        with self._stats_lock:
            stats = self._stats.copy()
        stats['learning_enabled'] = self._learning_enabled
        stats['is_trained'] = self.is_trained()
        return stats

    def add_manual_feedback(self, feedback: float) -> bool:
        """Add manual feedback for the current decision."""
        if not self._current_decision or not self._learning_engine:
            return False

        try:
            self._update_stats(feedback)
            self._learning_engine.record_decision(
                decision_type="driver",
                features=self._current_decision['features'],
                decision=self._current_decision['slot_id'],
                feedback=feedback
            )
            return True
        except Exception as e:
            logger.error(f"[DriverAutopilot] Manual feedback error: {e}")
            return False

    def get_current_decision_info(self) -> Optional[Dict[str, Any]]:
        """Get info about current decision."""
        return self._current_decision

    def get_recent_decisions(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent decisions."""
        return self._decision_history[-limit:] if self._decision_history else []

    def reset_learning(self):
        """Reset learning data."""
        if self._learning_engine:
            self._learning_engine.reset_learning()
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
        self._decision_history = []
        logger.info("[DriverAutopilot] Learning reset")

    def save_models(self):
        """Save learned models."""
        if self._learning_engine:
            self._learning_engine.save()
            logger.info("[DriverAutopilot] Models saved")

    def load_models(self):
        """Load learned models."""
        if self._learning_engine:
            self._learning_engine.load()
            logger.info("[DriverAutopilot] Models loaded")

    def force_train(self):
        """Force training of the model."""
        if self._learning_engine:
            self._learning_engine.train()
            logger.info("[DriverAutopilot] Model trained")

    def export_learning_data(self, filepath: str = "learning_data/driver_decisions.csv"):
        """Export learning data to CSV."""
        if not self._decision_history:
            logger.warning("[DriverAutopilot] No learning data to export")
            return

        try:
            os.makedirs(os.path.dirname(filepath), exist_ok=True)

            with open(filepath, 'w') as f:
                f.write("timestamp,slot_id,position,battle_intensity,feedback\n")
                for d in self._decision_history:
                    f.write(f"{d.get('timestamp', '')},{d.get('slot_id', '')},"
                           f"{d.get('position', '')},{d.get('battle_intensity', '')},"
                           f"{d.get('feedback', '')}\n")
            logger.info(f"[DriverAutopilot] Learning data exported to {filepath}")
        except Exception as e:
            logger.error(f"[DriverAutopilot] Export error: {e}")

    def is_learning_enabled(self) -> bool:
        """Check if learning is enabled."""
        return self._learning_enabled

    def is_trained(self) -> bool:
        """Check if model is trained."""
        if self._learning_engine:
            return self._learning_engine.is_trained()
        return False

    def enable_learning(self) -> bool:
        """Enable learning (if components available)."""
        if self._learning_enabled:
            return True

        if not LEARNING_AVAILABLE:
            try:
                from core.feature_extractor import FeatureExtractor, RaceState
                from core.feedback_evaluator import FeedbackEvaluator
                from core.learning_engine import LearningEngine

                self._feature_extractor = FeatureExtractor()
                self._feedback_evaluator = FeedbackEvaluator()
                self._learning_engine = LearningEngine(
                    max_memory=2000,
                    model_dir="models/driver"
                )
                self._learning_enabled = True
                logger.info("[DriverAutopilot] Learning enabled (lazy init)")
                self._restart_thread()
                return True
            except Exception as e:
                logger.error(f"[DriverAutopilot] Failed to enable learning: {e}")
                import traceback
                traceback.print_exc()
                return False
        else:
            self._learning_enabled = True
            logger.info("[DriverAutopilot] Learning enabled")
            self._restart_thread()
            return True

    def disable_learning(self):
        """Disable learning."""
        was_enabled = self._learning_enabled
        self._learning_enabled = False
        logger.info("[DriverAutopilot] Learning disabled")
        if was_enabled:
            self._restart_thread()

    def _restart_thread(self):
        """Restart the autopilot thread with the correct loop."""
        if not self._active:
            return

        self._active = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

        self._active = True
        if self._learning_enabled:
            self._thread = threading.Thread(target=self._run_loop_v2, daemon=True)
        else:
            self._thread = threading.Thread(target=self._run_loop_sync, daemon=True)

        self._thread.start()

    def get_feature_importance(self) -> Dict[str, float]:
        """Get feature importance from the model."""
        if self._learning_engine:
            return self._learning_engine.get_feature_importance()
        return {}

    def notify_manual_focus_change(self, slot_id: int, car: RaceCar):
        """Notify autopilot of manual focus change and capture telemetry."""
        super().notify_manual_focus_change(slot_id, car)

        if self._learning_enabled:
            self.capture_telemetry_snapshot(slot_id)

    def capture_telemetry_snapshot(self, human_slot_id: int) -> bool:
        """Capture a snapshot of race state when user manually changes focus."""
        from autopilot.driver_autopilot import TelemetrySnapshot
        try:
            cars = self.get_cars_from_buffer()
            if not cars:
                return False

            human_car = next((c for c in cars if c.slot_id == human_slot_id), None)
            if not human_car:
                return False

            candidates = self.get_top_candidates_with_score()
            autopilot_top_slot = candidates[0].slot_id if candidates else 0

            session_info = self.get_session_info_from_buffer()

            battle_intensities = {}
            if self._battle_tracker:
                for car in cars:
                    battle = self._battle_tracker.get_battle_for_car(car.slot_id)
                    if battle:
                        battle_intensities[car.slot_id] = battle.intensity_score

            position_scores = {}
            proximity_scores = {}
            for car in cars:
                pos_score = self._calculate_position_score(car, cars,
                    self._phase_calculator.current_phase if self._phase_calculator else None)
                position_scores[car.slot_id] = pos_score
                prox_score = self._calculate_proximity_score(car, cars)
                proximity_scores[car.slot_id] = prox_score

            gap_trends = {}
            if self._overtake_predictor:
                try:
                    closing = self._overtake_predictor.get_closing_battles()
                    for chaser_id, leader_id in closing:
                        gap_trends[f"{chaser_id}_{leader_id}"] = -0.1
                except Exception:
                    pass

            cars_data = []
            for car in cars:
                cars_data.append({
                    'slot_id': car.slot_id,
                    'driver_name': car.driver_name,
                    'position': car.position,
                    'car_class': car.car_class_raw,
                    'time_behind_leader': car.safe_get('time_behind_leader', 0.0),
                    'time_behind_next': car.safe_get('time_behind_next', 0.0),
                    'lap_distance': car.safe_get('lap_distance', 0.0),
                    'speed': car.safe_get('speed', 0.0),
                    'pitting': car.pitting
                })

            candidates_data = []
            for c in candidates:
                candidates_data.append({
                    'slot_id': c.slot_id,
                    'driver_name': c.driver_name,
                    'position': c.position,
                    'score': c.score
                })

            snapshot = TelemetrySnapshot(
                timestamp=datetime.now(),
                human_selected_slot_id=human_slot_id,
                human_selected_driver=human_car.driver_name,
                cars_data=cars_data,
                autopilot_candidates=candidates_data,
                autopilot_top_choice_slot_id=autopilot_top_slot,
                battle_intensities=battle_intensities,
                gap_trends=gap_trends,
                position_scores=position_scores,
                proximity_scores=proximity_scores,
                race_phase=self._phase_calculator.current_phase.value if self._phase_calculator and self._phase_calculator.current_phase else "Unknown",
                total_cars=len(cars),
                lap_number=getattr(session_info, 'current_lap', 0) if session_info else 0,
                session_type=getattr(session_info, 'session_type', 'Race') if session_info else 'Race'
            )

            return self._save_telemetry_snapshot(snapshot)

        except Exception as e:
            logger.error(f"[DriverAutopilot] Error capturing telemetry snapshot: {e}")
            return False

    def _save_telemetry_snapshot(self, snapshot) -> bool:
        """Save telemetry snapshot to pickle file."""
        try:
            import pickle

            filename = f"snapshot_{snapshot.timestamp.strftime('%Y%m%d_%H%M%S_%f')}.pkl"
            os.makedirs(TELEMETRY_EXPORT_DIR, exist_ok=True)
            filepath = os.path.join(TELEMETRY_EXPORT_DIR, filename)

            with open(filepath, 'wb') as f:
                pickle.dump(snapshot, f)

            return True

        except Exception as e:
            logger.error(f"[DriverAutopilot] Error saving snapshot: {e}")
            return False
