"""Scoring Data model"""
from dataclasses import dataclass, field
from typing import List


@dataclass
class ScoringData:
    session_time: float = 0.0
    vehicles: List['VehicleInfo'] = field(default_factory=list)


@dataclass
class VehicleInfo:
    id: int = 0
    driver_name: str = ""
    place: int = 0
    total_laps: int = 0
    best_lap_time: float = 0.0