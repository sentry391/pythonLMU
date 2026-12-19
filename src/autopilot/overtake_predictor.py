"""Overtake Predictor - Predicts overtakes based on lap times and gap trends"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Union, TYPE_CHECKING
from collections import deque
from datetime import datetime
from loguru import logger

from models.race_car import RaceCar, RaceCarProtocol, adapt_to_race_car
from narrador_lmu.race_gap import car_gap
from models.class_mapper import ClassMapper

try:
    from core.event_bus import EventBus, EventType
    EVENTBUS_AVAILABLE = True
except ImportError:
    EVENTBUS_AVAILABLE = False

if TYPE_CHECKING:
    from models.race_car import RaceCar


@dataclass
class LapData:
    """Lap time data for a car"""
    slot_id: int
    lap_time: float
    timestamp: float


@dataclass
class GapData:
    """Gap data point between two cars"""
    chaser_id: int
    leader_id: int
    gap: float
    timestamp: datetime


@dataclass
class OvertakePrediction:
    """Prediction for an overtake"""
    chaser_id: int
    leader_id: int
    likelihood: float = 0.0
    estimated_laps: int = 999
    confidence: float = 0.0
    hint: str = ""
    is_imminent: bool = False
    gap_trend: float = 0.0
    gap: float = 0.0


class OvertakePredictor:
    """Predicts overtakes based on lap times, gaps, and closing trends"""
    
    def __init__(
        self,
        max_lap_history: int = 5,
        max_gap_history: int = 10,
        trend_threshold: float = -0.05,
        imminent_likelihood_threshold: float = 0.8,
        imminent_gap_threshold: float = 0.4
    ):
        """
        Initialize the overtake predictor.
        
        Args:
            max_lap_history: Maximum lap time history per car
            max_gap_history: Maximum gap history per car pair
            trend_threshold: Negative gap derivative threshold for "closing" trend
            imminent_likelihood_threshold: Likelihood threshold for imminent overtake
            imminent_gap_threshold: Gap threshold for imminent overtake (seconds)
        """
        self._car_lap_history: Dict[int, deque] = {}
        self._max_lap_history = max_lap_history
        self._last_recorded_lap: Dict[int, int] = {}
        
        self._gap_history: Dict[Tuple[int, int], deque] = {}
        self._max_gap_history = max_gap_history
        
        self._trend_threshold = trend_threshold
        self._imminent_likelihood_threshold = imminent_likelihood_threshold
        self._imminent_gap_threshold = imminent_gap_threshold
        
        self._event_bus = EventBus() if EVENTBUS_AVAILABLE else None
        self._last_imminent_event: Dict[Tuple[int, int], datetime] = {}
        self._imminent_cooldown_seconds = 10.0
        
        self._previous_predictions: List[OvertakePrediction] = []
    
    def _ensure_protocol_compliance(self, car) -> RaceCar:
        """Ensure car conforms to RaceCarProtocol.
        
        Args:
            car: Input car object (dict, RaceCar, or adapter)
            
        Returns:
            RaceCar or RaceCarAdapter that implements safe_get
        """
        if hasattr(car, 'safe_get'):
            return car
        return adapt_to_race_car(car)
    
    def update_lap_data(self, car: RaceCar):
        """Update lap data for a car"""
        car = self._ensure_protocol_compliance(car)
        
        slot_id = car.safe_get('slot_id', 0)
        lap_time = car.safe_get('last_lap_time', 0.0)
        
        completed = car.safe_get('laps_completed', 0)
        if slot_id < 0:
            return

        previous = self._last_recorded_lap.get(slot_id)
        if previous is not None and completed < previous:
            self._car_lap_history.pop(slot_id, None)
            self._last_recorded_lap.pop(slot_id, None)
            previous = None
        if completed <= 0 or lap_time <= 0 or previous == completed:
            return
        if getattr(car, 'pitting', False) or getattr(car, 'in_garage_stall', False):
            self._last_recorded_lap[slot_id] = completed
            return
        self._last_recorded_lap[slot_id] = completed
        self._car_lap_history.setdefault(slot_id, deque(maxlen=self._max_lap_history)).append(
            LapData(slot_id=slot_id, lap_time=lap_time,
                    timestamp=datetime.now().timestamp())
        )

    def update_gap_data(self, chaser: RaceCar, leader: RaceCar):
        """Update gap data between two cars for trend analysis"""
        chaser = self._ensure_protocol_compliance(chaser)
        leader = self._ensure_protocol_compliance(leader)
        
        chaser_id = chaser.safe_get('slot_id', -1)
        leader_id = leader.safe_get('slot_id', -1)

        if chaser_id < 0 or leader_id < 0 or chaser_id == leader_id:
            return
        
        gap = self._get_gap(chaser, leader)
        if gap <= 0:
            return
        
        pair_key = (chaser_id, leader_id)
        
        if pair_key not in self._gap_history:
            self._gap_history[pair_key] = deque(maxlen=self._max_gap_history)
        
        self._gap_history[pair_key].append(GapData(
            chaser_id=chaser_id,
            leader_id=leader_id,
            gap=gap,
            timestamp=datetime.now()
        ))
    
    def _calculate_gap_trend(self, chaser_id: int, leader_id: int) -> float:
        """
        Calculate the derivative (trend) of the gap.
        
        Returns:
            Negative value = closing (good for chaser)
            Positive value = opening (bad for chaser)
            Near zero = stable
        """
        pair_key = (chaser_id, leader_id)
        
        if pair_key not in self._gap_history:
            return 0.0
        
        history = self._gap_history[pair_key]
        
        if len(history) < 3:
            return 0.0
        
        gaps = [g.gap for g in history]
        
        if len(gaps) >= 5:
            recent_gaps = gaps[-5:]
            older_gaps = gaps[-5:-1]
            
            if older_gaps and sum(older_gaps) > 0:
                recent_avg = sum(recent_gaps) / len(recent_gaps)
                older_avg = sum(older_gaps) / len(older_gaps)
                return recent_avg - older_avg
        
        if len(gaps) >= 2:
            return gaps[-1] - gaps[0]
        
        return 0.0
    
    def _is_consistently_closing(self, chaser_id: int, leader_id: int) -> bool:
        """Check if chaser is consistently closing on leader"""
        pair_key = (chaser_id, leader_id)
        
        if pair_key not in self._gap_history:
            return False
        
        history = self._gap_history[pair_key]
        
        if len(history) < 3:
            return False
        
        gaps = [g.gap for g in history]
        
        decreasing_count = sum(1 for i in range(1, len(gaps)) if gaps[i] < gaps[i-1])
        
        return decreasing_count >= len(gaps) * 0.6
    
    def get_average_pace(self, slot_id: int) -> float:
        """Get average pace for a car"""
        if slot_id not in self._car_lap_history:
            return 0.0
        
        history = self._car_lap_history[slot_id]
        if not history:
            return 0.0
        
        valid_laps = [lap.lap_time for lap in history if lap.lap_time > 0]
        if not valid_laps:
            return 0.0
        
        return sum(valid_laps) / len(valid_laps)
    
    def predict_overtake(
        self,
        chaser: RaceCar,
        leader: RaceCar,
        calculate_trend: bool = True
    ) -> OvertakePrediction:
        """Predict if chaser will overtake leader"""
        chaser = self._ensure_protocol_compliance(chaser)
        leader = self._ensure_protocol_compliance(leader)
        
        chaser_id = chaser.safe_get('slot_id', 0)
        leader_id = leader.safe_get('slot_id', 0)
        
        prediction = OvertakePrediction(
            chaser_id=chaser_id,
            leader_id=leader_id,
            likelihood=0.0,
            estimated_laps=999,
            confidence=0.0
        )
        
        current_gap = self._get_gap(chaser, leader)
        prediction.gap = current_gap
        
        if current_gap <= 0:
            prediction.hint = "No gap data"
            return prediction
        
        if calculate_trend:
            self.update_gap_data(chaser, leader)
            gap_trend = self._calculate_gap_trend(chaser_id, leader_id)
            prediction.gap_trend = gap_trend
        
        chaser_pace = self.get_average_pace(chaser_id)
        leader_pace = self.get_average_pace(leader_id)
        
        if chaser_pace <= 0 or leader_pace <= 0:
            prediction.hint = "No lap data"
            return prediction
        
        pace_advantage = chaser_pace - leader_pace
        
        if pace_advantage >= 0:
            prediction.likelihood = 0.1
            prediction.hint = "Slower pace"
            return prediction
        
        seconds_per_lap_advantage = abs(pace_advantage)
        
        base_likelihood = 0.0
        
        if seconds_per_lap_advantage > 1.0:
            laps_to_catch = current_gap / seconds_per_lap_advantage
            
            if laps_to_catch <= 1:
                base_likelihood = 0.9
                prediction.estimated_laps = 1
                prediction.hint = "Very close - this lap!"
            elif laps_to_catch <= 3:
                base_likelihood = 0.75
                prediction.estimated_laps = int(laps_to_catch) + 1
                prediction.hint = f"Catching fast ({laps_to_catch:.1f} laps)"
            elif laps_to_catch <= 5:
                base_likelihood = 0.5
                prediction.estimated_laps = int(laps_to_catch) + 1
                prediction.hint = f"Catching ({laps_to_catch:.1f} laps)"
            else:
                base_likelihood = 0.3
                prediction.estimated_laps = int(laps_to_catch) + 1
                prediction.hint = "Slow catch"
        
        elif seconds_per_lap_advantage > 0.3:
            laps_to_catch = current_gap / seconds_per_lap_advantage
            
            if laps_to_catch <= 3 and current_gap < 2.0:
                base_likelihood = 0.6
                prediction.estimated_laps = int(laps_to_catch) + 1
                prediction.hint = "Closing in"
            else:
                base_likelihood = 0.25
                prediction.estimated_laps = int(laps_to_catch) + 1
                prediction.hint = "Slowly closing"
        
        else:
            base_likelihood = 0.1
            prediction.hint = "Similar pace"
        
        trend_bonus = 0.0
        if calculate_trend and prediction.gap_trend < self._trend_threshold:
            is_consistent = self._is_consistently_closing(chaser_id, leader_id)
            if is_consistent:
                trend_bonus = 0.25
                prediction.hint += " (consistently closing)"
            elif prediction.gap_trend < self._trend_threshold * 2:
                trend_bonus = 0.15
                prediction.hint += " (closing)"
        
        prediction.likelihood = min(1.0, base_likelihood + trend_bonus)
        
        if prediction.likelihood > 0.7 and current_gap < self._imminent_gap_threshold:
            prediction.is_imminent = True
            prediction.hint = "IMMINENT! " + prediction.hint
        
        prediction.confidence = min(chaser_pace / 120, 1.0) * min(leader_pace / 120, 1.0)
        
        if calculate_trend:
            self._check_imminent_overtake(prediction)
        
        return prediction
    
    def _check_imminent_overtake(self, prediction: OvertakePrediction):
        """Check if overtake is imminent and trigger event"""
        if not self._event_bus:
            return
        
        if not prediction.is_imminent:
            return
        
        if prediction.likelihood < self._imminent_likelihood_threshold:
            return
        
        pair_key = (prediction.chaser_id, prediction.leader_id)
        
        now = datetime.now()
        if pair_key in self._last_imminent_event:
            last_time = self._last_imminent_event[pair_key]
            if (now - last_time).total_seconds() < self._imminent_cooldown_seconds:
                return
        
        self._last_imminent_event[pair_key] = now
        
        try:
            self._event_bus.publish(
                EventType.IMMINENT_OVERTAKE,
                {
                    "chaser_id": prediction.chaser_id,
                    "leader_id": prediction.leader_id,
                    "gap": prediction.gap,
                    "gap_trend": prediction.gap_trend,
                    "likelihood": prediction.likelihood,
                    "hint": prediction.hint,
                    "camera_preference": "bumper"
                },
                "OvertakePredictor"
            )
            logger.info(f"[OvertakePredictor] IMMINENT OVERTAKE: {prediction.chaser_id} -> {prediction.leader_id} "
                       f"(gap: {prediction.gap:.3f}s, trend: {prediction.gap_trend:.3f}, likelihood: {prediction.likelihood:.0%})")
        except Exception as e:
            logger.warning(f"[OvertakePredictor] Failed to publish event: {e}")
    
    def _get_gap(self, chaser: RaceCar, leader: RaceCar) -> float:
        """Get gap between two cars (chaser to leader)"""
        return car_gap(leader, chaser) or 0.0

    def get_all_predictions(
        self,
        cars: List[RaceCar],
        calculate_trends: bool = True
    ) -> List[OvertakePrediction]:
        """Get predictions for all potential overtakes"""
        predictions = []
        
        adapted_cars = [self._ensure_protocol_compliance(c) for c in cars]
        groups = {}
        for car in adapted_cars:
            category = ClassMapper.normalize(car.safe_get('car_class_raw', ''))
            if category in ("Unknown", "PaceCar") or not car.safe_get('is_on_track', True):
                continue
            if car.safe_get('position', 0) <= 0:
                continue
            groups.setdefault(category, []).append(car)

        current_pairs = set()
        for group in groups.values():
            ordered = sorted(group, key=lambda c: c.safe_get('position', 999))
            for leader, chaser in zip(ordered, ordered[1:]):
                if leader.safe_get('laps_completed', 0) != chaser.safe_get('laps_completed', 0):
                    continue
                gap = self._get_gap(chaser, leader)
                if 0 < gap < 5:
                    current_pairs.add((chaser.slot_id, leader.slot_id))
                    prediction = self.predict_overtake(chaser, leader, calculate_trends)
                    if prediction.likelihood > 0.3:
                        predictions.append(prediction)
        
        if calculate_trends:
            for pair in self._gap_history.keys() - current_pairs:
                del self._gap_history[pair]
        self._previous_predictions = predictions
        return predictions
    
    def get_last_prediction_count(self) -> int:
        """Display-only count; never add a gap sample or emit an event."""
        return len(self._previous_predictions)

    def get_imminent_overtakes(self) -> List[OvertakePrediction]:
        """Get all imminent overtakes from last prediction"""
        return [p for p in self._previous_predictions if p.is_imminent]
    
    def get_closing_battles(self, min_trend: float = -0.1) -> List[Tuple[int, int]]:
        """Get all car pairs with strong closing trends"""
        closing = []
        
        for pair_key, history in self._gap_history.items():
            if len(history) >= 3:
                trend = self._calculate_gap_trend(pair_key[0], pair_key[1])
                if trend < min_trend:
                    closing.append(pair_key)
        
        return closing
    
    def reset_gap_history(self):
        """Reset all gap history (useful for new race)"""
        self._gap_history.clear()
        self._car_lap_history.clear()
        self._last_recorded_lap.clear()
        self._previous_predictions.clear()
        self._last_imminent_event.clear()
