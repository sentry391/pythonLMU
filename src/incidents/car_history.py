"""Per-driver history (port of broadcast/CarHistory.h)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from incidents.models import DriverStatus


@dataclass
class Snapshot:
    game_time: float = 0.0
    speed: float = 0.0
    position: int = 0
    gap_leader: float = 0.0


@dataclass
class CarHistory:
    last_position: int = 0
    last_gap_leader: float = 0.0
    last_gap_next: float = 0.0
    last_speed: float = 0.0
    last_laps: int = 0
    last_incident_time: float = -999.0
    last_track_pos: float = 0.0
    sudden_stop_since: float | None = None
    peak_speed: float = 0.0
    peak_speed_time: float = 0.0
    stopped_time: float = 0.0
    stopped_timer_start: float = 0.0
    frozen_track_pos: float = 0.0
    frozen_time: float = 0.0
    last_status: DriverStatus = DriverStatus.UNKNOWN
    last_penalty_count: int = 0
    last_penalty_type: str = ""
    last_is_full_course_yellow: bool = False
    last_is_yellow_flag: bool = False
    last_is_safety_car: bool = False
    reported_stopped: bool = False
    snapshots: List[Snapshot] = field(default_factory=list)


def scan_history_for_earliest(snapshots: List[Snapshot], threshold: float, type_: int) -> float:
    """Scan a car's snapshot history for the earliest time the given metric
    crossed `threshold`.

    type_: 0 = position gain, 1 = gap-to-leader gain, 2 = speed drop.
    Returns -1.0 when no crossing is found.
    """
    if len(snapshots) < 2:
        return -1.0
    for i in range(len(snapshots) - 1):
        prev = snapshots[i]
        next_ = snapshots[i + 1]
        if type_ == 0:
            value = float(next_.position - prev.position)
        elif type_ == 1:
            value = next_.gap_leader - prev.gap_leader
        elif type_ == 2:
            value = prev.speed - next_.speed
        else:
            value = 0.0
        if value >= threshold:
            return prev.game_time
    return -1.0
