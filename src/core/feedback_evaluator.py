"""
Feedback Evaluator Module

This module evaluates whether a decision was good or bad, generating the
feedback signal for the learning system.

Classes:
    FeedbackEvaluator: Evaluates camera and driver decisions
    DecisionOutcome: Result of evaluating a decision
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class DecisionType(Enum):
    """Types of decisions that can be evaluated."""
    CAMERA_FOCUS = "camera_focus"
    CAMERA_SWITCH = "camera_switch"
    DRIVER_FOCUS = "driver_focus"
    MODE_CHANGE = "mode_change"


@dataclass
class DecisionOutcome:
    """
    Result of evaluating a decision.
    
    Attributes:
        score: Overall score (0.0 to 1.0)
        breakdown: Dict of score components
        reasons: List of human-readable reasons for the score
        timestamp: When evaluation was performed
    """
    score: float
    breakdown: Dict[str, float] = field(default_factory=dict)
    reasons: List[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)
    is_positive: bool = False
    
    def __post_init__(self):
        self.is_positive = self.score >= 0.5
    
    @property
    def success(self) -> bool:
        """Whether the decision was successful (score >= 0.5)."""
        return self.score >= 0.5
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'score': self.score,
            'breakdown': self.breakdown,
            'reasons': self.reasons,
            'timestamp': self.timestamp.isoformat(),
            'is_positive': self.is_positive,
            'success': self.success
        }


@dataclass
class OvertakeInfo:
    """Information about an overtake event."""
    overtaking_slot_id: int
    overtaken_slot_id: int
    position_before: int
    position_after: int
    timestamp: datetime = field(default_factory=datetime.now)
    
    @property
    def overtaker_gain(self) -> int:
        """Positions gained by overtaking car."""
        return self.position_before - self.position_after


@dataclass
class BattleInfo:
    """Information about a battle between two cars."""
    car1_slot_id: int
    car2_slot_id: int
    car1_name: str
    car2_name: str
    gap: float
    timestamp: datetime = field(default_factory=datetime.now)


class FeedbackEvaluator:
    """
    Evaluates decisions and generates feedback scores for the learning system.
    
    The evaluator analyzes:
    - Camera decisions: Did the camera capture important events?
    - Driver decisions: Did focusing on a driver lead to good content?
    
    Attributes:
        min_overtake_interval: Minimum seconds between overtakes for counting
        battle_threshold: Gap (seconds) to consider as a battle
    """
    
    # Scoring weights for camera decisions
    CAMERA_WEIGHTS = {
        'overtake_captured': 0.3,
        'incident_captured': 0.3,
        'pit_stop_captured': 0.2,
        'battle_shown': 0.2,
        'leader_shown_no_action': -0.2,
        'missed_action': -0.1,
    }
    
    # Scoring weights for driver decisions
    DRIVER_WEIGHTS = {
        'overtake_made': 0.3,
        'time_improved': 0.1,
        'incident_nearby': 0.2,
        'in_battle': 0.2,
        'pitting': -0.2,
        'falling_back': -0.1,
    }
    
    def __init__(self):
        """Initialize the FeedbackEvaluator."""
        self.min_overtake_interval = 3.0  # seconds
        self.battle_threshold = 1.5  # seconds
        
        # Track detected events
        self._overtakes: List[OvertakeInfo] = []
        self._battles: List[BattleInfo] = []
        
        # Previous states for comparison
        self._previous_cars: Dict[int, Dict[str, Any]] = {}
        self._focused_slots_history: List[Tuple[int, datetime]] = []
        
        logger.info("[FeedbackEvaluator] Initialized")
    
    def evaluate_camera_decision(
        self,
        camera: str,
        situation: Dict[str, Any],
        before_state: List[Dict[str, Any]],
        after_state: List[Dict[str, Any]],
        focused_car_id: Optional[int] = None
    ) -> DecisionOutcome:
        """
        Evaluate a camera decision.
        
        Args:
            camera: Camera name that was active
            situation: Current race situation dict
            before_state: Cars state before the camera decision
            after_state: Cars state after some time passed
            focused_car_id: Car that was focused
            
        Returns:
            DecisionOutcome with score and breakdown
        """
        breakdown = {}
        reasons = []
        score = 0.5  # Start neutral
        
        # Detect overtakes between before and after
        overtakes = self._detect_overtakes(before_state, after_state)
        
        # Detect battles
        battles = self._detect_battles(after_state)
        
        # Check for pit stops
        pit_stops = self._detect_pit_stops(before_state, after_state)
        
        # ============== POSITIVE SCORES ==============
        
        # Did camera capture an overtake?
        if overtakes:
            overtake_score = self.CAMERA_WEIGHTS['overtake_captured'] * min(len(overtakes), 3)
            breakdown['overtake_captured'] = overtake_score
            score += overtake_score
            reasons.append(f"Captured {len(overtakes)} overtake(s)")
        
        # Did camera capture an incident?
        incident_count = situation.get('incident_count', 0)
        if incident_count > 0:
            incident_score = self.CAMERA_WEIGHTS['incident_captured'] * min(incident_count, 2)
            breakdown['incident_captured'] = incident_score
            score += incident_score
            reasons.append(f"Captured {incident_count} incident(s)")
        
        # Did camera show pit stop?
        if pit_stops and camera in ['PITSTOP', 'pit']:
            pit_score = self.CAMERA_WEIGHTS['pit_stop_captured']
            breakdown['pit_stop_captured'] = pit_score
            score += pit_score
            reasons.append("Captured pit stop")
        
        # Did camera show a battle?
        if battles and focused_car_id:
            car_in_battle = any(
                b.car1_slot_id == focused_car_id or b.car2_slot_id == focused_car_id
                for b in battles
            )
            if car_in_battle:
                battle_score = self.CAMERA_WEIGHTS['battle_shown']
                breakdown['battle_shown'] = battle_score
                score += battle_score
                reasons.append("Focused on battle")
        
        # ============== NEGATIVE SCORES ==============
        
        # Was leader shown without action?
        is_leader = any(c.get('position') == 1 for c in after_state if c.get('slot_id') == focused_car_id)
        if is_leader and not overtakes and not battles:
            leader_penalty = abs(self.CAMERA_WEIGHTS['leader_shown_no_action'])
            breakdown['leader_shown_no_action'] = -leader_penalty
            score -= leader_penalty
            reasons.append("Leader shown without action")
        
        # Action occurred elsewhere while the focused car had none -> missed action
        action_elsewhere = (
            (overtakes or battles or pit_stops)
            and focused_car_id is not None
            and not any(
                b.car1_slot_id == focused_car_id or b.car2_slot_id == focused_car_id
                for b in battles
            )
            and not any(o.overtaking_slot_id == focused_car_id for o in overtakes)
            and not is_leader
        )
        if action_elsewhere:
            missed = abs(self.CAMERA_WEIGHTS['missed_action'])
            breakdown['missed_action'] = -missed
            score -= missed
            reasons.append("Missed action elsewhere")
        
        # Clamp score
        score = max(0.0, min(1.0, score))
        
        return DecisionOutcome(
            score=score,
            breakdown=breakdown,
            reasons=reasons
        )
    
    def evaluate_driver_decision(
        self,
        slot_id: int,
        before_cars: List[Dict[str, Any]],
        after_cars: List[Dict[str, Any]],
        before_focused_time: datetime,
        after_focused_time: datetime
    ) -> DecisionOutcome:
        """
        Evaluate a driver focus decision.
        
        Args:
            slot_id: Slot ID of the focused driver
            before_cars: Cars state when driver was focused
            after_cars: Cars state after some time
            before_focused_time: When focus started
            after_focused_time: When focus ended
            
        Returns:
            DecisionOutcome with score and breakdown
        """
        breakdown = {}
        reasons = []
        score = 0.5  # Start neutral
        
        # Get car data
        before_car = self._get_car_by_slot(before_cars, slot_id)
        after_car = self._get_car_by_slot(after_cars, slot_id)
        
        if not before_car or not after_car:
            return DecisionOutcome(
                score=0.0,
                breakdown={'error': -1.0},
                reasons=['Car not found in state']
            )
        
        # Time focused
        focus_duration = (after_focused_time - before_focused_time).total_seconds()
        
        # ============== POSITIVE SCORES ==============
        
        # Did the driver overtake while focused?
        overtakes = self._detect_overtakes(before_cars, after_cars)
        overtakes_by_driver = [o for o in overtakes if o.overtaking_slot_id == slot_id]
        
        if overtakes_by_driver:
            overtake_score = self.DRIVER_WEIGHTS['overtake_made']
            breakdown['overtake_made'] = overtake_score
            score += overtake_score
            reasons.append(f"Driver made {len(overtakes_by_driver)} overtake(s)")
        
        # Did the driver improve their time?
        before_best = before_car.get('best_lap_time', float('inf'))
        after_best = after_car.get('best_lap_time', float('inf'))
        
        if after_best < before_best and after_best > 0:
            time_score = self.DRIVER_WEIGHTS['time_improved']
            breakdown['time_improved'] = time_score
            score += time_score
            reasons.append("Driver improved lap time")
        
        # Was there an incident nearby?
        nearby_incidents = self._check_nearby_incidents(slot_id, after_cars)
        if nearby_incidents > 0:
            incident_score = self.DRIVER_WEIGHTS['incident_nearby'] * min(nearby_incidents, 2)
            breakdown['incident_nearby'] = incident_score
            score += incident_score
            reasons.append(f"Incident nearby ({nearby_incidents})")
        
        # Is the driver in a battle?
        gap_ahead = after_car.get('time_behind_next', float('inf'))
        if 0 < gap_ahead < self.battle_threshold:
            battle_score = self.DRIVER_WEIGHTS['in_battle']
            breakdown['in_battle'] = battle_score
            score += battle_score
            reasons.append(f"Driver in close battle ({gap_ahead:.1f}s)")
        
        # ============== NEGATIVE SCORES ==============
        
        # Is the driver pitting?
        if after_car.get('pitting', False):
            pit_penalty = abs(self.DRIVER_WEIGHTS['pitting'])
            breakdown['pitting'] = -pit_penalty
            score -= pit_penalty
            reasons.append("Driver pitting")
        
        # Did the driver fall back significantly?
        pos_before = before_car.get('position', 0)
        pos_after = after_car.get('position', 0)
        if pos_after > pos_before + 2:
            fall_back_score = abs(self.DRIVER_WEIGHTS['falling_back']) * min((pos_after - pos_before - 2), 3)
            breakdown['falling_back'] = -fall_back_score
            score -= fall_back_score
            reasons.append(f"Driver fell back {pos_after - pos_before} positions")
        
        # Bonus for sustained focus without action (if there was a reason to stay)
        if focus_duration > 15 and not overtakes_by_driver and gap_ahead > 5:
            # Slight penalty for not switching when action was available
            breakdown['stayed_too_long'] = -0.05
            score -= 0.05
            reasons.append("Stayed focused too long")
        
        # Clamp score
        score = max(0.0, min(1.0, score))
        
        return DecisionOutcome(
            score=score,
            breakdown=breakdown,
            reasons=reasons
        )
    
    def _detect_overtakes(
        self,
        before: List[Dict[str, Any]],
        after: List[Dict[str, Any]]
    ) -> List[OvertakeInfo]:
        """
        Detect overtakes between two states.
        
        Args:
            before: Cars state before
            after: Cars state after
            
        Returns:
            List of OvertakeInfo for each detected overtake
        """
        overtakes = []
        
        # Build position maps
        before_pos = {c.get('slot_id'): c.get('position', 0) for c in before}
        after_pos = {c.get('slot_id'): c.get('position', 0) for c in after}
        
        # Find cars that improved position
        for slot_id, pos_before in before_pos.items():
            if slot_id not in after_pos:
                continue
                
            pos_after = after_pos[slot_id]
            
            if pos_after < pos_before:
                # This car gained positions - it's an overtake.
                # Cars overtaken are those that were between the two positions
                # (strictly worse than the overtaker before, but at or ahead of
                # its final position).
                overtaken_ids = [
                    s for s, p in before_pos.items()
                    if p < pos_before and p >= pos_after and s != slot_id
                ]

                for opp_id in overtaken_ids:
                    # Ignore overtakes too close in time to a previous one for
                    # the same pair (uses min_overtake_interval).
                    last = next(
                        (o for o in reversed(self._overtakes)
                         if (o.overtaking_slot_id == slot_id
                             and o.overtaken_slot_id == opp_id)), None)
                    if last is not None:
                        elapsed = (datetime.now() - last.timestamp).total_seconds()
                        if elapsed < self.min_overtake_interval:
                            continue

                    overtakes.append(OvertakeInfo(
                        overtaking_slot_id=slot_id,
                        overtaken_slot_id=opp_id,
                        position_before=pos_before,
                        position_after=pos_after
                    ))
        
        # Update internal tracking
        self._overtakes.extend(overtakes)
        
        # Keep only recent overtakes
        now = datetime.now()
        self._overtakes = [
            o for o in self._overtakes
            if (now - o.timestamp).total_seconds() < 300  # Keep last 5 minutes
        ]
        
        return overtakes
    
    def _detect_battles(self, cars: List[Dict[str, Any]]) -> List[BattleInfo]:
        """
        Detect battles (close gaps) between cars.
        
        Args:
            cars: Current cars state
            
        Returns:
            List of BattleInfo for each detected battle
        """
        battles = []
        
        # Sort by position
        sorted_cars = sorted(cars, key=lambda c: c.get('position', 999))
        
        # Check consecutive pairs
        for i in range(len(sorted_cars) - 1):
            car1 = sorted_cars[i]
            car2 = sorted_cars[i + 1]
            
            gap = car2.get('time_behind_next', float('inf'))
            
            if 0 < gap < self.battle_threshold:
                battles.append(BattleInfo(
                    car1_slot_id=car1.get('slot_id', 0),
                    car2_slot_id=car2.get('slot_id', 0),
                    car1_name=car1.get('driver_name', ''),
                    car2_name=car2.get('driver_name', ''),
                    gap=gap
                ))
        
        # Update internal tracking
        self._battles = battles
        
        return battles
    
    def _detect_pit_stops(
        self,
        before: List[Dict[str, Any]],
        after: List[Dict[str, Any]]
    ) -> List[int]:
        """
        Detect which cars started pitting between two states.
        
        Args:
            before: Cars state before
            after: Cars state after
            
        Returns:
            List of slot IDs that started pitting
        """
        pit_starts = []
        
        before_pitting = {c.get('slot_id'): c.get('pitting', False) for c in before}
        
        for car in after:
            slot_id = car.get('slot_id', 0)
            is_pitting = car.get('pitting', False)
            
            was_pitting = before_pitting.get(slot_id, False)
            
            if is_pitting and not was_pitting:
                pit_starts.append(slot_id)
        
        return pit_starts
    
    def _get_car_by_slot(
        self,
        cars: List[Dict[str, Any]],
        slot_id: int
    ) -> Optional[Dict[str, Any]]:
        """Get car data by slot ID."""
        return next((c for c in cars if c.get('slot_id') == slot_id), None)
    
    def _check_nearby_incidents(self, slot_id: int, cars: List[Dict[str, Any]]) -> int:
        """Count cars involved in an incident near the given slot.

        A car is considered in an incident when it is near the tracked slot
        (up to 2 grid positions away) and shows signs of a crash: very low
        speed while on track, or a finish/status flag that indicates an
        accident.
        """
        focused = self._get_car_by_slot(cars, slot_id)
        if focused is None:
            return 0

        focus_pos = focused.get('position', 0)
        if focus_pos <= 0:
            return 0

        incident_keywords = ('accident', 'crash', 'collision', 'dnf', 'dsq',
                             'retired', 'stopped', 'off track', 'offtrack')
        count = 0
        for car in cars:
            cid = car.get('slot_id')
            if cid == slot_id:
                continue
            pos = car.get('position', 0)
            if pos <= 0 or abs(pos - focus_pos) > 2:
                continue
            finish_status = str(car.get('finish_status', '') or '').lower()
            status = str(car.get('status', '') or '').lower()
            on_track = car.get('is_on_track', True)
            speed = car.get('speed', None)
            stopped = (on_track and speed is not None and 0 <= speed < 10.0)
            if any(k in finish_status or k in status for k in incident_keywords) or stopped:
                count += 1
        return count
    
    def record_focus_change(self, slot_id: int, timestamp: datetime):
        """Record when focus changed to a specific car."""
        self._focused_slots_history.append((slot_id, timestamp))
        
        # Keep only recent history
        now = datetime.now()
        self._focused_slots_history = [
            (s, t) for s, t in self._focused_slots_history
            if (now - t).total_seconds() < 3600  # Keep last hour
        ]
    
    def get_recent_overtakes(self, seconds: int = 60) -> List[OvertakeInfo]:
        """Get overtakes in the last N seconds."""
        now = datetime.now()
        return [
            o for o in self._overtakes
            if (now - o.timestamp).total_seconds() <= seconds
        ]
    
    def get_current_battles(self) -> List[BattleInfo]:
        """Get current battles."""
        return self._battles.copy()
    
    def reset(self):
        """Reset internal state."""
        self._overtakes.clear()
        self._battles.clear()
        self._previous_cars.clear()
        self._focused_slots_history.clear()
        logger.info("[FeedbackEvaluator] Reset")


# Module exports
__all__ = ['FeedbackEvaluator', 'DecisionOutcome', 'DecisionType', 'OvertakeInfo', 'BattleInfo']