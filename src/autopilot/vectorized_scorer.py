"""Vectorized Scorer - High-performance scoring using NumPy for large grids"""
from typing import List, Tuple, Dict, Optional, Any
import numpy as np

from models.race_car import RaceCar


class VectorizedScorer:
    """
    Vectorized scoring engine for race cars.
    
    Converts car attributes to NumPy arrays and performs scoring
    in a single matrix operation, reducing CPU overhead for large grids.
    """
    
    def __init__(self):
        self._numpy_available = self._check_numpy()
    
    def _check_numpy(self) -> bool:
        """Check if NumPy is available."""
        try:
            import numpy as np
            return True
        except ImportError:
            return False
    
    def calculate_all_scores(
        self,
        cars: List[RaceCar],
        weights: Dict[str, float],
        phase: Any,
        battle_intensities: Dict[int, float],
        overtake_predictions: Dict[int, float],
        focus_slot: Optional[int],
        focus_time_seconds: float,
        class_adjustments: Dict[str, float],
        cooldown_last_focused: Dict[int, float] = None,
        cooldown_seconds: float = 15.0,
        cooldown_intensity_threshold: float = 0.8,
        cooldown_enabled: bool = True
    ) -> List[Tuple[int, float]]:
        """
        Calculate scores for all cars in a single vectorized operation.
        
        Args:
            cars: List of RaceCar objects
            weights: Phase weights dict
            phase: Current race phase
            battle_intensities: Dict of slot_id -> battle intensity (0-1)
            overtake_predictions: Dict of slot_id -> overtake likelihood (0-1)
            focus_slot: Currently focused car slot_id
            focus_time_seconds: Time since last focus change
            class_adjustments: Dict of car_class -> adjustment factor
            cooldown_last_focused: Dict of slot_id -> last focused timestamp
            cooldown_seconds: Seconds before car can be refocused
            cooldown_intensity_threshold: Skip cooldown if battle intensity >= this
            cooldown_enabled: Whether cooldown is enabled
            
        Returns:
            List of (slot_id, score) tuples sorted by score descending
        """
        if not cars:
            return []
        
        if not self._numpy_available:
            return self._fallback_scoring(
                cars, weights, phase, battle_intensities,
                overtake_predictions, focus_slot, focus_time_seconds,
                class_adjustments, cooldown_last_focused, cooldown_seconds,
                cooldown_intensity_threshold, cooldown_enabled
            )
        
        import numpy as np
        from datetime import datetime
        
        n = len(cars)
        
        slot_ids = np.array([c.safe_get('slot_id', 0) for c in cars], dtype=np.int32)
        positions = np.array([c.safe_get('position', 999) for c in cars], dtype=np.float32)
        time_behind_leader = np.array([c.safe_get('time_behind_leader', 0.0) for c in cars], dtype=np.float32)
        time_behind_next = np.array([c.safe_get('time_behind_next', 0.0) for c in cars], dtype=np.float32)
        pitting = np.array([1.0 if c.safe_get('pitting', False) else 0.0 for c in cars], dtype=np.float32)
        car_classes = [c.safe_get('car_class_raw', '') for c in cars]
        
        base_score = np.full(n, 50.0, dtype=np.float32)
        
        total_cars = max(n, 1)
        position_scores = 1.0 - ((positions - 1) / max(total_cars - 1, 1))
        mask_large_gap = time_behind_leader > 45
        position_scores = np.where(mask_large_gap, position_scores * 0.3, position_scores)
        mask_medium_gap = (time_behind_leader > 25) & (time_behind_leader <= 45)
        position_scores = np.where(mask_medium_gap, position_scores * 0.5, position_scores)
        mask_small_gap = (time_behind_leader > 12) & (time_behind_leader <= 25)
        position_scores = np.where(mask_small_gap, position_scores * 0.75, position_scores)
        
        phase_bonus = np.zeros(n, dtype=np.float32)
        if phase and hasattr(phase, 'value'):
            phase_name = phase.value
            if phase_name in ("ClosingLaps", "Finish"):
                # Flat bonus in score points. The previous code multiplied
                # position_scores by itself again (position_scores * weight *
                # phase_bonus where phase_bonus already contained
                # position_scores), producing a quadratic term. Keep the bonus
                # flat so position scoring stays linear (medium fix).
                top3_mask = positions <= 3
                top5_mask = (positions > 3) & (positions <= 5)
                phase_bonus = np.where(top3_mask, 3.0,
                             np.where(top5_mask, 1.0, 0.0))
        
        proximity_scores = self._vectorized_proximity(time_behind_next, time_behind_leader, positions)
        
        battle_scores = np.zeros(n, dtype=np.float32)
        for i, slot_id in enumerate(slot_ids):
            if slot_id in battle_intensities:
                battle_scores[i] = battle_intensities[slot_id] * 20
        
        overtake_scores = np.zeros(n, dtype=np.float32)
        for i, slot_id in enumerate(slot_ids):
            if slot_id in overtake_predictions:
                overtake_scores[i] = overtake_predictions[slot_id] * 20
        
        pitting_penalty = pitting * 30
        
        focus_adjustment = np.ones(n, dtype=np.float32)
        if focus_slot:
            focus_mask = slot_ids == focus_slot
            focus_adjustment = np.where(focus_mask,
                np.where(focus_time_seconds < 5, 0.6,
                np.where(focus_time_seconds < 10, 0.8,
                np.where(focus_time_seconds > 40, 1.2, 1.0))), 1.0)
        
        class_scores = np.zeros(n, dtype=np.float32)
        for i, car_class in enumerate(car_classes):
            if car_class in class_adjustments:
                class_scores[i] = class_adjustments[car_class] * 10
        
        cooldown_penalty = np.zeros(n, dtype=np.float32)
        if cooldown_enabled and cooldown_last_focused:
            current_time = datetime.now().timestamp()
            for i, slot_id in enumerate(slot_ids):
                if slot_id in cooldown_last_focused:
                    last_focused = cooldown_last_focused[slot_id]
                    seconds_since_focused = current_time - last_focused
                    
                    if seconds_since_focused < cooldown_seconds:
                        battle_intensity = battle_intensities.get(slot_id, 0.0)
                        if battle_intensity < cooldown_intensity_threshold:
                            penalty_factor = 1.0 - (seconds_since_focused / cooldown_seconds)
                            cooldown_penalty[i] = penalty_factor * 25
        
        proximity_weight = weights.get("proximity", 1.0) * 10
        position_weight = weights.get("position", 1.0) * 10
        battle_weight = weights.get("battle", 1.0)
        
        final_scores = (
            base_score +
            proximity_scores * proximity_weight +
            position_scores * position_weight +
            phase_bonus +
            battle_scores * battle_weight +
            overtake_scores +
            class_scores -
            pitting_penalty -
            cooldown_penalty
        )
        
        final_scores = final_scores * focus_adjustment
        
        final_scores = np.clip(final_scores, 0, 100)
        
        sorted_indices = np.argsort(final_scores)[::-1]
        
        results = [(int(slot_ids[i]), float(final_scores[i])) for i in sorted_indices]
        
        return results
    
    def _vectorized_proximity(
        self,
        time_behind_next: np.ndarray,
        time_behind_leader: np.ndarray,
        positions: np.ndarray
    ) -> np.ndarray:
        """Calculate proximity scores vectorized."""
        n = len(time_behind_next)
        
        gap_front = np.maximum(time_behind_next, 0.0)
        
        gap_rear = np.zeros(n, dtype=np.float32)
        
        sorted_indices = np.argsort(positions)
        position_to_idx = {positions[idx]: idx for idx in sorted_indices}
        
        for i, pos in enumerate(positions):
            car_behind_pos = pos + 1
            if car_behind_pos in position_to_idx:
                idx_behind = position_to_idx[car_behind_pos]
                gap_rear[i] = time_behind_leader[idx_behind] - time_behind_leader[i]
        
        closest = np.where(gap_front > 0, gap_front, 3.0)
        closest = np.minimum(closest, np.where(gap_rear > 0, gap_rear, 3.0))
        closest = np.minimum(closest, 3.0)
        
        return 1.0 - (closest / 3.0)
    
    def _fallback_scoring(
        self,
        cars: List[RaceCar],
        weights: Dict[str, float],
        phase: Any,
        battle_intensities: Dict[int, float],
        overtake_predictions: Dict[int, float],
        focus_slot: Optional[int],
        focus_time_seconds: float,
        class_adjustments: Dict[str, float],
        cooldown_last_focused: Dict[int, float] = None,
        cooldown_seconds: float = 15.0,
        cooldown_intensity_threshold: float = 0.8,
        cooldown_enabled: bool = True
    ) -> List[Tuple[int, float]]:
        """Fallback scoring without NumPy."""
        from datetime import datetime
        
        results = []
        cooldown_last_focused = cooldown_last_focused or {}
        
        for car in cars:
            score = 50.0
            
            slot_id = car.safe_get('slot_id', 0)
            position = car.safe_get('position', 999)
            time_behind = car.safe_get('time_behind_leader', 0.0)
            time_next = car.safe_get('time_behind_next', 0.0)
            is_pitting = car.safe_get('pitting', False)
            car_class = car.safe_get('car_class_raw', '')
            
            total = len(cars)
            pos_score = 1.0 - ((position - 1) / max(total - 1, 1))
            if time_behind > 45:
                pos_score *= 0.3
            elif time_behind > 25:
                pos_score *= 0.5
            elif time_behind > 12:
                pos_score *= 0.75
            
            proximity = 1.0 - (min(max(time_next, 0), 3.0) / 3.0)
            
            battle_score = battle_intensities.get(slot_id, 0.0) * 20
            overtake_score = overtake_predictions.get(slot_id, 0.0) * 20
            
            pitting_penalty = 30.0 if is_pitting else 0.0
            
            class_adj = class_adjustments.get(car_class, 0.0) * 10
            
            focus_adj = 1.0
            if slot_id == focus_slot:
                if focus_time_seconds < 5:
                    focus_adj = 0.6
                elif focus_time_seconds < 10:
                    focus_adj = 0.8
                elif focus_time_seconds > 40:
                    focus_adj = 1.2
            
            cooldown_penalty = 0.0
            if cooldown_enabled and slot_id in cooldown_last_focused:
                current_time = datetime.now().timestamp()
                last_focused = cooldown_last_focused[slot_id]
                seconds_since_focused = current_time - last_focused
                
                if seconds_since_focused < cooldown_seconds:
                    battle_intensity = battle_intensities.get(slot_id, 0.0)
                    if battle_intensity < cooldown_intensity_threshold:
                        penalty_factor = 1.0 - (seconds_since_focused / cooldown_seconds)
                        cooldown_penalty = penalty_factor * 25
            
            score = (score +
                    proximity * weights.get("proximity", 1.0) * 10 +
                    pos_score * weights.get("position", 1.0) * 10 +
                    battle_score * weights.get("battle", 1.0) +
                    overtake_score +
                    class_adj -
                    pitting_penalty -
                    cooldown_penalty) * focus_adj
            
            score = max(0, min(100, score))
            results.append((slot_id, score))
        
        return sorted(results, key=lambda x: x[1], reverse=True)


_vectorized_scorer: Optional[VectorizedScorer] = None


def get_vectorized_scorer() -> VectorizedScorer:
    """Get singleton instance of VectorizedScorer."""
    global _vectorized_scorer
    if _vectorized_scorer is None:
        _vectorized_scorer = VectorizedScorer()
    return _vectorized_scorer
