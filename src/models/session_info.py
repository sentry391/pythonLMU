"""Session Info model"""
from dataclasses import dataclass
from typing import List, Dict, Any


@dataclass
class SessionInfo:
    session: str = ""
    current_event_time: float = 0.0
    end_event_time: float = 0.0
    game_phase: int = 0
    ambient_temp: float = 0.0
    track_temp: float = 0.0
    raining: float = 0.0
    number_of_vehicles: int = 0
    sector_flags: List[str] = None
    
    # Additional REST API fields
    time_remaining_in_game_phase: float = 0.0
    track_name: str = ""
    game_mode: str = ""
    max_time: float = 0.0
    start_event_time: float = 0.0
    race_completion: Dict[str, float] = None
    yellow_flag_state: str = ""
    number_of_players: int = 0
    max_players: int = 0
    lap_distance: float = 0.0
    raining_intensity: float = 0.0
    average_path_wetness: float = 0.0
    max_path_wetness: float = 0.0
    min_path_wetness: float = 0.0
    wind_speed: Dict[str, float] = None
    in_realtime: bool = False
    password_protected: bool = False
    server_name: str = ""
    server_port: int = 0
    player_name: str = ""
    player_file_name: str = ""
    # Preserve the difference between an omitted weather reading and an explicit zero.
    narrator_conditions: Dict[str, float] = None
    
    def __post_init__(self):
        if self.narrator_conditions is None:
            self.narrator_conditions = {}
        if self.sector_flags is None:
            self.sector_flags = []
        if self.race_completion is None:
            self.race_completion = {}
        if self.wind_speed is None:
            self.wind_speed = {}
    
    @property
    def is_racing(self) -> bool:
        return self.game_phase == 5
    
    @property
    def is_countdown(self) -> bool:
        return self.game_phase in (1, 2, 3, 4)
    
    @property
    def remaining_time(self) -> float:
        return max(0, self.time_remaining_in_game_phase)
    
    @property
    def remaining_time_formatted(self) -> str:
        remaining = self.remaining_time
        if remaining <= 0:
            return "FINISH"
        hours = int(remaining // 3600)
        minutes = int((remaining % 3600) // 60)
        seconds = int(remaining % 60)
        if hours > 0:
            return f"{hours}h {minutes}m"
        return f"{minutes}m {seconds}s"
    
    @property
    def weather_status(self) -> str:
        if self.raining > 0.5:
            return "Heavy Rain"
        elif self.raining > 0.2:
            return "Rain"
        elif self.raining > 0:
            return "Light Rain"
        return "Dry"
    
    @property
    def track_condition(self) -> str:
        if self.track_temp > 40:
            return "Hot"
        elif self.track_temp > 25:
            return "Optimal"
        elif self.track_temp > 15:
            return "Cool"
        return "Cold"
    
    @property
    def race_completion_percent(self) -> float:
        return self.race_completion.get('timeCompletion', 0.0) * 100.0
    
    @property
    def wind_speed_kmh(self) -> float:
        return self.wind_speed.get('velocity', 0.0) * 3.6
