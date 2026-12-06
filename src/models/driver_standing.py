"""Driver Standing model"""
from dataclasses import dataclass, field
from typing import Optional

from .race_car import RaceCar, CarClass, CarVelocity, CarPosition, AttackMode
from .base_mixins import (
    FormattedTimesMixin, GapMixin, PitStateMixin, StatusMixin,
    TireInfoMixin, BatteryMixin, ClassInfoMixin,
)
from .class_mapper import ClassMapper


@dataclass
class DriverStanding(FormattedTimesMixin, GapMixin, PitStateMixin, StatusMixin,
                     TireInfoMixin, BatteryMixin, ClassInfoMixin):
    """Driver standing data with computed properties via mixins."""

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
    team_name: str = ""
    pit_stop_count: int = 0
    stint_laps: int = 0
    speed: float = 0.0
    tire_compound_name_front: str = ""
    tire_compound_name_rear: str = ""
    fuel_fraction: float = 0.0
    fuel_available: bool = False
    battery_available: bool = False
    time_behind_leader: float = 0.0
    time_behind_next: float = 0.0
    lap_delta: float = 0.0
    position_change: int = 0
    finish_status: str = ""
    position_in_class: int = 0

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
    track_edge: float = 0.0
    path_lateral: float = 0.0
    car_acceleration_x: float = 0.0
    car_acceleration_y: float = 0.0
    car_acceleration_z: float = 0.0
    car_acceleration_velocity: float = 0.0
    pit_lap_distance: float = 0.0
    ve_fraction: float = 0.0
    ve_available: bool = False
    upgrade_pack: str = ""
    laps_behind_class_leader: int = 0
    time_behind_class_leader: float = 0.0
    finish_status: str = ""
    is_focused: bool = False
    is_player: bool = False

    _car_class_order: int = field(init=False, default=0)
    _dorsal: str = field(init=False, default="")

    def __post_init__(self):
        self._car_class_order = ClassMapper.get_order(self.car_class)
        self._dorsal = self._extract_dorsal()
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

    def _extract_dorsal(self) -> str:
        import re
        explicit = str(self.car_number if self.car_number is not None else "").strip().lstrip("#")
        if explicit.isdigit() and len(explicit) <= 3:
            return explicit
        for name in (self.vehicle_name, self.vehicle_filename, self.team_name):
            match = re.search(r"#\s*(\d{1,3})(?!\d)", name or "")
            if match:
                return match.group(1)
        return "—"

    @property
    def car_class_order(self) -> int:
        return self._car_class_order
    
    @property
    def class_color(self) -> str:
        """Get hex color for this driver's class."""
        return ClassMapper.get_color(self.car_class)
    
    @property
    def display_car_number(self) -> str:
        return self._dorsal

    @property
    def time_behind_leader_formatted(self) -> str:
        if self.position == 1:
            return "Leader"
        if self.laps_behind_leader > 0:
            return f"+{self.laps_behind_leader}L"
        if self.time_behind_leader <= 0:
            return "-"
        if self.time_behind_leader < 60:
            return f"+{self.time_behind_leader:.1f}"
        minutes = int(self.time_behind_leader // 60)
        seconds = self.time_behind_leader % 60
        return f"+{minutes}:{seconds:04.1f}"

    @property
    def time_behind_next_formatted(self) -> str:
        if self.laps_behind_next > 0:
            return f"+{self.laps_behind_next}L"
        if self.time_behind_next <= 0:
            return "-"
        if self.time_behind_next < 60:
            return f"+{self.time_behind_next:.1f}"
        minutes = int(self.time_behind_next // 60)
        seconds = self.time_behind_next % 60
        return f"+{minutes}:{seconds:04.1f}"

    @property
    def position_change_formatted(self) -> str:
        if self.position_change == 0:
            return "="
        return f"+{self.position_change}" if self.position_change > 0 else str(self.position_change)

    @property
    def pit_state(self) -> str:
        return self.pit_status if self.pit_status else ("PIT" if self.pitting else "")

    @property
    def battle_indicator(self) -> str:
        if 0 < self.time_behind_next < 2.0:
            return "BATTLE"
        return ""

    @property
    def is_on_track(self) -> bool:
        """Returns True if car is actively on track (not in garage, boxes, or pit lane)."""
        if not self.is_still_racing:
            return False
        if self.lap_distance <= 0:
            return False
        if self.is_in_pit:
            return False
        return True
    
    @property
    def is_problematic(self) -> bool:
        return not self.is_on_track
    
    @property
    def PositionInClass(self) -> int:
        return self.position_in_class

    @property
    def BestLapFormatted(self) -> str:
        return self.best_lap_time_formatted

    @property
    def is_still_racing(self) -> bool:
        status = (self.finish_status or "").lower()
        return status not in ("dnf", "dns", "retired", "accident", "disqualified", "dq")

    @property
    def cuts_formatted(self) -> str:
        return f"{self.cuts}" if self.cuts > 0 else ""

    @property
    def has_cuts(self) -> bool:
        return self.cuts > 0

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
        if self.pitting:
            return "[BOX] PIT"
        if self.in_garage_stall:
            return "Garaje"
        return "✓"

    @classmethod
    def from_race_car(cls, car: RaceCar, position_in_class: int = 0) -> 'DriverStanding':
        return cls(
            slot_id=car.slot_id,
            driver_name=car.driver_name,
            car_class=car.car_class.value if car.car_class else car.car_class_raw,
            position=car.position,
            laps_completed=car.laps_completed,
            last_lap_time=car.last_lap_time,
            best_lap_time=car.best_lap_time,
            lap_distance=car.lap_distance,
            sector=car.sector,
            pitting=car.pitting,
            penalties=car.penalties,
            vehicle_name=car.vehicle_name,
            vehicle_filename=car.vehicle_filename,
            team_name=car.team_name,
            pit_stop_count=car.pit_stop_count,
            stint_laps=car.stint_laps,
            speed=car.speed,
            tire_compound_name_front=car.tire_compound_front,
            tire_compound_name_rear=car.tire_compound_rear,
            fuel_fraction=car.fuel_fraction,
            time_behind_leader=car.time_behind_leader,
            time_behind_next=car.time_behind_next,
            lap_delta=car.lap_delta,
            position_change=car.position_change,
            finish_status=car.finish_status,
            position_in_class=position_in_class,
            car_number=car.car_number,
            fuel_available=car.fuel_fraction > 0,
            ve_fraction=car.ve_fraction,
            ve_available=car.ve_available,
            battery_percent=car.battery_percent,
            battery_available=car.battery_percent > 0,
            laps_behind_leader=car.laps_behind_leader,
            laps_behind_next=car.laps_behind_next,
        )

    def to_race_car(self) -> RaceCar:
        return RaceCar(
            slot_id=self.slot_id,
            driver_name=self.driver_name,
            car_class_raw=self.car_class,
            position=self.position,
            laps_completed=self.laps_completed,
            last_lap_time=self.last_lap_time,
            best_lap_time=self.best_lap_time,
            lap_distance=self.lap_distance,
            sector=self.sector,
            pitting=self.pitting,
            penalties=self.penalties,
            vehicle_name=self.vehicle_name,
            vehicle_filename=self.vehicle_filename,
            team_name=self.team_name,
            pit_stop_count=self.pit_stop_count,
            stint_laps=self.stint_laps,
            speed=self.speed,
            time_behind_leader=self.time_behind_leader,
            time_behind_next=self.time_behind_next,
            lap_delta=self.lap_delta,
            position_change=self.position_change,
            finish_status=self.finish_status,
            fuel_fraction=self.fuel_fraction,
            steam_id=self.steam_id,
            car_number=self.car_number,
            has_focus=self.has_focus,
            in_control=self.in_control,
            pit_status=self.pit_status,
            in_garage_stall=self.in_garage_stall,
            laps_behind_next=self.laps_behind_next,
            laps_behind_leader=self.laps_behind_leader,
            lap_start_et=self.lap_start_et,
            estimated_lap_time=self.estimated_lap_time,
            pit_group=self.pit_group,
            flag=self.flag,
            under_yellow=self.under_yellow,
            count_lap_flag=self.count_lap_flag,
            server_scored=self.server_scored,
            game_phase=self.game_phase,
            qualification=self.qualification,
            time_into_lap=self.time_into_lap,
            car_id=self.car_id,
            headlights=self.headlights,
            drs_active=self.drs_active,
            full_team_name=self.full_team_name,
            car_velocity=self.car_velocity,
            car_position=self.car_position,
            attack_mode=self.attack_mode,
            is_player=self.is_player,
            tire_compound_front=self.tire_compound_name_front,
            tire_compound_rear=self.tire_compound_name_rear,
            battery_percent=self.battery_percent,
            battery_value=self.battery_value,
            max_battery=self.max_battery,
            electric_motor_state=self.electric_motor_state,
            electric_motor_torque=self.electric_motor_torque,
            electric_motor_rpm=self.electric_motor_rpm,
            tire_temp_front=self.tire_temp_front,
            tire_temp_rear=self.tire_temp_rear,
            tire_pressure_front=self.tire_pressure_front,
            tire_pressure_rear=self.tire_pressure_rear,
            tire_wear_front=self.tire_wear_front,
            tire_wear_rear=self.tire_wear_rear,
            best_sector_time_1=self.best_sector_time_1,
            best_sector_time_2=self.best_sector_time_2,
            last_sector_time_1=self.last_sector_time_1,
            last_sector_time_2=self.last_sector_time_2,
            current_sector_time_1=self.current_sector_time_1,
            current_sector_time_2=self.current_sector_time_2,
            cuts=self.cuts,
            cuts_points=self.cuts_points,
            position_in_class=self.position_in_class,
            nationality=self.nationality,
            total_pit_stops=self.total_pit_stops,
            last_pit_stop_time=self.last_pit_stop_time,
            pit_stop_time=self.pit_stop_time,
            exit_pit_location=self.exit_pit_location,
            stint_time_remaining=self.stint_time_remaining,
            forced_pit_stop=self.forced_pit_stop,
            driver_status=self.driver_status,
            suspended=self.suspended,
            disconnected=self.disconnected,
            start_position=self.start_position,
            code_penalty=self.code_penalty,
            warnings=self.warnings,
            boost_active=self.boost_active,
            boost_amount=self.boost_amount,
            hybrid_system_state=self.hybrid_system_state,
            current_tyre_set=self.current_tyre_set,
            actual_tyre_compound=self.actual_tyre_compound,
            track_edge=self.track_edge,
            path_lateral=self.path_lateral,
            car_acceleration_x=self.car_acceleration_x,
            car_acceleration_y=self.car_acceleration_y,
            car_acceleration_z=self.car_acceleration_z,
            car_acceleration_velocity=self.car_acceleration_velocity,
            pit_lap_distance=self.pit_lap_distance,
            ve_fraction=self.ve_fraction,
            ve_available=self.ve_available,
            upgrade_pack=self.upgrade_pack,
            laps_behind_class_leader=self.laps_behind_class_leader,
            time_behind_class_leader=self.time_behind_class_leader,
            is_focused=self.is_focused,
        )
