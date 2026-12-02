"""
Feature Extractor Module

This module extracts numerical features from the race state that serve as
input for the machine learning models in the autonomous broadcasting system.

Classes:
    FeatureExtractor: Extracts and normalizes features from race state
"""

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False
    np = None

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from datetime import datetime, timedelta
from collections import OrderedDict, deque
from hashlib import md5
import time
import logging

logger = logging.getLogger(__name__)


@dataclass
class RaceState:
    """
    Simplified race state representation for feature extraction.
    
    This is the input format expected by the FeatureExtractor.
    """
    cars: List[Dict[str, Any]]  # List of car data dicts
    session_time: float = 0.0  # Current session time in seconds
    lap_number: int = 0  # Current lap number
    track_status: str = "green"  # "green", "yellow", "safety_car", "red"
    weather: str = "dry"  # "dry", "wet", "rain"
    is_racing: bool = True  # Whether race is active
    
    @property
    def total_cars(self) -> int:
        return len(self.cars)
    
    def get_state_hash(self) -> str:
        """Generate a hash of the state for caching."""
        # Create deterministic representation
        cars_repr = []
        for car in sorted(self.cars, key=lambda c: c.get('slot_id', 0)):
            cars_repr.append((
                car.get('slot_id'),
                car.get('position'),
                car.get('time_behind_leader', 0),
                car.get('time_behind_next', 0),
                car.get('pitting', False),
                car.get('laps_completed', 0)
            ))
        
        state_str = f"{self.session_time:.1f}|{self.lap_number}|{self.track_status}|{self.weather}|{self.is_racing}|{cars_repr}"
        return md5(state_str.encode()).hexdigest()


class FeatureExtractor:
    """
    Extracts numerical features from race state for ML model input.
    
    The extractor analyzes various aspects of the race including:
    - Position metrics (gap to leader, gap to next, field density)
    - Activity metrics (overtakes/minute, position changes)
    - Incident metrics (gravity, proximity)
    - Strategy metrics (imminent pit stops, tire degradation)
    - Conditions (weather, flags, race time)
    - History (time since last switch, "interest" of current focus)
    
    Attributes:
        feature_names: List of feature names for debugging
        normalization_bounds: Dict of (min, max) bounds for each feature
    """
    
    # Default normalization bounds
    DEFAULT_BOUNDS = {
        'gap_to_leader': (0, 120),       # seconds
        'gap_to_next': (0, 30),          # seconds
        'field_density': (0, 50),        # cars within 5s
        'overtakes_per_minute': (0, 10),
        'position_changes': (0, 20),
        'incident_gravity': (0, 1),
        'incident_proximity': (0, 10),
        'pit_stop_probability': (0, 1),
        'tire_degradation': (0, 100),     # percentage
        'race_time_ratio': (0, 1),       # 0-1 of race length
        'time_since_focus_change': (0, 300),  # seconds
        'focus_interest_score': (0, 10),
        # Class features
        'target_class_hypercar': (0, 1),
        'target_class_lmp2': (0, 1),
        'target_class_lmp3': (0, 1),
        'target_class_gt3': (0, 1),
        'class_focus_needed_hypercar': (0, 1),
        'class_focus_needed_lmp2': (0, 1),
        'class_focus_needed_gt3': (0, 1),
        # Interval learning features
        'time_since_camera_change': (0, 60),
        'battle_intensity': (0, 1),
        'is_fcy': (0, 1),
        'focused_car_pitting': (0, 1),
        'recent_overtakes_count': (0, 10),
    }
    
    def __init__(self, cache_ttl: float = 0.5, max_cache_size: int = 100):
        """
        Initialize the FeatureExtractor.
        
        Args:
            cache_ttl: Time-to-live for cached features in seconds
            max_cache_size: Maximum number of entries in cache
        """
        self.feature_names: List[str] = []
        self.normalization_bounds = self.DEFAULT_BOUNDS.copy()
        self._previous_state: Optional[RaceState] = None
        self._current_state: Optional[RaceState] = None
        self._position_history: Dict[int, List[int]] = {}  # slot_id -> [positions]
        self._overtake_times: deque = deque()  # timestamps of detected overtakes (60s window)
        
        # External state tracking (set by autopilot)
        self._last_focus_time: Optional[datetime] = None
        self._last_camera_change_time: Optional[datetime] = None
        
        # Caching system
        self._feature_cache: OrderedDict = OrderedDict()
        self._cache_ttl = cache_ttl
        self._max_cache_size = max_cache_size
        self._cache_hits = 0
        self._cache_misses = 0
        
        self._init_feature_names()
        logger.info(f"[FeatureExtractor] Initialized with cache TTL={cache_ttl}s, max_size={max_cache_size}")
    
    def _init_feature_names(self):
        """Initialize the list of feature names."""
        self.feature_names = [
            # Position metrics
            'gap_to_leader',
            'gap_to_next',
            'leader_gap',
            'field_density',
            'avg_gap_first_third',
            'avg_gap_midfield',
            
            # Activity metrics
            'overtakes_per_minute',
            'position_changes',
            'battle_count',
            'close_race_battle',
            
            # Incident metrics
            'incident_gravity',
            'incident_proximity',
            'cars_lapped_count',
            
            # Strategy metrics
            'pit_stop_probability',
            'tire_degradation',
            'pit_stop_count',
            
            # Condition metrics
            'race_time_ratio',
            'laps_remaining',
            'is_first_half',
            'is_final_lap',
            'track_status_code',
            'weather_code',
            
            # History metrics
            'time_since_focus_change',
            'focus_interest_score',
            'focus_position_change',
            'focus_gap_change',
            
            # Target-specific metrics (for focused car)
            'target_gap_ahead',
            'target_gap_behind',
            'target_in_battle',
            'target_lapped',
            
            # Class metrics
            'target_class_hypercar',
            'target_class_lmp2',
            'target_class_lmp3',
            'target_class_gt3',
            'class_focus_needed_hypercar',
            'class_focus_needed_lmp2',
            'class_focus_needed_gt3',
            
            # Interval learning metrics
            'time_since_camera_change',
            'battle_intensity',
            'is_fcy',
            'focused_car_pitting',
            'recent_overtakes_count',
        ]
    
    def _get_state_hash(self, state: RaceState, focused_car_id: Optional[int]) -> str:
        """Generate a unique hash for the current state.

        Same car fields as RaceState.get_state_hash plus the focused car id,
        so that two states with the same cars but different focus never share
        a cache entry.
        """
        # Create deterministic representation
        cars_repr = []
        for car in sorted(state.cars, key=lambda c: c.get('slot_id', 0)):
            cars_repr.append((
                car.get('slot_id'),
                car.get('position'),
                car.get('time_behind_leader', 0),
                car.get('time_behind_next', 0),
                car.get('pitting', False),
                car.get('laps_completed', 0)
            ))
        
        state_str = f"{state.session_time:.1f}|{state.lap_number}|{state.track_status}|{state.weather}|{state.is_racing}|{focused_car_id}|{cars_repr}"
        return md5(state_str.encode()).hexdigest()
    
    def _get_from_cache(self, state_hash: str) -> Optional[Dict[str, float]]:
        """Get features from cache if valid."""
        if state_hash in self._feature_cache:
            cached_data, cached_time = self._feature_cache[state_hash]
            if time.time() - cached_time < self._cache_ttl:
                self._cache_hits += 1
                logger.debug(f"[FeatureExtractor] Cache hit: {state_hash[:8]} (hits={self._cache_hits}, misses={self._cache_misses})")
                return cached_data.copy()
            else:
                # Remove expired entry
                del self._feature_cache[state_hash]
        return None
    
    def _set_in_cache(self, state_hash: str, features: Dict[str, float]):
        """Store features in cache."""
        # Cache disabled (max size <= 0): skip popitem-on-empty entirely.
        if self._max_cache_size <= 0:
            return
        # Manage cache size
        while len(self._feature_cache) >= self._max_cache_size:
            self._feature_cache.popitem(last=False)
        
        self._feature_cache[state_hash] = (features.copy(), time.time())
        logger.debug(f"[FeatureExtractor] Cache miss: {state_hash[:8]} stored (cache size={len(self._feature_cache)})")
    
    def extract(self, state: RaceState, focused_car_id: Optional[int] = None) -> Dict[str, float]:
        """
        Extract features from race state with caching.
        
        Args:
            state: Current race state
            focused_car_id: Slot ID of currently focused car (optional)
            
        Returns:
            Dictionary of feature_name -> normalized_value (0-1 scale)
        """
        # Check cache first
        state_hash = self._get_state_hash(state, focused_car_id)
        cached_features = self._get_from_cache(state_hash)
        
        if cached_features is not None:
            # Keep the state history consistent: the cached features refer to
            # this same state, so _current_state must also be advanced to it.
            # Otherwise _current_state stays stale while _previous_state moves
            # ahead, and later delta features get computed over the wrong pair.
            self._current_state = state
            # Update history for overtake tracking
            self._update_history(state)
            return cached_features
        
        self._cache_misses += 1
        
        # The current state is the one being processed; _update_history() will
        # promote it to _previous_state for the next call.
        self._current_state = state
        
        # Calculate raw features
        raw_features = self._calculate_raw_features(state, focused_car_id)
        
        # Update state history for next call
        self._update_history(state)
        
        # Normalize features
        normalized = self._normalize_features(raw_features)
        
        # Store in cache
        self._set_in_cache(state_hash, normalized)
        
        return normalized
    
    def _calculate_raw_features(self, state: RaceState, focused_car_id: Optional[int]) -> Dict[str, float]:
        """Calculate raw (unnormalized) feature values."""
        features = {}
        
        if not state.cars:
            # Return default features if no cars
            return self._get_default_features()
        
        # Sort cars by position
        sorted_cars = sorted(state.cars, key=lambda c: c.get('position', 999))
        
        # ============== POSITION METRICS ==============
        
        # Gap to leader
        leader = sorted_cars[0] if sorted_cars else {}
        features['gap_to_leader'] = leader.get('time_behind_leader', 0)
        
        # Gap of leader to 2nd place
        if len(sorted_cars) > 1:
            features['leader_gap'] = sorted_cars[1].get('time_behind_leader', 0) - features['gap_to_leader']
        else:
            features['leader_gap'] = 0
        
        # Gap to next (for car in position 2+)
        features['gap_to_next'] = sorted_cars[1].get('time_behind_next', 0) if len(sorted_cars) > 1 else 0
        
        # Field density (cars within 5 seconds of leader)
        features['field_density'] = sum(
            1 for c in sorted_cars 
            if c.get('time_behind_leader', float('inf')) <= 5
        )
        
        # Average gap from 1st to 3rd
        if len(sorted_cars) >= 3:
            features['avg_gap_first_third'] = (
                sorted_cars[2].get('time_behind_leader', 0) - 
                sorted_cars[0].get('time_behind_leader', 0)
            ) / 2
        else:
            features['avg_gap_first_third'] = 0
        
        # Average gap in midfield (positions 10-20)
        midfield = [c for c in sorted_cars if 10 <= c.get('position', 0) <= 20]
        if midfield:
            gaps = [c.get('time_behind_leader', 0) for c in midfield]
            features['avg_gap_midfield'] = sum(gaps) / len(gaps)
        else:
            features['avg_gap_midfield'] = 0
        
        # ============== ACTIVITY METRICS ==============
        
        # Overtakes per minute
        features['overtakes_per_minute'] = self._calculate_overtake_rate(state)
        
        # Position changes since last check
        features['position_changes'] = self._count_position_changes(state)
        
        # Battle count (pairs with gap < 1s)
        features['battle_count'] = self._count_battles(sorted_cars)
        
        # Is there a close battle for lead?
        features['close_race_battle'] = 1.0 if features['leader_gap'] < 1.0 else 0.0
        
        # ============== INCIDENT METRICS ==============
        
        # Incident gravity / proximity derived from car data (cars stopped
        # on track close to the focused car, or with crash-like status flags).
        incident_keywords = ('accident', 'crash', 'collision', 'dnf', 'dsq',
                            'retired', 'stopped', 'off track', 'offtrack')
        incident_cars = []
        leader_laps_for_inc = sorted_cars[0].get('laps_completed', 0) if sorted_cars else 0
        for car in state.cars:
            finish_status = str(car.get('finish_status', '') or '').lower()
            status = str(car.get('status', '') or '').lower()
            on_track = car.get('is_on_track', True)
            speed = car.get('speed', None)
            stopped = bool(on_track and speed is not None and 0 <= speed < 10.0)
            lapped_inc = bool(car.get('laps_completed', 0) < leader_laps_for_inc)
            if any(k in finish_status or k in status for k in incident_keywords) or (stopped and not lapped_inc):
                incident_cars.append(car)

        features['incident_gravity'] = min(1.0, len(incident_cars) / 5.0)
        if focused_car_id:
            focus_pos = None
            for c in state.cars:
                if c.get('slot_id') == focused_car_id:
                    focus_pos = c.get('position', 0)
                    break
            if focus_pos is not None:
                proximity = min(
                    (abs(c.get('position', 0) - focus_pos) for c in incident_cars),
                    default=float('inf')
                )
                if proximity == float('inf'):
                    features['incident_proximity'] = 0.0
                else:
                    # 0 when adjacent, 1 when 10+ positions away
                    features['incident_proximity'] = max(0.0, min(1.0, 1.0 - proximity / 10.0))
            else:
                features['incident_proximity'] = 0.0
        else:
            features['incident_proximity'] = 0.0
        
        # Cars lapped
        if sorted_cars:
            leader_laps = sorted_cars[0].get('laps_completed', 0)
            features['cars_lapped_count'] = sum(
                1 for c in sorted_cars 
                if c.get('laps_completed', 0) < leader_laps
            )
        else:
            features['cars_lapped_count'] = 0
        
        # ============== STRATEGY METRICS ==============
        
        # Pit stop probability (based on stint length)
        features['pit_stop_probability'] = self._calculate_pit_probability(state)
        
        # Tire degradation (simulated)
        features['tire_degradation'] = self._estimate_tire_degradation(state)
        
        # Active pit stops
        features['pit_stop_count'] = sum(1 for c in state.cars if c.get('pitting', False))
        
        # ============== CONDITION METRICS ==============
        
        # Race time ratio (approximate - assumes 6 hour race)
        estimated_race_length = 6 * 3600  # 6 hours in seconds
        features['race_time_ratio'] = min(state.session_time / estimated_race_length, 1.0)
        
        # Laps remaining (approximate)
        features['laps_remaining'] = max(0, 55 - state.lap_number)
        
        # Race phase indicators
        features['is_first_half'] = 1.0 if features['race_time_ratio'] < 0.5 else 0.0
        features['is_final_lap'] = 1.0 if features['laps_remaining'] <= 3 else 0.0
        
        # Track status code
        status_codes = {'green': 0, 'yellow': 0.5, 'safety_car': 0.75, 'red': 1.0}
        features['track_status_code'] = status_codes.get(state.track_status, 0)
        
        # Weather code
        weather_codes = {'dry': 0, 'wet': 0.5, 'rain': 1.0}
        features['weather_code'] = weather_codes.get(state.weather, 0)
        
        # ============== HISTORY METRICS ==============
        
        # Time since focus change (placeholder - set externally)
        features['time_since_focus_change'] = self._get_time_since_focus_change()
        
        # Focus interest score
        features['focus_interest_score'] = self._calculate_focus_interest(state, focused_car_id)
        
        # Position change of focused car
        features['focus_position_change'] = self._get_position_change(focused_car_id)
        
        # Gap change of focused car
        features['focus_gap_change'] = self._get_gap_change(focused_car_id)
        
        # ============== TARGET-SPECIFIC METRICS ==============
        
        if focused_car_id:
            target = next((c for c in state.cars if c.get('slot_id') == focused_car_id), None)
            if target:
                features['target_gap_ahead'] = target.get('time_behind_next', 0)
                leader_time = sorted_cars[0].get('time_behind_leader', 0) if sorted_cars else 0
                features['target_gap_behind'] = target.get('time_behind_leader', 0) - leader_time if target.get('position', 0) > 1 else 0
                features['target_in_battle'] = 1.0 if 0 < target.get('time_behind_next', float('inf')) < 3.0 else 0.0
                features['target_lapped'] = 1.0 if target.get('laps_completed', 0) < (sorted_cars[0].get('laps_completed', 0) if sorted_cars else 0) else 0.0
            else:
                features['target_gap_ahead'] = 0
                features['target_gap_behind'] = 0
                features['target_in_battle'] = 0
                features['target_lapped'] = 0
        else:
            features['target_gap_ahead'] = 0
            features['target_gap_behind'] = 0
            features['target_in_battle'] = 0
            features['target_lapped'] = 0
        
        # ============== CLASS METRICS ==============
        
        # Class of focused car (one-hot encoding)
        if focused_car_id:
            target = next((c for c in state.cars if c.get('slot_id') == focused_car_id), None)
            car_class = target.get('car_class', 'Unknown') if target else 'Unknown'
        else:
            car_class = 'Unknown'
        
        class_upper = car_class.upper()
        features['target_class_hypercar'] = 1.0 if 'HYPER' in class_upper else 0.0
        features['target_class_lmp2'] = 1.0 if 'LMP2' in class_upper else 0.0
        features['target_class_lmp3'] = 1.0 if 'LMP3' in class_upper else 0.0
        features['target_class_gt3'] = 1.0 if 'GT3' in class_upper else 0.0
        
        # Calculate class distribution in race
        class_counts = {'hypercar': 0, 'lmp2': 0, 'lmp3': 0, 'gt3': 0}
        for car in state.cars:
            c = car.get('car_class', 'Unknown')
            c_upper = c.upper() if c else ''
            if 'HYPER' in c_upper:
                class_counts['hypercar'] += 1
            elif 'LMP2' in c_upper:
                class_counts['lmp2'] += 1
            elif 'LMP3' in c_upper:
                class_counts['lmp3'] += 1
            elif 'GT3' in c_upper:
                class_counts['gt3'] += 1
        
        total_cars = len(state.cars) if state.cars else 1
        
        # Need for class focus (based on class distribution)
        features['class_focus_needed_hypercar'] = class_counts['hypercar'] / total_cars if total_cars > 0 else 0
        features['class_focus_needed_lmp2'] = class_counts['lmp2'] / total_cars if total_cars > 0 else 0
        features['class_focus_needed_gt3'] = class_counts['gt3'] / total_cars if total_cars > 0 else 0
        
        # ============== INTERVAL LEARNING METRICS ==============
        
        # Time since camera change (placeholder)
        features['time_since_camera_change'] = self._get_time_since_camera_change()
        
        # Battle intensity
        features['battle_intensity'] = self._calculate_battle_intensity(sorted_cars)
        
        # FCY status
        features['is_fcy'] = 1.0 if state.track_status in ('safety_car', 'yellow') else 0.0
        
        # Is focused car pitting
        if focused_car_id:
            target = next((c for c in state.cars if c.get('slot_id') == focused_car_id), None)
            features['focused_car_pitting'] = 1.0 if target and target.get('pitting', False) else 0.0
        else:
            features['focused_car_pitting'] = 0.0
        
        # Recent overtakes count
        features['recent_overtakes_count'] = self._count_recent_overtakes()
        
        return features
    
    def _get_default_features(self) -> Dict[str, float]:
        """Return default features when no race data available."""
        return {
            'gap_to_leader': 0,
            'gap_to_next': 0,
            'leader_gap': 0,
            'field_density': 0,
            'avg_gap_first_third': 0,
            'avg_gap_midfield': 0,
            'overtakes_per_minute': 0,
            'position_changes': 0,
            'battle_count': 0,
            'close_race_battle': 0,
            'incident_gravity': 0,
            'incident_proximity': 0,
            'cars_lapped_count': 0,
            'pit_stop_probability': 0,
            'tire_degradation': 0,
            'pit_stop_count': 0,
            'race_time_ratio': 0,
            'laps_remaining': 50,
            'is_first_half': 1.0,
            'is_final_lap': 0.0,
            'track_status_code': 0,
            'weather_code': 0,
            'time_since_focus_change': 0,
            'focus_interest_score': 5.0,
            'focus_position_change': 0,
            'focus_gap_change': 0,
            'target_gap_ahead': 0,
            'target_gap_behind': 0,
            'target_in_battle': 0,
            'target_lapped': 0,
            'target_class_hypercar': 0,
            'target_class_lmp2': 0,
            'target_class_lmp3': 0,
            'target_class_gt3': 0,
            'class_focus_needed_hypercar': 0.25,
            'class_focus_needed_lmp2': 0.25,
            'class_focus_needed_gt3': 0.5,
            'time_since_camera_change': 10,
            'battle_intensity': 0,
            'is_fcy': 0,
            'focused_car_pitting': 0,
            'recent_overtakes_count': 0,
        }
    
    def _count_battles(self, sorted_cars: List[Dict]) -> int:
        """Count number of battles (pairs with gap < 1s)."""
        battles = 0
        for i in range(len(sorted_cars) - 1):
            gap = sorted_cars[i + 1].get('time_behind_next', float('inf'))
            if 0 < gap < 1.0:
                battles += 1
        return battles
    
    def _calculate_overtake_rate(self, state: RaceState) -> float:
        """Calculate overtakes per minute using a 60-second rolling window."""
        now = time.time()

        # Detect position gains relative to the last recorded frame.
        for car in state.cars:
            slot_id = car.get('slot_id')
            history = self._position_history.get(slot_id)
            if history and car.get('position', 0) < history[-1]:
                self._overtake_times.append(now)

        # Discard overtakes outside the 60-second window.
        while self._overtake_times and now - self._overtake_times[0] > 60.0:
            self._overtake_times.popleft()

        return float(len(self._overtake_times))
    
    def _count_position_changes(self, state: RaceState) -> int:
        """Count total position changes from previous state."""
        if not self._previous_state:
            return 0
        
        changes = 0
        prev_positions = {c.get('slot_id'): c.get('position', 0) for c in self._previous_state.cars}
        
        for car in state.cars:
            slot_id = car.get('slot_id')
            if slot_id in prev_positions:
                if car.get('position', 0) != prev_positions[slot_id]:
                    changes += 1
        
        return changes
    
    def _calculate_pit_probability(self, state: RaceState) -> float:
        """Calculate probability of pit stop based on stint length."""
        avg_stint_length = 35
        ramp_start = max(10, avg_stint_length - 15)

        pit_probs = []
        for car in state.cars:
            laps = car.get('laps_completed', 0)
            if laps < ramp_start:
                prob = 0
            elif laps < avg_stint_length:
                prob = (laps - ramp_start) / (avg_stint_length - ramp_start) * 0.3
            else:
                prob = min(1.0, (laps - ramp_start) / (avg_stint_length - ramp_start))
            pit_probs.append(prob)
        
        return sum(pit_probs) / len(pit_probs) if pit_probs else 0
    
    def _estimate_tire_degradation(self, state: RaceState) -> float:
        """Estimate tire degradation percentage."""
        degradation = []
        for car in state.cars:
            laps = car.get('laps_completed', 0)
            deg = min(100, laps * 2.5)
            degradation.append(deg)
        
        return sum(degradation) / len(degradation) if degradation else 0
    
    def update_focus_time(self):
        """Update last focus change time - call when focus changes."""
        self._last_focus_time = datetime.now()
    
    def update_camera_change_time(self):
        """Update last camera change time - call when camera changes."""
        self._last_camera_change_time = datetime.now()
    
    def _get_time_since_focus_change(self) -> float:
        """Get time since last focus change."""
        if not self._last_focus_time:
            return 0
        return (datetime.now() - self._last_focus_time).total_seconds()
    
    def _calculate_focus_interest(self, state: RaceState, focused_car_id: Optional[int]) -> float:
        """Calculate interest score for currently focused car."""
        if not focused_car_id:
            return 5.0
        
        target = next((c for c in state.cars if c.get('slot_id') == focused_car_id), None)
        if not target:
            return 5.0
        
        score = 5.0
        
        # Position-based interest
        pos = target.get('position', 0)
        if pos <= 3:
            score += 2
        elif pos <= 10:
            score += 1
        
        # Battle-based interest
        gap_next = target.get('time_behind_next', float('inf'))
        if 0 < gap_next < 2.0:
            score += 2
        elif gap_next < 5.0:
            score += 1
        
        # Pitting penalty
        if target.get('pitting', False):
            score -= 2
        
        return max(0, min(10, score))
    
    def _get_position_change(self, focused_car_id: Optional[int]) -> int:
        """Get position change of focused car."""
        if not focused_car_id or not self._previous_state:
            return 0
        
        prev_car = next((c for c in self._previous_state.cars if c.get('slot_id') == focused_car_id), None)
        if not prev_car:
            return 0
        
        current_car = next((c for c in self._current_state.cars if c.get('slot_id') == focused_car_id), None) if hasattr(self, '_current_state') and self._current_state else None
        if not current_car:
            return 0
        
        return current_car.get('position', 0) - prev_car.get('position', 0)
    
    def _get_gap_change(self, focused_car_id: Optional[int]) -> float:
        """Get gap change of focused car."""
        if not focused_car_id or not self._previous_state:
            return 0.0
        
        prev_car = next((c for c in self._previous_state.cars if c.get('slot_id') == focused_car_id), None)
        if not prev_car:
            return 0.0
        
        current_car = next((c for c in self._current_state.cars if c.get('slot_id') == focused_car_id), None) if hasattr(self, '_current_state') and self._current_state else None
        if not current_car:
            return 0.0
        
        prev_gap = prev_car.get('time_behind_next', 0.0)
        current_gap = current_car.get('time_behind_next', 0.0)
        
        return current_gap - prev_gap
    
    def _get_time_since_camera_change(self) -> float:
        """Get time since last camera change."""
        if not self._last_camera_change_time:
            return 10.0  # Default to 10s if never changed
        return (datetime.now() - self._last_camera_change_time).total_seconds()
    
    def _calculate_battle_intensity(self, sorted_cars: List[Dict]) -> float:
        """Calculate battle intensity based on gaps"""
        if not sorted_cars:
            return 0.0
        
        intensity = 0.0
        battles_found = 0
        
        for i in range(len(sorted_cars) - 1):
            gap = sorted_cars[i + 1].get('time_behind_next', float('inf'))
            if 0 < gap < 0.5:
                intensity += 1.0
                battles_found += 1
            elif 0.5 <= gap < 1.0:
                intensity += 0.5
                battles_found += 1
            elif 1.0 <= gap < 2.0:
                intensity += 0.2
                battles_found += 1
        
        return min(1.0, intensity / 3.0)
    
    def _count_recent_overtakes(self) -> int:
        """Count recent overtakes from position history"""
        if not self._previous_state:
            return 0
        
        overtakes = 0
        current_positions = {}
        
        for car in self._previous_state.cars:
            slot_id = car.get('slot_id')
            pos = car.get('position', 0)
            if slot_id in self._position_history and len(self._position_history[slot_id]) > 0:
                prev_pos = self._position_history[slot_id][-1]
                if pos < prev_pos:
                    overtakes += 1
        
        return min(10, overtakes)
    
    def _update_history(self, state: RaceState):
        """Update internal state history."""
        self._previous_state = state
        
        # Update position history
        for car in state.cars:
            slot_id = car.get('slot_id')
            position = car.get('position', 0)
            if slot_id not in self._position_history:
                self._position_history[slot_id] = []
            self._position_history[slot_id].append(position)
            # Keep only last 10 positions
            if len(self._position_history[slot_id]) > 10:
                self._position_history[slot_id] = self._position_history[slot_id][-10:]
    
    def _normalize_features(self, raw_features: Dict[str, float]) -> Dict[str, float]:
        """Normalize features to 0-1 range."""
        normalized = {}
        
        for name, value in raw_features.items():
            bounds = self.normalization_bounds.get(name, (0, 1))
            min_val, max_val = bounds
            
            if max_val == min_val:
                normalized[name] = 0.5
            else:
                normalized[name] = (value - min_val) / (max_val - min_val)
                normalized[name] = max(0, min(1, normalized[name]))
        
        return normalized
    
    def normalize(self, features: Dict[str, float]) -> Dict[str, float]:
        """
        Normalize a dictionary of features.
        
        This is a public method for external use.
        
        Args:
            features: Raw feature values
            
        Returns:
            Normalized features (0-1 scale)
        """
        return self._normalize_features(features)
    
    def get_feature_names(self) -> List[str]:
        """
        Get list of feature names for debugging.
        
        Returns:
            List of feature names
        """
        return self.feature_names.copy()
    
    def get_feature_vector(self, state: RaceState, focused_car_id: Optional[int] = None):
        """
        Get feature vector for ML model input.
        
        Args:
            state: Current race state
            focused_car_id: Currently focused car (optional)
            
        Returns:
            Numpy array if numpy available, otherwise list of floats
        """
        features = self.extract(state, focused_car_id)
        vector = [features.get(name, 0) for name in self.feature_names]
        
        if NUMPY_AVAILABLE:
            return np.array(vector)
        return vector
    
    def get_cache_stats(self) -> Dict[str, Any]:
        """
        Get cache performance statistics.
        
        Returns:
            Dictionary with cache stats
        """
        total_requests = self._cache_hits + self._cache_misses
        hit_ratio = self._cache_hits / total_requests if total_requests > 0 else 0
        
        return {
            'hits': self._cache_hits,
            'misses': self._cache_misses,
            'total_requests': total_requests,
            'hit_ratio': hit_ratio,
            'cache_size': len(self._feature_cache),
            'max_cache_size': self._max_cache_size,
            'cache_ttl': self._cache_ttl
        }
    
    def clear_cache(self):
        """Clear the feature cache."""
        self._feature_cache.clear()
        self._cache_hits = 0
        self._cache_misses = 0
        logger.info("[FeatureExtractor] Cache cleared")
    
    def set_cache_ttl(self, ttl: float):
        """Set cache time-to-live in seconds."""
        self._cache_ttl = ttl
        logger.info(f"[FeatureExtractor] Cache TTL set to {ttl}s")
    
    def set_max_cache_size(self, max_size: int):
        """Set maximum cache size."""
        self._max_cache_size = max_size
        if max_size <= 0:
            self._feature_cache.clear()
        else:
            while len(self._feature_cache) > max_size:
                self._feature_cache.popitem(last=False)
        logger.info(f"[FeatureExtractor] Max cache size set to {max_size}")
    
    def reset(self):
        """Reset internal state history."""
        self._previous_state = None
        self._current_state = None
        self._position_history.clear()
        self._overtake_times.clear()
        self.clear_cache()
        logger.info("[FeatureExtractor] Reset")


# Module exports
__all__ = ['FeatureExtractor', 'RaceState']