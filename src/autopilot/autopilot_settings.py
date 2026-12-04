"""Autopilot Settings - Configuration and presets"""
from dataclasses import dataclass, field
from typing import Dict, Set
from enum import Enum


class AutopilotMode(Enum):
    BALANCED = "Balanced"
    LEADER_ONLY = "LeaderOnly"
    MAX_ACTION = "MaxAction"
    WHOLE_GRID = "WholeGrid"
    CUSTOM = "Custom"
    AUTO_SESSION = "AutoSession"


@dataclass
class AutopilotSettings:
    """Settings for the autopilot"""
    mode: AutopilotMode = AutopilotMode.BALANCED
    enabled_classes: Set[str] = field(default_factory=lambda: {"Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GTE", "GT3"})
    min_seconds_per_car: int = 8
    max_seconds_per_car: int = 15
    
    # Cooldown settings to prevent bouncing
    cooldown_seconds: int = 40  # Seconds before a car can be refocused
    cooldown_intensity_threshold: float = 0.8  # Skip cooldown if battle intensity >= this
    enable_cooldown: bool = True
    cooldown_hard_exclude: bool = True  # Hard exclude recently focused cars
    
    weight_battle: float = 1.0
    weight_overtake: float = 1.0
    weight_leader: float = 0.8
    weight_best_lap: float = 0.6
    weight_storyline: float = 0.5
    weight_cluster: float = 0.7
    weight_trending: float = 0.5
    weight_proximity: float = 1.3
    weight_prediction: float = 1.3
    weight_closing_laps: float = 1.2
    weight_urgency: float = 1.0
    weight_fuel: float = 0.5
    weight_consistency: float = 0.5
    weight_volatility: float = 0.5
    
    excluded_car_ids: Set[int] = field(default_factory=set)
    enable_immediate_change: bool = True
    enable_alerts: bool = True
    
    def get_weights(self) -> Dict[str, float]:
        """Get all weights as dictionary"""
        return {
            "battle": self.weight_battle,
            "overtake": self.weight_overtake,
            "position": self.weight_leader,
            "pace": self.weight_best_lap,
            "storyline": self.weight_storyline,
            "cluster_bonus": self.weight_cluster,
            "trending": self.weight_trending,
            "proximity": self.weight_proximity,
            "prediction": self.weight_prediction,
            "closing_laps": self.weight_closing_laps,
            "urgency": self.weight_urgency,
            "fuel": self.weight_fuel,
            "consistency": self.weight_consistency,
            "volatility": self.weight_volatility
        }
    
    def get_cooldown_config(self) -> Dict[str, any]:
        """Get cooldown configuration"""
        return {
            "cooldown_seconds": self.cooldown_seconds,
            "intensity_threshold": self.cooldown_intensity_threshold,
            "enabled": self.enable_cooldown,
            "hard_exclude": self.cooldown_hard_exclude
        }
    
    @staticmethod
    def get_preset(mode: AutopilotMode) -> 'AutopilotSettings':
        """Get preset settings"""
        if mode == AutopilotMode.LEADER_ONLY:
            return AutopilotSettings(
                mode=mode,
                weight_battle=0.2,
                weight_overtake=0.2,
                weight_leader=2.0,
                weight_best_lap=0.1,
                weight_storyline=0.1,
                weight_cluster=0.3,
                weight_trending=0.3,
                weight_proximity=0.5,
                weight_prediction=0.5,
                weight_closing_laps=0.5,
                weight_urgency=0.5,
                weight_fuel=0.5,
                weight_consistency=0.5,
                weight_volatility=0.5
            )
        elif mode == AutopilotMode.MAX_ACTION:
            return AutopilotSettings(
                mode=mode,
                weight_battle=2.0,
                weight_overtake=2.0,
                weight_leader=0.3,
                weight_best_lap=1.5,
                weight_storyline=1.0,
                weight_cluster=1.5,
                weight_trending=1.5,
                weight_proximity=1.8,
                weight_prediction=2.0,
                weight_closing_laps=1.5,
                weight_urgency=1.5,
                weight_fuel=0.5,
                weight_consistency=0.5,
                weight_volatility=0.5
            )
        elif mode == AutopilotMode.WHOLE_GRID:
            return AutopilotSettings(
                mode=mode,
                min_seconds_per_car=5,
                max_seconds_per_car=10,
                weight_battle=0.8,
                weight_overtake=0.8,
                weight_leader=0.5,
                weight_best_lap=0.8,
                weight_storyline=0.8,
                weight_cluster=1.0,
                weight_trending=0.8,
                weight_proximity=1.0,
                weight_prediction=1.0,
                weight_closing_laps=0.8,
                weight_urgency=0.8,
                weight_fuel=0.5,
                weight_consistency=0.5,
                weight_volatility=0.5
            )
        else:
            return AutopilotSettings(mode=mode)


@dataclass
class FocusHistoryEntry:
    """Entry in focus history"""
    car_id: int
    driver_name: str
    start_time: float
    end_time: float = 0.0
    
    @property
    def duration(self) -> float:
        if self.end_time > 0:
            return self.end_time - self.start_time
        import time
        return time.time() - self.start_time
