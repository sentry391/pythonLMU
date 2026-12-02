"""
Learning Data Models

This module contains the data structures used for machine learning and
performance tracking in the LMU Broadcasting autopilot system.

Classes:
    DecisionRecord: Records each decision made by the autopilot
    LearningMetrics: Performance metrics of the system
    SituationFeatures: Features extracted from each race moment
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional, List, Dict, Any, Literal
import json


@dataclass
class SituationFeatures:
    """
    Features extracted from a specific race moment.
    
    These features are used to train the ML model and understand
    the context of each decision made by the autopilot.
    
    Attributes:
        timestamp: When these features were extracted
        race_position: Current position of the car (1-n)
        car_class: Category of car (Hypercar, LMP2, LMP3, GT)
        lap_number: Current lap in the race
        gap_to_leader: Time gap to the race leader in seconds
        gap_to_next: Time gap to the car ahead in seconds
        is_pitting: Whether the car is currently in pit lane
        is_on_track: Whether the car is on the race track
        total_cars: Total number of cars in the race
        leader_gap: Gap of leader to second place
        battle_intensity: 0-1 score of how intense the nearby battle is
        track_status: Current track condition (green, yellow, safety_car)
        weather_condition: Current weather (dry, wet, rain)
        telemetry_available: Whether shared memory telemetry is connected
    """
    
    timestamp: datetime = field(default_factory=datetime.now)
    race_position: int = 0
    car_class: str = "Unknown"
    lap_number: int = 0
    gap_to_leader: float = 0.0
    gap_to_next: float = 0.0
    is_pitting: bool = False
    is_on_track: bool = True
    total_cars: int = 0
    leader_gap: float = 0.0
    battle_intensity: float = 0.0
    track_status: Literal["green", "yellow", "safety_car", "red"] = "green"
    weather_condition: Literal["dry", "wet", "rain"] = "dry"
    telemetry_available: bool = False
    
    # Additional derived features
    is_leader: bool = False
    is_in_battle: bool = False
    position_change_rate: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert SituationFeatures to dictionary.
        
        Returns:
            Dictionary representation with datetime as ISO string
        """
        data = asdict(self)
        data['timestamp'] = self.timestamp.isoformat()
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SituationFeatures':
        """
        Create SituationFeatures from dictionary.
        
        Args:
            data: Dictionary containing feature data
            
        Returns:
            New SituationFeatures instance
        """
        if 'timestamp' in data and isinstance(data['timestamp'], str):
            data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        return cls(**data)
    
    def to_json(self) -> str:
        """Serialize SituationFeatures to JSON string."""
        return json.dumps(self.to_dict(), indent=2)
    
    @classmethod
    def from_json(cls, json_str: str) -> 'SituationFeatures':
        """Deserialize SituationFeatures from JSON string."""
        return cls.from_dict(json.loads(json_str))
    
    @property
    def feature_vector(self) -> List[float]:
        """
        Get normalized feature vector for ML model input.
        
        Returns:
            List of normalized float values representing the situation
        """
        return [
            self.race_position / max(self.total_cars, 1),  # Normalized position
            self._class_to_numeric(),
            self.lap_number / 100.0,  # Approximate max laps
            min(self.gap_to_leader / 60.0, 1.0),  # Capped at 60s
            min(self.gap_to_next / 10.0, 1.0),  # Capped at 10s
            float(self.is_pitting),
            float(self.is_on_track),
            self.battle_intensity,
            self._track_status_to_numeric(),
            self._weather_to_numeric(),
            float(self.telemetry_available),
            float(self.is_leader),
            float(self.is_in_battle)
        ]
    
    def _class_to_numeric(self) -> float:
        """Convert car class to numeric value."""
        mapping = {
            "Hypercar": 0, "LMP2_ELMS": 1, "LMP2": 2, "LMP3": 3, 
            "GTE": 4, "GT3": 5, "Unknown": 6
        }
        return mapping.get(self.car_class, 6) / 6.0
    
    def _track_status_to_numeric(self) -> float:
        """Convert track status to numeric."""
        mapping = {"green": 0, "yellow": 0.5, "safety_car": 0.75, "red": 1.0}
        return mapping.get(self.track_status, 0)
    
    def _weather_to_numeric(self) -> float:
        """Convert weather to numeric."""
        mapping = {"dry": 0, "wet": 0.5, "rain": 1.0}
        return mapping.get(self.weather_condition, 0)


@dataclass
class DecisionRecord:
    """
    Record of each decision made by the autopilot system.
    
    This is the core data structure for learning from autopilot decisions.
    It captures the context (situation), the action taken, and the outcome.
    
    Attributes:
        decision_id: Unique identifier for this decision
        timestamp: When the decision was made
        situation: Features of the race at decision time
        action_type: Type of action taken (focus_car, switch_camera, etc.)
        target_slot_id: Slot ID of the car that was focused
        target_driver_name: Name of the driver targeted
        target_position: Position of the target car
        was_manual_override: Whether this was a user override
        was_pinned_car: Whether pinned car feature was used
        was_random_mode: Whether random mode was active
        autopilot_mode: Current autopilot mode when decision was made
        was_successful: Whether the decision achieved its goal (optional, filled later)
        reward_score: Optional reward score for ML training
    """
    
    decision_id: str
    timestamp: datetime = field(default_factory=datetime.now)
    situation: Optional[SituationFeatures] = None
    action_type: Literal[
        "focus_car", 
        "switch_camera", 
        "toggle_random", 
        "pin_car",
        "unpin_car",
        "manual_navigation"
    ] = "focus_car"
    target_slot_id: int = 0
    target_driver_name: str = ""
    target_position: int = 0
    was_manual_override: bool = False
    was_pinned_car: bool = False
    was_random_mode: bool = False
    autopilot_mode: str = "TopBattle"
    was_successful: Optional[bool] = None
    reward_score: Optional[float] = None
    
    # Metadata
    processing_time_ms: float = 0.0
    model_version: str = "1.0.0"
    
    def __post_init__(self):
        """Generate decision_id if not provided."""
        if not self.decision_id:
            self.decision_id = f"decision_{self.timestamp.strftime('%Y%m%d_%H%M%S')}_{id(self)}"
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert DecisionRecord to dictionary.
        
        Returns:
            Dictionary with nested situation converted to dict
        """
        data = asdict(self)
        if self.situation:
            data['situation'] = self.situation.to_dict()
        data['timestamp'] = self.timestamp.isoformat()
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'DecisionRecord':
        """
        Create DecisionRecord from dictionary.
        
        Args:
            data: Dictionary containing decision data
            
        Returns:
            New DecisionRecord instance
        """
        if 'timestamp' in data and isinstance(data['timestamp'], str):
            data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        
        if 'situation' in data and data['situation']:
            data['situation'] = SituationFeatures.from_dict(data['situation'])
        
        return cls(**data)
    
    def to_json(self) -> str:
        """Serialize DecisionRecord to JSON string."""
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)
    
    @classmethod
    def from_json(cls, json_str: str) -> 'DecisionRecord':
        """Deserialize DecisionRecord from JSON string."""
        return cls.from_dict(json.loads(json_str))
    
    def mark_success(self, successful: bool, reward: Optional[float] = None):
        """
        Mark the decision outcome after some time has passed.
        
        Args:
            successful: Whether the decision was successful
            reward: Optional reward score for ML training
        """
        self.was_successful = successful
        if reward is not None:
            self.reward_score = reward
        elif successful:
            self.reward_score = 1.0
        else:
            self.reward_score = -1.0
    
    @property
    def is_complete(self) -> bool:
        """Check if the decision has been evaluated."""
        return self.was_successful is not None
    
    @property
    def label(self) -> int:
        """
        Get numeric label for classification training.
        
        Returns:
            1 if successful, 0 if failed, -1 if incomplete
        """
        if self.was_successful is None:
            return -1
        return 1 if self.was_successful else 0


@dataclass
class LearningMetrics:
    """
    Performance metrics of the autopilot learning system.
    
    Tracks various metrics to evaluate and improve the autopilot
    performance over time.
    
    Attributes:
        timestamp: When these metrics were recorded
        total_decisions: Total number of decisions made
        successful_decisions: Number of successful decisions
        failed_decisions: Number of failed decisions
        pending_decisions: Decisions awaiting evaluation
        accuracy: Success rate as percentage (0-100)
        average_reward: Mean reward score across all decisions
        reward_std: Standard deviation of reward scores
        class_accuracy: Accuracy broken down by car class
        position_accuracy: Accuracy broken down by race position
        avg_processing_time_ms: Average decision processing time
        model_version: Version of the ML model being used
        training_samples: Number of samples in training set
        feature_importance: Relative importance of each feature
        drift_detected: Whether concept drift has been detected
    """
    
    timestamp: datetime = field(default_factory=datetime.now)
    total_decisions: int = 0
    successful_decisions: int = 0
    failed_decisions: int = 0
    pending_decisions: int = 0
    accuracy: float = 0.0
    average_reward: float = 0.0
    reward_std: float = 0.0
    class_accuracy: Dict[str, float] = field(default_factory=dict)
    position_accuracy: Dict[int, float] = field(default_factory=dict)
    avg_processing_time_ms: float = 0.0
    model_version: str = "1.0.0"
    training_samples: int = 0
    feature_importance: Dict[str, float] = field(default_factory=dict)
    drift_detected: bool = False
    
    # Additional metrics
    last_update: Optional[datetime] = None
    streak_count: int = 0
    best_streak: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert LearningMetrics to dictionary.
        
        Returns:
            Dictionary with datetime converted to ISO string
        """
        data = asdict(self)
        data['timestamp'] = self.timestamp.isoformat()
        if self.last_update:
            data['last_update'] = self.last_update.isoformat()
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LearningMetrics':
        """
        Create LearningMetrics from dictionary.
        
        Args:
            data: Dictionary containing metrics data
            
        Returns:
            New LearningMetrics instance
        """
        if 'timestamp' in data and isinstance(data['timestamp'], str):
            data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        if 'last_update' in data and isinstance(data['last_update'], str):
            data['last_update'] = datetime.fromisoformat(data['last_update'])
        return cls(**data)
    
    def to_json(self) -> str:
        """Serialize LearningMetrics to JSON string."""
        return json.dumps(self.to_dict(), indent=2)
    
    @classmethod
    def from_json(cls, json_str: str) -> 'LearningMetrics':
        """Deserialize LearningMetrics from JSON string."""
        return cls.from_dict(json.loads(json_str))
    
    def update_from_decisions(self, decisions: List[DecisionRecord]):
        """
        Update metrics based on a list of decision records.
        
        Args:
            decisions: List of DecisionRecord to analyze
        """
        self.total_decisions = len(decisions)
        self.pending_decisions = sum(1 for d in decisions if not d.is_complete)
        self.successful_decisions = sum(1 for d in decisions if d.was_successful is True)
        self.failed_decisions = sum(1 for d in decisions if d.was_successful is False)
        
        if self.total_decisions > 0 and self.pending_decisions < self.total_decisions:
            self.accuracy = (self.successful_decisions / 
                          (self.total_decisions - self.pending_decisions)) * 100
        
        # Calculate reward statistics
        completed = [d for d in decisions if d.reward_score is not None]
        if completed:
            rewards = [d.reward_score for d in completed]
            self.average_reward = sum(rewards) / len(rewards)
            if len(rewards) > 1:
                mean = self.average_reward
                variance = sum((r - mean) ** 2 for r in rewards) / len(rewards)
                self.reward_std = variance ** 0.5
        
        # Calculate class accuracy
        class_groups: Dict[str, List[DecisionRecord]] = {}
        for d in decisions:
            if d.situation and d.is_complete:
                cls = d.situation.car_class
                if cls not in class_groups:
                    class_groups[cls] = []
                class_groups[cls].append(d)
        
        for cls, decs in class_groups.items():
            success = sum(1 for d in decs if d.was_successful)
            self.class_accuracy[cls] = (success / len(decs)) * 100 if decs else 0
        
        # Calculate position accuracy
        pos_groups: Dict[int, List[DecisionRecord]] = {}
        for d in decisions:
            if d.is_complete:
                pos = d.target_position
                if pos not in pos_groups:
                    pos_groups[pos] = []
                pos_groups[pos].append(d)
        
        for pos, decs in pos_groups.items():
            success = sum(1 for d in decs if d.was_successful)
            self.position_accuracy[pos] = (success / len(decs)) * 100 if decs else 0
        
        # Update timing
        processed = [d for d in decisions if d.processing_time_ms > 0]
        if processed:
            self.avg_processing_time_ms = sum(d.processing_time_ms for d in processed) / len(processed)
        
        self.last_update = datetime.now()
    
    @property
    def success_rate(self) -> float:
        """Get success rate as percentage (0-100)."""
        return self.accuracy
    
    @property
    def failure_rate(self) -> float:
        """Get failure rate as percentage (0-100)."""
        evaluated = self.total_decisions - self.pending_decisions
        if evaluated == 0:
            return 0.0
        return (self.failed_decisions / evaluated) * 100
    
    @property
    def is_healthy(self) -> bool:
        """Check if the system is performing well."""
        return self.accuracy >= 70.0 and not self.drift_detected
    
    @property
    def summary(self) -> str:
        """Get a human-readable summary of the metrics."""
        return (
            f"Accuracy: {self.accuracy:.1f}% | "
            f"Total: {self.total_decisions} | "
            f"Success: {self.successful_decisions} | "
            f"Pending: {self.pending_decisions}"
        )