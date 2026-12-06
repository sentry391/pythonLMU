"""Race Car model"""
from dataclasses import dataclass, field
from typing import Optional, Any, Protocol
from enum import Enum

from models.base_mixins import (
    FormattedTimesMixin, GapMixin, PitStateMixin, StatusMixin,
    TireInfoMixin, BatteryMixin, ClassInfoMixin,
)
from models.class_mapper import ClassMapper


class RaceCarProtocol(Protocol):
    """Protocol defining the required interface for RaceCar objects."""
    slot_id: int
    driver_name: str
    car_class_raw: str
    position: int
    laps_completed: int
    last_lap_time: float
    best_lap_time: float
    lap_distance: float
    pitting: bool
    time_behind_leader: float
    time_behind_next: float
    lap_delta: float
    position_change: int
    finish_status: str
    speed: float
    sector: str

    def safe_get(self, attr: str, default: Any = None) -> Any: ...


class CarClass(Enum):
    HYPERCAR = "Hypercar"
    LMP2_ELMS = "LMP2_ELMS"
    LMP2 = "LMP2"
    LMP3 = "LMP3"
    GTE = "GTE"
    GT3 = "GT3"
    PACE_CAR = "PaceCar"
    UNKNOWN = "Unknown"


class PitState(Enum):
    NONE = "None"
    PITTING = "Pitting"
    ENTERING = "Entering"
    IN_PIT = "InPit"
    EXITING = "Exiting"
    STOPPED = "Stopped"


class ElectricMotorState(Enum):
    NA = "N/A"
    INACTIVE = "Inactive"
    IMPULSION = "Impulsion"
    REGENERATION = "Regeneration"


@dataclass
class CarVelocity:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    velocity: float = 0.0

    @property
    def speed_kmh(self) -> float:
        return self.velocity * 3.6


@dataclass
class CarPosition:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


@dataclass
class AttackMode:
    total_count: int = 0
    remaining_count: int = 0
    time_remaining: float = 0.0


@dataclass
class RaceCar(FormattedTimesMixin, GapMixin, PitStateMixin, StatusMixin,
              TireInfoMixin, BatteryMixin, ClassInfoMixin):
    """Race car data with computed properties via mixins."""

    slot_id: int = 0
    driver_name: str = ""
    car_class_raw: str = ""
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
    team_name: str = ""
    pit_stop_count: int = 0
    stint_laps: int = 0
    speed: float = 0.0
    time_behind_leader: float = 0.0
    time_behind_next: float = 0.0
    lap_delta: float = 0.0
    position_change: int = 0
    finish_status: str = ""
    fuel_fraction: float = 0.0
    tire_compound_front: str = ""
    tire_compound_rear: str = ""

    # Additional API fields
    steam_id: int = 0
    car_number: str = ""
    has_focus: bool = False
    in_control: int = 0
    pit_status: str = ""
    in_garage_stall: bool = False
    laps_behind_next: int = 0
    laps_behind_leader: int = 0
    lap_start_et: float = 0.0
    estimated_lap_time: float = 0.0
    pit_group: str = ""
    flag: str = ""
    under_yellow: bool = False
    count_lap_flag: str = ""
    server_scored: bool = False
    game_phase: str = ""
    qualification: int = 0
    time_into_lap: float = 0.0
    car_id: str = ""
    headlights: bool = False
    drs_active: bool = False
    full_team_name: str = ""
    
    # Additional REST API fields
    is_player: bool = False
    pit_state_api: str = ""
    path_lateral: float = 0.0
    track_edge: float = 0.0
    upgrade_pack: str = ""
    ve_fraction: float = 0.0
    ve_available: bool = False
    pit_lap_distance: float = 0.0
    best_lap_sector_time_1: float = 0.0
    best_lap_sector_time_2: float = 0.0
    current_sector_1: float = 0.0
    current_sector_2: float = 0.0

    car_velocity: Optional[CarVelocity] = None
    car_position: Optional[CarPosition] = None
    attack_mode: Optional[AttackMode] = None

    battery_percent: float = 0.0
    battery_value: float = 0.0
    max_battery: float = 0.0

    electric_motor_state: int = 0
    electric_motor_torque: float = 0.0
    electric_motor_rpm: float = 0.0

    tire_temp_front: float = 0.0
    tire_temp_rear: float = 0.0
    tire_pressure_front: float = 0.0
    tire_pressure_rear: float = 0.0
    tire_wear_front: float = 0.0
    tire_wear_rear: float = 0.0

    best_sector_time_1: float = 0.0
    best_sector_time_2: float = 0.0
    last_sector_time_1: float = 0.0
    last_sector_time_2: float = 0.0
    current_sector_time_1: float = 0.0
    current_sector_time_2: float = 0.0

    cuts: int = 0
    cuts_points: int = 0
    position_in_class: int = 0
    nationality: str = ""

    # Additional API fields - pits and stint
    total_pit_stops: int = 0
    last_pit_stop_time: float = 0.0
    pit_stop_time: float = 0.0
    exit_pit_location: str = ""
    stint_time_remaining: float = 0.0
    forced_pit_stop: bool = False

    # Driver status
    driver_status: str = ""
    suspended: bool = False
    disconnected: bool = False

    # Start position
    start_position: int = 0

    # Penalties and warnings
    code_penalty: int = 0
    warnings: int = 0

    # Hybrid/ERS system
    boost_active: bool = False
    boost_amount: float = 0.0
    hybrid_system_state: str = ""

    # Additional tyre info
    current_tyre_set: int = 0
    actual_tyre_compound: str = ""

    # Additional API fields from real LMU API
    car_acceleration_x: float = 0.0
    car_acceleration_y: float = 0.0
    car_acceleration_z: float = 0.0
    car_acceleration_velocity: float = 0.0
    laps_behind_class_leader: int = 0
    time_behind_class_leader: float = 0.0
    is_focused: bool = False

    _car_class: CarClass = field(init=False, default=CarClass.UNKNOWN)
    _pit_state: PitState = field(init=False, default=PitState.NONE)

    def __post_init__(self):
        self._car_class = self._normalize_class(self.car_class_raw)
        self._pit_state = self._determine_pit_state()
        self._validate()

    def _validate(self):
        """Validate field ranges."""
        if self.slot_id < 0:
            self.slot_id = 0
        if self.position < 0:
            self.position = 0
        if self.laps_completed < 0:
            self.laps_completed = 0
        if self.best_lap_time < 0:
            self.best_lap_time = 0.0
        if self.last_lap_time < 0:
            self.last_lap_time = 0.0
        if self.time_behind_leader < 0:
            self.time_behind_leader = 0.0
        if self.time_behind_next < 0:
            self.time_behind_next = 0.0
        if self.speed < 0:
            self.speed = 0.0
        if self.fuel_fraction < 0:
            self.fuel_fraction = 0.0
        if self.fuel_fraction > 1.0:
            self.fuel_fraction = 1.0
        if self.lap_distance < 0:
            self.lap_distance = 0.0
        if self.penalties < 0:
            self.penalties = 0
        if self.cuts < 0:
            self.cuts = 0

    @staticmethod
    def _normalize_class(car_class: str) -> CarClass:
        canonical = ClassMapper.normalize(car_class)
        mapping = {
            "Hypercar": CarClass.HYPERCAR,
            "LMP2_ELMS": CarClass.LMP2_ELMS,
            "LMP2": CarClass.LMP2,
            "LMP3": CarClass.LMP3,
            "GTE": CarClass.GTE,
            "GT3": CarClass.GT3,
            "PaceCar": CarClass.PACE_CAR,
        }
        return mapping.get(canonical, CarClass.UNKNOWN)

    def _determine_pit_state(self) -> PitState:
        if self.pitting:
            return PitState.PITTING
        return PitState.NONE

    def safe_get(self, attr: str, default: Any = None) -> Any:
        value = getattr(self, attr, default)
        return default if value is None else value

    @property
    def car_class(self) -> CarClass:
        return self._car_class

    @property
    def pit_state(self) -> PitState:
        return self._pit_state

    @property
    def is_pitting(self) -> bool:
        if self.pitting:
            return True
        sector_val = self.sector
        if sector_val is None:
            return False
        if hasattr(sector_val, 'upper'):
            sector = sector_val.upper()
        else:
            sector = str(sector_val).upper()
        return "PIT" in sector or "PITS" in sector

    @property
    def is_in_garage(self) -> bool:
        return self.finish_status in ("DNF", "DNS", "RETIRED") or self.lap_distance <= 0

    @property
    def is_out_of_race(self) -> bool:
        status = (self.finish_status or "").lower()
        return any(s in status for s in [
            "dnf", "dns", "retired", "accident", "disqualified", "dq",
            "engine", "gearbox", "mechanical", "collision", "excluded",
        ])

    @property
    def is_still_racing(self) -> bool:
        return not self.is_in_garage and not self.is_out_of_race and self.lap_distance > 0

    @property
    def is_problematic(self) -> bool:
        return not self.is_on_track

    @property
    def dorsal(self) -> str:
        import re
        if self.vehicle_name:
            match = re.search(r'#(\d+)', self.vehicle_name)
            if match:
                return match.group(1)
        if self.vehicle_filename:
            parts = self.vehicle_filename.split('_')
            if parts and parts[0].isdigit():
                return parts[0]
        return str(self.slot_id)

    @property
    def car_class_order(self) -> int:
        return ClassMapper.get_order(self.car_class_raw)

    @property
    def gap_to_leader_formatted(self) -> str:
        if self.position == 1:
            return "Leader"
        if self.time_behind_leader <= 0:
            return "-"
        if self.time_behind_leader < 60:
            return f"+{self.time_behind_leader:.1f}s"
        minutes = int(self.time_behind_leader // 60)
        seconds = self.time_behind_leader % 60
        return f"+{minutes}:{seconds:04.1f}"

    @property
    def gap_to_next_formatted(self) -> str:
        if self.time_behind_next <= 0:
            return "-"
        if self.time_behind_next < 60:
            return f"+{self.time_behind_next:.1f}s"
        minutes = int(self.time_behind_next // 60)
        seconds = self.time_behind_next % 60
        return f"+{minutes}:{seconds:04.1f}"

    @property
    def position_change_formatted(self) -> str:
        if self.position_change == 0:
            return "="
        return f"+{self.position_change}" if self.position_change > 0 else str(self.position_change)

    @property
    def fuel_capacity_liters(self) -> float:
        return ClassMapper.get_fuel_capacity(self.car_class_raw)

    @property
    def is_on_track(self) -> bool:
        return (not self.in_garage_stall and not self.is_pitting_general
                and self.is_still_racing)

    @property
    def is_in_pit(self) -> bool:
        return self.is_pitting

    @property
    def PositionInClass(self) -> int:
        return self.position_in_class

    @property
    def BestLapFormatted(self) -> str:
        return self.best_lap_time_formatted

    @property
    def cuts_formatted(self) -> str:
        return f"{self.cuts}" if self.cuts > 0 else ""

    @property
    def has_cuts(self) -> bool:
        return self.cuts > 0

    @property
    def consistency_value(self) -> float:
        if self.best_lap_time <= 0 or self.last_lap_time <= 0:
            return 0.0
        return ((self.last_lap_time - self.best_lap_time) / self.best_lap_time) * 100

    @property
    def consistency_formatted(self) -> str:
        pct = self.consistency_value
        if pct < 0.5:
            return f"🟢 {pct:.1f}%"
        if pct < 1.5:
            return f"🟡 {pct:.1f}%"
        if pct < 3.0:
            return f"🟠 {pct:.1f}%"
        return f"🔴 {pct:.1f}%"

    @property
    def estimated_laps_formatted(self) -> str:
        if self.fuel_fraction <= 0 or self.best_lap_time <= 0:
            return "--"
        capacity = self.fuel_capacity_liters
        estimated = (self.fuel_fraction * capacity) / 3.5
        if estimated < 3:
            return f"🔴 {estimated:.1f}"
        if estimated < 6:
            return f"🟡 {estimated:.1f}"
        return f"🟢 {estimated:.1f}"

    @property
    def status_formatted(self) -> str:
        if not self.is_still_racing:
            status = (self.finish_status or "").lower()
            mapping = {
                "finished": "[END]", "fstat_finished": "[END]",
                "dnf": "DNF", "fstat_dnf": "DNF",
                "disqualified": "DQ", "dq": "DQ", "fstat_dq": "DQ",
                "accident": "ACC", "fstat_accident": "ACC",
            }
            return mapping.get(status, self.finish_status)
        if self.is_entering_pit_lane:
            return "→PIT"
        if self.is_in_pit_box:
            return "[BOX]PIT"
        if self.is_exiting_pit_lane:
            return "PIT→"
        if self.is_pitting_general:
            return "[BOX] PIT"
        if self.in_garage_stall:
            return "Garaje"
        return "✓"


DEFAULT_VALUES: dict = {
    'slot_id': 0, 'driver_name': '', 'car_class_raw': '',
    'position': 0, 'laps_completed': 0, 'last_lap_time': 0.0,
    'best_lap_time': 0.0, 'lap_distance': 0.0, 'pitting': False,
    'time_behind_leader': 0.0, 'time_behind_next': 0.0,
    'lap_delta': 0.0, 'position_change': 0, 'finish_status': '',
    'speed': 0.0, 'sector': '',
}


class RaceCarAdapter:
    """Adapter for objects that don't conform to RaceCarProtocol."""

    def __init__(self, data: dict):
        self._data = data

    def safe_get(self, attr: str, default: Any = None) -> Any:
        if attr in DEFAULT_VALUES and default is None:
            default = DEFAULT_VALUES[attr]
        if isinstance(self._data, dict):
            value = self._data.get(attr, default)
        else:
            value = getattr(self._data, attr, default)
        return default if value is None else value

    @property
    def slot_id(self) -> int:
        return self.safe_get('slot_id', 0)

    @property
    def driver_name(self) -> str:
        return self.safe_get('driver_name', '')

    @property
    def car_class_raw(self) -> str:
        return self.safe_get('car_class_raw', '')

    @property
    def position(self) -> int:
        return self.safe_get('position', 0)

    @property
    def laps_completed(self) -> int:
        return self.safe_get('laps_completed', 0)

    @property
    def last_lap_time(self) -> float:
        return self.safe_get('last_lap_time', 0.0)

    @property
    def best_lap_time(self) -> float:
        return self.safe_get('best_lap_time', 0.0)

    @property
    def lap_distance(self) -> float:
        return self.safe_get('lap_distance', 0.0)

    @property
    def pitting(self) -> bool:
        return self.safe_get('pitting', False)

    @property
    def time_behind_leader(self) -> float:
        return self.safe_get('time_behind_leader', 0.0)

    @property
    def time_behind_next(self) -> float:
        return self.safe_get('time_behind_next', 0.0)

    @property
    def lap_delta(self) -> float:
        return self.safe_get('lap_delta', 0.0)

    @property
    def position_change(self) -> int:
        return self.safe_get('position_change', 0)

    @property
    def finish_status(self) -> str:
        return self.safe_get('finish_status', '')

    @property
    def speed(self) -> float:
        return self.safe_get('speed', 0.0)

    @property
    def sector(self) -> str:
        return self.safe_get('sector', '')

    @property
    def car_class(self) -> str:
        return ClassMapper.normalize(self.car_class_raw)

    @property
    def is_pitting(self) -> bool:
        if self.pitting:
            return True
        sector = self.sector.upper() if self.sector else ""
        return "PIT" in sector or "PITS" in sector

    @property
    def is_problematic(self) -> bool:
        status = (self.finish_status or "").lower()
        is_out = any(s in status for s in ["dnf", "dns", "retired", "accident", "disqualified"])
        return is_out or self.is_pitting or self.lap_distance <= 0


def adapt_to_race_car(data: Any) -> RaceCar:
    """Adapt any compatible object to RaceCar."""
    if isinstance(data, RaceCar):
        return data
    if isinstance(data, dict):
        return RaceCar(
            slot_id=data.get('slot_id', 0),
            driver_name=data.get('driver_name', ''),
            car_class_raw=data.get('car_class_raw', ''),
            position=data.get('position', 0),
            laps_completed=data.get('laps_completed', 0),
            last_lap_time=data.get('last_lap_time', 0.0),
            best_lap_time=data.get('best_lap_time', 0.0),
            lap_distance=data.get('lap_distance', 0.0),
            pitting=data.get('pitting', False),
            time_behind_leader=data.get('time_behind_leader', 0.0),
            time_behind_next=data.get('time_behind_next', 0.0),
            lap_delta=data.get('lap_delta', 0.0),
            position_change=data.get('position_change', 0),
            finish_status=data.get('finish_status', ''),
            speed=data.get('speed', 0.0),
            sector=data.get('sector', ''),
        )
    if hasattr(data, 'safe_get'):
        return data
    return RaceCarAdapter(data)
