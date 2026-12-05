"""Race Phase Calculator - Determines race phase and provides weight multipliers"""
from enum import Enum
from typing import List, Optional, Dict
from loguru import logger

from models.race_car import RaceCar
from models.session_info import SessionInfo


class RacePhase(Enum):
    START = "Start"
    MID_RACE = "MidRace"
    CLOSING_LAPS = "ClosingLaps"
    FINISH = "Finish"
    POST_RACE = "PostRace"


class RacePhaseCalculator:
    """Calculates current race phase and provides weight multipliers"""
    
    def __init__(self):
        self._current_phase: RacePhase = RacePhase.START
        self._laps_completed: int = 0
        self._total_laps: Optional[int] = None
    
    def reset(self):
        """Discard the previous session's lap count and lap limit."""
        self._current_phase = RacePhase.START
        self._laps_completed = 0
        self._total_laps = None

    @property
    def current_phase(self) -> RacePhase:
        return self._current_phase
    
    @property
    def laps_completed(self) -> int:
        return self._laps_completed
    
    @property
    def laps_remaining(self) -> Optional[int]:
        if self._total_laps is None:
            return None
        return self._total_laps - self._laps_completed
    
    def update_phase(self, cars: List[RaceCar], session_info: Optional[SessionInfo] = None):
        """Update phase based on current race state"""
        if not cars:
            return
        
        self._laps_completed = max(c.laps_completed for c in cars)
        
        if self._total_laps is None and session_info:
            if hasattr(session_info, 'maximum_laps') and session_info.maximum_laps > 0:
                self._total_laps = int(session_info.maximum_laps)
            elif hasattr(session_info, 'end_event_time'):
                pass
        
        self._determine_phase()
    
    def _determine_phase(self):
        """Determine current phase based on laps"""
        if self._laps_completed <= 2:
            self._current_phase = RacePhase.START
        elif self.laps_remaining is not None:
            if self.laps_remaining <= 0:
                self._current_phase = RacePhase.POST_RACE
            elif self.laps_remaining == 1:
                self._current_phase = RacePhase.FINISH
            elif self.laps_remaining <= 5:
                self._current_phase = RacePhase.CLOSING_LAPS
            else:
                self._current_phase = RacePhase.MID_RACE
        else:
            if self._laps_completed > 5:
                self._current_phase = RacePhase.MID_RACE
            else:
                self._current_phase = RacePhase.START
    
    def get_phase_weights(self) -> Dict[str, float]:
        """Get weight multipliers based on current phase"""
        weights = {}
        
        if self._current_phase == RacePhase.START:
            weights["proximity"] = 1.5
            weights["cluster_bonus"] = 1.4
            weights["position"] = 1.0
            weights["battle"] = 1.3
            weights["overtake"] = 1.2
            weights["focus_fast"] = 0.5
            weights["focus_slow"] = 1.2
            weights["pace"] = 0.8
            weights["fuel"] = 0.3
            weights["consistency"] = 0.5
        
        elif self._current_phase == RacePhase.MID_RACE:
            weights["proximity"] = 1.2
            weights["cluster_bonus"] = 1.1
            weights["position"] = 0.9
            weights["battle"] = 1.2
            weights["overtake"] = 1.0
            weights["focus_fast"] = 0.8
            weights["focus_slow"] = 1.0
            weights["pace"] = 0.9
            weights["fuel"] = 0.4
            weights["consistency"] = 0.6
        
        elif self._current_phase == RacePhase.CLOSING_LAPS:
            weights["proximity"] = 1.3
            weights["cluster_bonus"] = 1.0
            weights["position"] = 1.3
            weights["battle"] = 1.4
            weights["overtake"] = 1.3
            weights["focus_fast"] = 0.6
            weights["focus_slow"] = 0.7
            weights["pace"] = 1.0
            weights["fuel"] = 0.6
            weights["consistency"] = 0.7
        
        elif self._current_phase == RacePhase.FINISH:
            weights["proximity"] = 1.4
            weights["cluster_bonus"] = 0.8
            weights["position"] = 1.5
            weights["battle"] = 1.5
            weights["overtake"] = 1.4
            weights["focus_fast"] = 0.4
            weights["focus_slow"] = 0.5
            weights["pace"] = 1.1
            weights["fuel"] = 0.5
            weights["consistency"] = 0.8
        
        else:
            weights["position"] = 1.0
            weights["focus_slow"] = 0.3
        
        return weights
    
    def get_min_stay_time(self) -> float:
        """Get minimum stay time in seconds based on phase (matches C#)"""
        return {
            RacePhase.START: 2.0,
            RacePhase.MID_RACE: 4.0,
            RacePhase.CLOSING_LAPS: 6.0,
            RacePhase.FINISH: 10.0,
            RacePhase.POST_RACE: 3.0
        }.get(self._current_phase, 4.0)
    
    def should_force_focus_to_leader(self, cars: List[RaceCar]) -> Optional[RaceCar]:
        """Determine if should force focus to leader"""
        if self._current_phase not in (RacePhase.FINISH, RacePhase.CLOSING_LAPS):
            return None
        
        valid_cars = [c for c in cars if not c.pitting]
        if not valid_cars:
            return None
        
        leader = min(valid_cars, key=lambda c: c.time_behind_leader)
        
        if self._current_phase == RacePhase.FINISH:
            sorted_cars = sorted(valid_cars, key=lambda c: c.time_behind_leader)
            if len(sorted_cars) >= 2:
                second = sorted_cars[1]
                gap = second.time_behind_leader - leader.time_behind_leader
                if gap < 3.0:
                    return leader
        
        return None
    
    def __str__(self) -> str:
        laps_info = f", {self.laps_remaining} laps remaining" if self.laps_remaining else ""
        return f"Phase: {self._current_phase.value} (Lap {self._laps_completed}{laps_info})"
