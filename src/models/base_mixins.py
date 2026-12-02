"""
Base mixins for LMU Broadcasting models.

Provides shared computed properties for RaceCar, DriverStanding, and similar classes.
"""

from typing import Optional


class FormattedTimesMixin:
    """Mixin providing formatted time/speed properties."""
    
    # --- Required attributes (must be defined by subclass) ---
    # best_lap_time: float
    # last_lap_time: float
    # speed: float
    # best_sector_time_1: float
    # best_sector_time_2: float
    # last_sector_time_1: float
    # last_sector_time_2: float
    
    @property
    def best_lap_time_formatted(self) -> str:
        if self.best_lap_time <= 0:
            return "-:--.---"
        mins = int(self.best_lap_time // 60)
        secs = self.best_lap_time % 60
        return f"{mins}:{secs:06.3f}"
    
    @property
    def last_lap_time_formatted(self) -> str:
        if self.last_lap_time <= 0:
            return "-:--.---"
        mins = int(self.last_lap_time // 60)
        secs = self.last_lap_time % 60
        return f"{mins}:{secs:06.3f}"
    
    @property
    def speed_formatted(self) -> str:
        speed = self.speed
        return f"{speed:.0f}" if speed > 0 else "---"
    
    @property
    def speed_kmh(self) -> float:
        if hasattr(self, 'car_velocity') and self.car_velocity:
            return self.car_velocity.velocity * 3.6
        return self.speed * 3.6 if self.speed else 0.0
    
    @property
    def speed_kmh_formatted(self) -> str:
        speed = self.speed_kmh
        return f"{speed:.0f}" if speed > 0 else "---"
    
    # Sector times
    @property
    def best_lap_s1_formatted(self) -> str:
        return f"{self.best_sector_time_1:.3f}" if self.best_sector_time_1 > 0 else "-.---"
    
    @property
    def best_lap_s2_formatted(self) -> str:
        # Sector times are cumulative (S1, S1+S2); match last_lap_s2_formatted
        # and show the split, not the cumulative value.
        if self.best_sector_time_1 > 0 and self.best_sector_time_2 > self.best_sector_time_1:
            s2 = self.best_sector_time_2 - self.best_sector_time_1
        else:
            s2 = self.best_sector_time_2 if self.best_sector_time_2 > 0 else 0.0
        return f"{s2:.3f}" if s2 > 0 else "-.---"
    
    @property
    def best_lap_s3_formatted(self) -> str:
        if self.best_sector_time_2 > 0 and self.best_lap_time > self.best_sector_time_2:
            s3 = self.best_lap_time - self.best_sector_time_2
        else:
            # Without S2 there is no way to isolate S3; returning
            # total - S1 would double-count S1 (wrong result).
            return "-.---"
        return f"{s3:.3f}" if s3 > 0 else "-.---"
    
    @property
    def last_lap_s1_formatted(self) -> str:
        return f"{self.last_sector_time_1:.3f}" if self.last_sector_time_1 > 0 else "-.---"
    
    @property
    def last_lap_s2_formatted(self) -> str:
        delta = self.last_sector_time_2 - self.last_sector_time_1
        return f"{delta:.3f}" if delta > 0 else "-.---"
    
    @property
    def last_lap_s3_formatted(self) -> str:
        delta = self.last_lap_time - self.last_sector_time_2
        return f"{delta:.3f}" if delta > 0 else "-.---"
    
    # Delta
    @property
    def lap_delta_calc(self) -> float:
        if self.last_lap_time > 0 and self.best_lap_time > 0:
            return self.last_lap_time - self.best_lap_time
        return 0.0
    
    @property
    def lap_delta_formatted(self) -> str:
        delta = self.lap_delta_calc
        if abs(delta) < 0.001:
            return "0.000"
        return f"{'+' if delta > 0 else ''}{delta:.3f}"
    
    @property
    def is_delta_positive(self) -> bool:
        return self.lap_delta_calc > 0.05
    
    @property
    def is_delta_negative(self) -> bool:
        return self.lap_delta_calc < -0.05


class GapMixin:
    """Mixin providing gap-related properties."""
    
    # --- Required attributes ---
    # time_behind_leader: float
    # time_behind_next: float
    # laps_behind_leader: int
    # laps_behind_next: int
    
    @property
    def time_ahead_next(self) -> float:
        return -self.time_behind_next if self.time_behind_next else 0.0
    
    @property
    def laps_behind_leader_formatted(self) -> str:
        return f"-{self.laps_behind_leader}L" if self.laps_behind_leader > 0 else ""
    
    @property
    def laps_behind_next_formatted(self) -> str:
        return f"-{self.laps_behind_next}L" if self.laps_behind_next > 0 else ""
    
    @property
    def gap_formatted(self) -> str:
        if self.laps_behind_next > 0:
            return f"-{self.laps_behind_next}L"
        if self.time_behind_next > 0:
            return f"+{self.time_behind_next:.1f}"
        return ""
    
    @property
    def is_gap_close(self) -> bool:
        return self.time_behind_next > 0 and self.time_behind_next < 1.0


class PitStateMixin:
    """Mixin providing pit-state properties."""
    
    # --- Required attributes ---
    # pitting: bool
    # pit_status: str (or pit_state)
    # in_garage_stall: bool
    
    @property
    def pit_status_value(self) -> str:
        val = getattr(self, 'pit_status', None) or getattr(self, 'pit_state', None)
        if val is None:
            return ''
        if isinstance(val, str):
            return val
        if hasattr(val, 'value'):
            return str(val.value)
        return str(val)
    
    @property
    def is_entering_pit_lane(self) -> bool:
        return self.pit_status_value.upper() == "ENTERING"
    
    @property
    def is_in_pit_box(self) -> bool:
        return self.pit_status_value.upper() in ("STOPPED", "PITTING")
    
    @property
    def is_exiting_pit_lane(self) -> bool:
        return self.pit_status_value.upper() == "EXITING"
    
    @property
    def is_pitting_general(self) -> bool:
        status = self.pit_status_value.upper()
        return (self.pitting or status == "ENTERING" or status == "STOPPED" or
                status == "PITTING" or status == "EXITING")
    
    @property
    def is_in_pit(self) -> bool:
        """Alias for compatibility."""
        return self.is_pitting_general


class StatusMixin:
    """Mixin providing status and finish-state properties."""
    
    # --- Required attributes ---
    # finish_status: str
    # fuel_fraction: float
    
    @property
    def is_still_racing(self) -> bool:
        status = (self.finish_status or "").lower()
        return status not in ("dnf", "dns", "retired", "accident", "disqualified", "dq",
                              "fstat_dnf", "fstat_dq", "fstat_accident")
    
    @property
    def status_formatted(self) -> str:
        if not self.is_still_racing:
            status = (self.finish_status or "").lower()
            mapping = {
                "finished": "[END]", "fstat_finished": "[END]",
                "dnf": "DNF", "fstat_dnf": "DNF",
                "dq": "DQ", "disqualified": "DQ", "fstat_dq": "DQ",
                "accident": "ACC", "fstat_accident": "ACC",
            }
            return mapping.get(status, self.finish_status or "DNF")
        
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
    
    @property
    def finish_status_formatted(self) -> str:
        status = (self.finish_status or "").lower()
        mapping = {
            "fstat_none": "", "none": "",
            "fstat_finished": "Finalizado", "finished": "Finalizado",
            "fstat_dnf": "DNF", "dnf": "DNF",
            "fstat_dq": "Descalificado", "dq": "Descalificado",
            "fstat_accident": "Accidente", "accident": "Accidente",
        }
        return mapping.get(status, self.finish_status or "")
    
    @property
    def is_fuel_low(self) -> bool:
        return 0 < self.fuel_fraction < 0.15
    
    @property
    def is_fuel_critical(self) -> bool:
        return 0 < self.fuel_fraction < 0.08
    
    @property
    def fuel_liters_formatted(self) -> str:
        from models.class_mapper import ClassMapper
        capacity = ClassMapper.get_fuel_capacity(getattr(self, 'car_class_raw', ''))
        return f"{self.fuel_fraction * capacity:.1f} L"
    
    @property
    def estimated_laps_formatted(self) -> str:
        if self.fuel_fraction <= 0 or self.best_lap_time <= 0:
            return "--"
        from models.class_mapper import ClassMapper
        capacity = ClassMapper.get_fuel_capacity(getattr(self, 'car_class_raw', ''))
        consumption = 3.5
        estimated = (self.fuel_fraction * capacity) / consumption
        if estimated < 3:
            return f"🔴 {estimated:.1f}"
        elif estimated < 6:
            return f"🟡 {estimated:.1f}"
        return f"🟢 {estimated:.1f}"


class TireInfoMixin:
    """Mixin providing tire-related formatted properties."""
    
    # --- Required attributes ---
    # tire_temp_front: float
    # tire_temp_rear: float
    # tire_pressure_front: float
    # tire_pressure_rear: float
    # tire_wear_front: float
    # tire_wear_rear: float
    
    @property
    def tire_temp_front_formatted(self) -> str:
        return f"{self.tire_temp_front:.0f}°" if self.tire_temp_front > 0 else "-"
    
    @property
    def tire_temp_rear_formatted(self) -> str:
        return f"{self.tire_temp_rear:.0f}°" if self.tire_temp_rear > 0 else "-"
    
    @property
    def tire_pressure_front_formatted(self) -> str:
        return f"{self.tire_pressure_front:.1f}" if self.tire_pressure_front > 0 else "-"
    
    @property
    def tire_pressure_rear_formatted(self) -> str:
        return f"{self.tire_pressure_rear:.1f}" if self.tire_pressure_rear > 0 else "-"
    
    @property
    def tire_wear_front_formatted(self) -> str:
        return f"{self.tire_wear_front:.0%}" if self.tire_wear_front > 0 else "-"
    
    @property
    def tire_wear_rear_formatted(self) -> str:
        return f"{self.tire_wear_rear:.0%}" if self.tire_wear_rear > 0 else "-"


class BatteryMixin:
    """Mixin providing battery-related properties (for Hypercars)."""
    
    # --- Required attributes ---
    # battery_percent: float
    # battery_value: float
    # max_battery: float
    
    @property
    def battery_percent_formatted(self) -> str:
        return f"{self.battery_percent:.0f}%" if self.battery_percent > 0 else ""
    
    @property
    def battery_exact_formatted(self) -> str:
        if self.max_battery > 0:
            return f"{self.battery_value:.1f}/{self.max_battery:.1f} kWh"
        return ""
    
    @property
    def is_battery_low(self) -> bool:
        return self.battery_percent > 0 and self.battery_percent < 20
    
    @property
    def is_battery_critical(self) -> bool:
        return self.battery_percent > 0 and self.battery_percent < 10
    
    @property
    def electric_motor_state_formatted(self) -> str:
        state = getattr(self, 'electric_motor_state', 0)
        states = {0: "N/A", 1: "Inactivo", 2: "Impulsión", 3: "Regeneración"}
        return states.get(state, "Desconocido")


class ClassInfoMixin:
    """Mixin providing class-related properties using ClassMapper."""
    
    # --- Required attributes ---
    # car_class_raw: str
    # position_in_class: int
    # position: int
    
    @property
    def car_class_order(self) -> int:
        from models.class_mapper import ClassMapper
        return ClassMapper.get_order(self.car_class_raw)
    
    @property
    def class_position_badge(self) -> str:
        return f"P{self.position_in_class}" if self.position_in_class > 0 else ""
    
    @property
    def position_badge(self) -> str:
        return f"P{self.position}" if self.position > 0 else ""
    
    @property
    def is_hypercar(self) -> bool:
        from models.class_mapper import ClassMapper
        return ClassMapper.is_hypercar(self.car_class_raw)
    
    @property
    def is_prototype(self) -> bool:
        from models.class_mapper import ClassMapper
        return ClassMapper.is_prototype(self.car_class_raw)
    
    @property
    def is_gt(self) -> bool:
        from models.class_mapper import ClassMapper
        return ClassMapper.is_gt(self.car_class_raw)
    
    @property
    def car_model_only(self) -> str:
        """Extract just the model name without class prefix."""
        import re
        name = self.vehicle_name if hasattr(self, 'vehicle_name') else ""
        for pattern in [r"ELM\d{2,4}\s*", r"LMP[23]\s*", r"GTE\s*", r"GT3\s*", r"Hypercar\s*"]:
            name = re.sub(pattern, "", name, flags=re.IGNORECASE)
        name = re.sub(r"\s+20\d{2}$", "", name)
        return name.strip()
    
    @property
    def vehicle_short_name(self) -> str:
        model = self.car_model_only
        replacements = {
            "Ferrari ": "F ", "Mercedes ": "M ", "Porsche ": "P ",
            "Aston Martin ": "AM ", "BMW ": "BMW ", "McLaren ": "McL ",
            "Lamborghini ": "Lamb ", "Audi ": "Audi ", "Toyota ": "Toy ",
            "Chevrolet ": "Chevy ", "Ford ": "Ford ",
        }
        for old, new in replacements.items():
            model = model.replace(old, new)
        return model.strip()
