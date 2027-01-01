"""Incident engine data types (port of data/types.h).

Dataclass equivalents of the C++ structs used by the incident pipeline:
Vector3, Category, DriverStatus, IncidentType, SurfaceType, Severity,
DriverInfo, Incident, ReplayState, ReplayConfig, GameState.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import IntEnum
from typing import List, Optional


class Category(IntEnum):
    HYPERCAR = 0
    LMP2 = 1
    LMP3 = 2
    LMGT3 = 3
    LMGTE = 4
    UNKNOWN = 5
    IC = 6


class DriverStatus(IntEnum):
    RUNNING = 0
    PIT = 1
    DNF = 2
    DSQ = 3
    UNKNOWN = 4


class IncidentType(IntEnum):
    ACCIDENT = 0
    DNF = 1
    DSQ = 2
    PENALTY = 3
    PIT_STOP = 4
    FLAG = 5
    MECHANICAL = 6
    OFF_TRACK = 7
    IMPACT = 8
    SPIN = 9
    WHEEL_LOCK = 10
    LOSS_CONTROL = 11
    SLOW_CAR = 12
    YELLOW_FLAG = 13
    MULTI_CAR = 14
    DAMAGE = 15
    STOPPED = 16
    UNKNOWN = 17


class SurfaceType(IntEnum):
    DRY = 0
    WET = 1
    GRASS = 2
    DIRT = 3
    GRAVEL = 4
    RUMBLE_STRIP = 5
    SPECIAL = 6
    UNKNOWN = 255


class Severity(IntEnum):
    LIGHT = 0
    MODERATE = 1
    SEVERE = 2
    CRITICAL = 3


class CameraType(IntEnum):
    TV1 = 0
    TV2 = 1
    TV3 = 2
    HELICOPTER = 3
    TRACKSIDE = 4
    ONBOARD = 5
    BUMPER = 6
    SWINGMAN = 7
    PITSTOP = 8
    UNKNOWN = 9


class AutopilotMode(IntEnum):
    BALANCED = 0
    LEADER_ONLY = 1
    MAX_ACTION = 2
    WHOLE_GRID = 3
    CUSTOM = 4


class RacePhase(IntEnum):
    COUNTDOWN = 0
    START = 1
    MID_RACE = 2
    CLOSING_LAPS = 3
    FINISH = 4
    UNKNOWN = 5


@dataclass
class Vector3:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0

    def __sub__(self, other: "Vector3") -> "Vector3":
        return Vector3(self.x - other.x, self.y - other.y, self.z - other.z)


def length_sq(v: Vector3) -> float:
    return v.x * v.x + v.y * v.y + v.z * v.z


def length(v: Vector3) -> float:
    return math.sqrt(length_sq(v))


@dataclass
class WheelTelemetry:
    pressure: float = 0.0
    temperature: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    wear: float = 0.0


@dataclass
class DriverInfo:
    id: int = 0
    name: str = ""
    team: str = ""
    car_class: str = ""
    category: Category = Category.UNKNOWN
    position: int = 0
    position_class: int = 0
    last_lap_time: float = 0.0
    best_lap_time: float = 0.0
    lap_delta: float = 0.0
    speed: float = 0.0
    gap_leader: float = 0.0
    gap_next: float = 0.0
    laps_completed: int = 0
    status: DriverStatus = DriverStatus.UNKNOWN
    is_pitting: bool = False
    is_favorite: bool = False
    position_change: int = 0
    sector: int = 0
    lap_distance: float = 0.0
    pit_stops: int = 0

    # Extended SHM data
    fuel_liters: float = 0.0
    fuel_percent: float = 0.0
    fuel_capacity: float = 0.0
    front_tire_compound: str = ""
    rear_tire_compound: str = ""
    battery_percent: float = 0.0
    battery_soc: float = 0.0
    penalty_count: int = 0
    penalty_laps_left: int = 0
    penalty_type: str = ""
    cuts: float = 0.0
    cuts_points: int = 0
    track_limits_steps: int = 0
    lap_invalidated: bool = False
    flag: int = 0
    count_lap_flag: int = 0
    scheduled_stops: int = 0
    time_into_lap: float = 0.0
    estimated_lap_time: float = 0.0
    last_impact_magnitude: float = 0.0
    last_impact_et: float = 0.0
    has_impact: bool = False
    damage_max_impact: float = 0.0
    damage_accumulated_impact: float = 0.0
    rpm: float = 0.0
    gear: int = 0

    # Native telemetry for collision detection
    brake_input: float = 0.0
    throttle_input: float = 0.0
    steer_input: float = 0.0
    yaw_rate: float = 0.0
    g_force_long: float = 0.0
    g_force_lat: float = 0.0
    wheel_speed_fl: float = 0.0
    wheel_speed_fr: float = 0.0
    wheel_speed_rl: float = 0.0
    wheel_speed_rr: float = 0.0
    is_control_underway: bool = False

    # Official LMU Shared Memory (TelemInfoV01) extended data
    wheel_surface: List[SurfaceType] = field(
        default_factory=lambda: [SurfaceType.DRY] * 4)
    wheel_flat: List[bool] = field(default_factory=lambda: [False] * 4)
    wheel_detached: List[bool] = field(default_factory=lambda: [False] * 4)
    wheel_rotation: List[float] = field(default_factory=lambda: [0.0] * 4)
    wheel_brake_pressure: List[float] = field(default_factory=lambda: [0.0] * 4)
    wheel_long_patch_vel: List[float] = field(default_factory=lambda: [0.0] * 4)
    wheel_lat_patch_vel: List[float] = field(default_factory=lambda: [0.0] * 4)
    wheels: List[WheelTelemetry] = field(
        default_factory=lambda: [WheelTelemetry() for _ in range(4)])

    dent_severity: List[int] = field(default_factory=lambda: [0] * 8)
    has_detached_parts: bool = False
    last_impact_magnitude_official: float = 0.0
    last_impact_pos: Vector3 = field(default_factory=Vector3)
    world_pos: Vector3 = field(default_factory=Vector3)

    local_vel: Vector3 = field(default_factory=Vector3)
    local_accel: Vector3 = field(default_factory=Vector3)
    local_rot: Vector3 = field(default_factory=Vector3)
    local_rot_accel: Vector3 = field(default_factory=Vector3)
    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0

    under_yellow: bool = False
    speed_limiter_active: bool = False
    in_garage_stall: bool = False
    pit_state: int = 0
    control_type: int = 0
    is_pace_car: bool = False


@dataclass
class TelemetrySnapshot:
    brake_input: float = 0.0
    throttle_input: float = 0.0
    steer_input: float = 0.0
    speed: float = 0.0
    yaw_rate: float = 0.0
    g_force_long: float = 0.0
    g_force_lat: float = 0.0
    wheel_speed_fl: float = 0.0
    wheel_speed_fr: float = 0.0
    wheel_speed_rl: float = 0.0
    wheel_speed_rr: float = 0.0


@dataclass
class Incident:
    id: int = 0
    type: IncidentType = IncidentType.UNKNOWN
    severity: Severity = Severity.LIGHT
    driver_id: int = -1
    game_time: float = 0.0
    description: str = ""
    location: str = ""
    magnitude: float = 0.0
    active: bool = True
    involved_drivers: List[int] = field(default_factory=list)
    telemetry_snapshot: TelemetrySnapshot = field(default_factory=TelemetrySnapshot)
    impact_vector: Vector3 = field(default_factory=Vector3)

    # Incident Score Engine v2
    score: float = 0.0
    replay_priority: float = 0.0
    world_pos: Vector3 = field(default_factory=Vector3)

    # Primary-event pipeline: `type` is the single primary category; secondary
    # events that accompanied it are listed here and never replace it.
    modifiers: List[IncidentType] = field(default_factory=list)

    # Broadcast / headless-replay hints (set by consumers, ignored by the engine)
    driver_name: str = ""
    offset_seconds: float = 0.0
    replay_generation: Optional[int] = None
    # Native contact evidence is not a classified accident or replay target.
    native_unverified: bool = False
    native_group: tuple = ()
    native_last_et: float = 0.0
    native_confirmed: bool = False
    native_first_et: float = 0.0
    native_promoted: bool = False
    native_evaluation: str = "pending"
    participants: tuple = ()  # immutable Car snapshots, primary first

    @property
    def type_str(self) -> str:
        return self.type.name


class ReplayState(IntEnum):
    IDLE = 0
    ENTERING_REPLAY = 1
    SEEKING = 2
    FOCUSING = 3
    FOCUSING_CAMERA = 4
    PLAYING = 5
    RETURNING_TO_LIVE = 6
    COOLDOWN = 7


@dataclass
class ReplayConfig:
    enabled: bool = True
    auto_replay_enabled: bool = True
    show_accident_light: bool = True
    show_accident_medium: bool = True
    show_accident_strong: bool = True
    show_accident_very_strong: bool = True
    cooldown_seconds: float = 12.0
    delay_seconds: float = 1.0
    duration_seconds: float = 10.0
    offset_seconds: float = 5.0
    max_queue_size: int = 5
    max_replay_depth: float = 3600.0
    adaptive_timing: bool = True


def accident_shown(cfg: ReplayConfig, severity: Severity) -> bool:
    if severity == Severity.LIGHT:
        return cfg.show_accident_light
    if severity == Severity.MODERATE:
        return cfg.show_accident_medium
    if severity == Severity.SEVERE:
        return cfg.show_accident_strong
    if severity == Severity.CRITICAL:
        return cfg.show_accident_very_strong
    return True


@dataclass
class GameState:
    drivers: List[DriverInfo] = field(default_factory=list)
    new_incidents: List[Incident] = field(default_factory=list)
    game_time: float = 0.0
    session_time_remaining: float = 0.0
    session_laps: int = 0
    game_phase: int = 0
    track_name: str = ""
    session: str = ""
    weather: str = ""
    is_yellow_flag: bool = False
    is_full_course_yellow: bool = False
    is_safety_car: bool = False
    is_raining: bool = False
    ambient_temp: float = 0.0
    track_temp: float = 0.0
    race_phase: RacePhase = RacePhase.UNKNOWN

    # Driver ids whose slot occupant identity changed since the last frame.
    # Consumers holding per-driver state MUST clear the state of these ids.
    slot_resets: List[int] = field(default_factory=list)
