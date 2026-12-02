"""Hybrid Race Car model - combines API + Shared Memory data"""
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class LMU_PenaltyTypes(Enum):
    NO_PENALTY = "NoPenalty"
    DRIVE_THROUGH = "DriveThrough"
    STOP_AND_GO = "StopAndGo"
    TIME_PENALTY = "TimePenalty"
    PENALTY_35 = "Penalty35"
    PENALTY_45 = "Penalty45"
    WARNING = "Warning"
    SLOW_DOWN = "SlowDown"


@dataclass
class HybridRaceCar:
    slot_id: int = 0
    driver_name: str = ""
    vehicle_name: str = ""
    car_class: str = ""
    car_number: str = ""
    
    # From API (5Hz)
    position: int = 0
    laps_completed: int = 0
    best_lap_time: float = 0.0
    last_lap_time: float = 0.0
    time_behind_leader: float = 0.0
    time_behind_next: float = 0.0
    pit_stop_count: int = 0
    stint_laps: int = 0
    is_pitting: bool = False
    
    # From Shared Memory (50-100Hz)
    speed: float = 0.0
    rpm: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    steer: float = 0.0
    gear: int = 0
    
    # Tire compounds (from telemetry)
    front_tire_compound: str = ""
    rear_tire_compound: str = ""
    
    # Status
    current_penalty: LMU_PenaltyTypes = LMU_PenaltyTypes.NO_PENALTY
    cuts: int = 0
    fuel_liters: float = 0.0
    fuel_percent: float = 0.0
    battery_percent: float = 0.0
    battery_value: float = 0.0
    max_battery: float = 0.0
    
    # State flags
    is_in_pit: bool = False
    is_on_track: bool = True
    is_still_racing: bool = True
    finish_status: str = ""
    
    # Computed
    _position_change: int = 0
    
    def update_from_api(self, api_car):
        """Update from API data"""
        self.position = api_car.position
        self.laps_completed = api_car.laps_completed
        self.best_lap_time = api_car.best_lap_time
        self.last_lap_time = api_car.last_lap_time
        self.time_behind_leader = api_car.time_behind_leader
        self.time_behind_next = api_car.time_behind_next
        self.pit_stop_count = api_car.pit_stop_count
        self.is_pitting = api_car.pitting
        self.driver_name = api_car.driver_name
        self.vehicle_name = api_car.vehicle_name
        # api_car.car_class may be the RaceCar property (a CarClass enum) or a
        # plain string depending on the source; normalize to str for this
        # field so downstream string comparisons keep working (H12).
        car_class = getattr(api_car, 'car_class', None)
        if car_class is None:
            class_value = ""
        elif hasattr(car_class, 'value'):
            class_value = str(car_class.value)
        else:
            class_value = str(car_class)
        self.car_class = class_value
        self.car_number = api_car.dorsal
    
    def update_from_shared_memory(self, sm_data):
        """Update from Shared Memory data"""
        self.speed = sm_data.get('speed', 0)
        self.rpm = sm_data.get('rpm', 0)
        self.throttle = sm_data.get('throttle', 0)
        self.brake = sm_data.get('brake', 0)
        self.steer = sm_data.get('steer', 0)
        self.gear = sm_data.get('gear', 0)
        penalty = sm_data.get('penalty', 'NoPenalty')
        if isinstance(penalty, LMU_PenaltyTypes):
            self.current_penalty = penalty
        else:
            try:
                self.current_penalty = LMU_PenaltyTypes(penalty)
            except ValueError:
                # Accept the enum member name too (e.g. 'DRIVE_THROUGH').
                self.current_penalty = LMU_PenaltyTypes[penalty] if isinstance(penalty, str) and penalty in LMU_PenaltyTypes.__members__ else LMU_PenaltyTypes.NO_PENALTY
        self.cuts = sm_data.get('cuts', 0)
        self.fuel_liters = sm_data.get('fuel_liters', 0)
        self.fuel_percent = sm_data.get('fuel_percent', 0)
        self.battery_percent = sm_data.get('battery_percent', 0)
        self.battery_value = sm_data.get('battery_value', 0)
        self.max_battery = sm_data.get('max_battery', 0)
        
        # Tire compounds from telemetry
        if sm_data.get('front_tire_compound'):
            self.front_tire_compound = sm_data.get('front_tire_compound', '')
        if sm_data.get('rear_tire_compound'):
            self.rear_tire_compound = sm_data.get('rear_tire_compound', '')
    
    def get_penalty_description(self) -> str:
        """Get human-readable penalty description"""
        descriptions = {
            LMU_PenaltyTypes.NO_PENALTY: "Sin penalización",
            LMU_PenaltyTypes.DRIVE_THROUGH: "Drive Through",
            LMU_PenaltyTypes.STOP_AND_GO: "Stop & Go",
            LMU_PenaltyTypes.TIME_PENALTY: "Penalización de tiempo",
            LMU_PenaltyTypes.PENALTY_35: "35s penalty",
            LMU_PenaltyTypes.PENALTY_45: "45s penalty",
            LMU_PenaltyTypes.WARNING: "Advertencia",
            LMU_PenaltyTypes.SLOW_DOWN: "Slow Down"
        }
        return descriptions.get(self.current_penalty, str(self.current_penalty.value))
    
    @property
    def position_change(self) -> int:
        return self._position_change
    
    @position_change.setter
    def position_change(self, value: int):
        self._position_change = value