"""Standings Entry model"""
from dataclasses import dataclass


@dataclass
class StandingsEntry:
    slot_id: int = 0
    driver_name: str = ""
    car_class: str = ""
    position: int = 0
    laps_completed: int = 0
    last_lap_time: float = 0.0
    best_lap_time: float = 0.0
    lap_distance: float = 0.0
    sector: str = ""
    pitting: bool = False
    penalties: int = 0
    vehicle_name: str = ""
    vehicle_filename: str = ""
    
    def normalize_class(self) -> str:
        """Normalize car class name"""
        upper = self.car_class.upper().strip() if self.car_class else ""
        class_map = {
            "HYPERCAR": "Hypercar",
            "HYPERC": "Hypercar",
            "HYPER": "Hypercar",
            "LMUHYPERCAR": "Hypercar",
            "LMP2": "LMP2",
            "LMP2_ELMS": "LMP2_ELMS",
            "ELMS": "LMP2_ELMS",
            "LMP2": "LMP2",
            "LMULMP2": "LMP2",
            "LMP3": "LMP3",
            "LMULMP3": "LMP3",
            "GTE": "GTE",
            "LMUGTE": "GTE",
            "GT3": "GT3",
            "GT3PRO": "GT3",
            "GT3PROAM": "GT3",
            "LMUGT3": "GT3"
        }
        return class_map.get(upper, self.car_class)