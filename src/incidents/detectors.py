"""Incident detectors (port of the C++ detector classes).

Each detector is fully independent and responsible for exactly one concept:
impact, contact, surface (off-track), sudden stop (ACCIDENT source), spin,
damage, stopped, mechanical and wheel-lock. They follow the C++ IDetector
interface: detect(driver_id, current, history, state) -> Optional[Incident].
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from incidents import config as C
from incidents.car_history import CarHistory, scan_history_for_earliest
from incidents.models import (DriverInfo, DriverStatus, GameState, Incident,
                              IncidentType, RacePhase, Severity, SurfaceType,
                              Vector3, length)


class IDetector(ABC):
    @abstractmethod
    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    def reset(self) -> None:
        """Clear all per-driver internal state (called on green-flag entry)."""

    def reset_driver(self, driver_id: int) -> None:
        """Clear per-driver state of a single driver (slot re-occupation)."""


def _is_off_surface(s: SurfaceType) -> bool:
    return s == SurfaceType.GRASS or s == SurfaceType.DIRT or s == SurfaceType.GRAVEL


def _impact_position(driver):
    pos = driver.last_impact_pos
    return pos if 0 < length(pos) < math.inf else driver.world_pos


class ImpactDetector(IDetector):
    def __init__(self) -> None:
        self._last_seen_et: Dict[int, float] = {}

    @property
    def name(self) -> str:
        return "ImpactDetector"

    def reset(self) -> None:
        self._last_seen_et.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._last_seen_et.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        if not current.has_impact:
            return None
        magnitude = current.last_impact_magnitude
        if magnitude < C.IMPACT_MIN_MAGNITUDE:
            return None

        last = self._last_seen_et.get(driver_id)
        if last is not None and abs(current.last_impact_et - last) < C.IMPACT_HYSTERESIS_SECONDS:
            return None
        self._last_seen_et[driver_id] = current.last_impact_et

        severity = Severity.LIGHT
        sev_label = "Light"
        if magnitude >= C.IMPACT_SEVERE_MAX:
            severity = Severity.CRITICAL
            sev_label = "Critical"
        elif magnitude >= C.IMPACT_MODERATE_MAX:
            severity = Severity.SEVERE
            sev_label = "Severe"
        elif magnitude >= C.IMPACT_LIGHT_MAX:
            severity = Severity.MODERATE
            sev_label = "Moderate"

        inc = Incident()
        inc.type = IncidentType.IMPACT
        inc.severity = severity
        inc.driver_id = driver_id
        inc.game_time = current.last_impact_et if current.last_impact_et > 0.0 else state.game_time
        inc.magnitude = float(magnitude)
        inc.world_pos = _impact_position(current)
        inc.active = True
        inc.description = f"[{sev_label}] Impact: {magnitude:.1f} (SDK)"

        history.last_incident_time = inc.game_time
        return inc


class ContactDetector(IDetector):
    def __init__(self) -> None:
        self._last_impact: Dict[int, "ImpactFrame"] = {}

    @property
    def name(self) -> str:
        return "ContactDetector"

    def reset(self) -> None:
        self._last_impact.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._last_impact.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        if not current.has_impact:
            return None
        mag = current.last_impact_magnitude
        if mag < C.IMPACT_MIN_MAGNITUDE:
            return None

        frame = ImpactFrame(driver_id, current.last_impact_et, mag,
                            _impact_position(current), state.game_time)

        mine = self._last_impact.get(driver_id)
        is_new = (mine is None) or (mine.et == 0.0) or \
                 abs(mine.et - current.last_impact_et) > C.IMPACT_HYSTERESIS_SECONDS
        if not is_new:
            return None
        # Keep the original position, even when the SDK repeats an old impact
        # and the car has already moved away from the contact site.
        self._last_impact[driver_id] = frame

        for other in self._last_impact.values():
            if other.driver_id == driver_id:
                continue
            if other.et == 0.0:
                continue
            delta = abs(other.et - frame.et)
            if delta > C.COLLISION_SPAN:
                continue
            radius = (C.GROUPING_DISTANCE_METERS if delta <= C.IMPACT_CORRELATION_WINDOW
                      else C.SECONDARY_IMPACT_METERS)
            if not (0 < length(frame.pos) < math.inf and 0 < length(other.pos) < math.inf
                    and length(frame.pos - other.pos) <= radius):
                continue

            inc = Incident()
            inc.type = IncidentType.IMPACT
            inc.severity = Severity.SEVERE if mag > C.IMPACT_MODERATE_MAX else Severity.MODERATE
            inc.driver_id = driver_id
            inc.game_time = float(frame.et if frame.et > 0.0 else state.game_time)
            inc.magnitude = float(mag)
            inc.active = True
            inc.world_pos = frame.pos
            inc.involved_drivers.append(other.driver_id)
            inc.description = f"Car contact with #{other.driver_id}: {mag:.1f} (SDK)"

            history.last_incident_time = inc.game_time
            return inc

        return None


@dataclass
class ImpactFrame:
    driver_id: int = 0
    et: float = 0.0
    magnitude: float = 0.0
    pos: Vector3 = field(default_factory=Vector3)
    game_time: float = 0.0


class SurfaceDetector(IDetector):
    def __init__(self) -> None:
        self._states: Dict[int, "SurfaceState"] = {}

    @property
    def name(self) -> str:
        return "SurfaceDetector"

    def reset(self) -> None:
        self._states.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._states.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        if current.is_pitting or current.status == DriverStatus.PIT or \
                current.in_garage_stall or current.pit_state > 0:
            return None

        st = self._states.setdefault(driver_id, SurfaceState())

        off = 0
        count_grass = count_dirt = count_gravel = 0
        for i in range(4):
            s = current.wheel_surface[i]
            if _is_off_surface(s):
                off += 1
            if s == SurfaceType.GRASS:
                count_grass += 1
            elif s == SurfaceType.DIRT:
                count_dirt += 1
            elif s == SurfaceType.GRAVEL:
                count_gravel += 1

        if off == 0:
            st.reset()
            return None

        dominant = SurfaceType.GRASS
        if count_gravel > count_dirt and count_gravel > count_grass:
            dominant = SurfaceType.GRAVEL
        elif count_dirt > count_grass:
            dominant = SurfaceType.DIRT

        if st.off_since == 0.0:
            st.off_since = state.game_time
        debounce_seconds = C.SURFACE_DEBOUNCE_MS / 1000.0
        if (state.game_time - st.off_since) < debounce_seconds:
            return None
        if st.reported and (state.game_time - st.report_time) < C.SURFACE_DEBOUNCE_SECONDS:
            return None

        st.reported = True
        st.report_time = state.game_time
        st.off_since = 0.0

        if off >= C.SURFACE_EXCURSION_WHEELS + 1:
            if dominant == SurfaceType.GRAVEL:
                label, mag = "Gravel excursion", C.SURFACE_GRAVEL_SEVERITY
            else:
                label, mag = "Full off-track", C.SURFACE_FULL_SEVERITY
        elif off >= C.SURFACE_EXCURSION_WHEELS:
            label, mag = "Off track", C.SURFACE_EXCURSION_SEVERITY
        else:
            label, mag = "Partial off-track", C.SURFACE_PARTIAL_SEVERITY

        inc = Incident()
        inc.type = IncidentType.OFF_TRACK
        inc.driver_id = driver_id
        inc.game_time = state.game_time
        inc.magnitude = mag
        inc.active = True
        inc.world_pos = current.world_pos
        inc.description = f"{label} ({off} wheels on {_dominant_name(dominant)})"

        history.last_incident_time = state.game_time
        return inc


@dataclass
class SurfaceState:
    off_since: float = 0.0
    reported: bool = False
    report_time: float = 0.0

    def reset(self) -> None:
        self.off_since = 0.0
        self.reported = False
        self.report_time = 0.0


def _dominant_name(s: SurfaceType) -> str:
    if s == SurfaceType.GRASS:
        return "grass"
    if s == SurfaceType.DIRT:
        return "dirt"
    if s == SurfaceType.GRAVEL:
        return "gravel"
    return "off-track"


class SuddenStopDetector(IDetector):
    def __init__(self, min_interval: float = 5.0) -> None:
        self.min_interval = min_interval
        self._stopped_since: Dict[int, float] = {}

    @property
    def name(self) -> str:
        return "SuddenStopDetector"

    def reset(self) -> None:
        self._stopped_since.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._stopped_since.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        if state.game_time - history.last_incident_time < self.min_interval:
            history.sudden_stop_since = None
            return None
        if current.is_pitting or current.status == DriverStatus.PIT or \
                current.in_garage_stall or current.pit_state > 0:
            history.sudden_stop_since = None
            return None
        if history.last_laps > 0 and current.laps_completed > history.last_laps:
            history.sudden_stop_since = None
            return None
        if history.last_track_pos > 100.0 and current.lap_distance + 100.0 < history.last_track_pos:
            history.sudden_stop_since = None
            return None
        if state.is_full_course_yellow or state.is_safety_car:
            history.sudden_stop_since = None
            return None
        if history.last_is_full_course_yellow or history.last_is_safety_car:
            history.sudden_stop_since = None
            return None

        drop_threshold = C.SUDDEN_STOP_DROP_THRESHOLD
        peak_reset_speed = C.SUDDEN_STOP_PEAK_RESET_SPEED
        stopped_max = C.SUDDEN_STOP_STOPPED_MAX

        stopped = self._stopped_since.get(driver_id, 0.0)
        if current.speed < 5.0:
            if stopped == 0.0:
                stopped = state.game_time
                self._stopped_since[driver_id] = stopped
        else:
            stopped = 0.0
            self._stopped_since[driver_id] = 0.0

        if state.game_time - history.peak_speed_time > C.SUDDEN_STOP_PEAK_TIMEOUT:
            history.peak_speed = 0.0
        if current.speed > history.peak_speed and current.speed > peak_reset_speed:
            history.peak_speed = current.speed
            history.peak_speed_time = state.game_time
        if current.speed > peak_reset_speed and current.speed > history.last_speed:
            history.peak_speed = current.speed
            history.peak_speed_time = state.game_time

        drop = history.peak_speed - current.speed
        if drop < drop_threshold or current.speed > stopped_max:
            history.sudden_stop_since = None
            return None

        if history.sudden_stop_since is None or state.game_time < history.sudden_stop_since:
            history.sudden_stop_since = state.game_time
        if state.game_time - history.sudden_stop_since + 1e-9 < C.SUDDEN_STOP_CONFIRM_SECONDS:
            return None

        has_crash_evidence = current.has_impact or \
            current.damage_accumulated_impact > C.IMPACT_MIN_MAGNITUDE or \
            current.has_detached_parts
        effectively_stopped = current.speed < 5.0 and \
            (state.game_time - stopped) >= C.MECH_STOPPED_SECONDS
        if not has_crash_evidence and not effectively_stopped:
            return None

        inc = Incident()
        inc.type = IncidentType.ACCIDENT
        inc.driver_id = driver_id
        earliest = scan_history_for_earliest(history.snapshots, drop_threshold, 2)
        inc.game_time = earliest if earliest > 0.0 else (state.game_time - 1.0)
        history.last_incident_time = inc.game_time
        inc.description = f"Accident: speed drop {history.peak_speed:.0f} -> {current.speed:.0f} km/h"
        inc.magnitude = min(history.peak_speed / 200.0, 1.0)
        inc.active = True
        inc.world_pos = current.world_pos

        history.peak_speed = 0.0
        history.sudden_stop_since = None
        self._stopped_since[driver_id] = 0.0
        return inc


class SpinDetector(IDetector):
    def __init__(self) -> None:
        self._states: Dict[int, "SpinState"] = {}

    @property
    def name(self) -> str:
        return "SpinDetector"

    def reset(self) -> None:
        self._states.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._states.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        if current.speed < C.SPIN_MIN_SPEED:
            return None
        if current.is_pitting or current.status == DriverStatus.PIT:
            return None

        st = self._states.setdefault(driver_id, SpinState())
        yaw_rate = abs(current.local_rot.y)

        if not st.initialized:
            st.last_yaw = current.yaw
            st.initialized = True
            return None

        if yaw_rate < C.SPIN_YAW_RATE_CORRECTION:
            st.armed = True
            st.heading_accum = 0.0

        delta = current.yaw - st.last_yaw
        while delta > math.pi:
            delta -= 2.0 * math.pi
        while delta < -math.pi:
            delta += 2.0 * math.pi
        st.last_yaw = current.yaw

        if not st.armed:
            return None

        st.heading_accum += abs(delta)

        if (state.game_time - st.last_report_time) < C.SPIN_DEBOUNCE_SECONDS:
            return None

        with_impact = current.has_impact and \
            current.last_impact_magnitude >= C.IMPACT_MIN_MAGNITUDE

        label = None
        mag = 0.0

        if yaw_rate >= C.SPIN_YAW_RATE_FULL or st.heading_accum >= C.SPIN_HEADING_DELTA_FULL:
            label = "Full spin with impact" if with_impact else "Full spin"
            mag = 1.0 if with_impact else 0.85
        elif yaw_rate >= C.SPIN_YAW_RATE_SEMI or st.heading_accum >= C.SPIN_HEADING_DELTA_SEMI:
            label = "Half spin with impact" if with_impact else "Half spin"
            mag = 0.9 if with_impact else 0.7
        elif yaw_rate >= C.SPIN_YAW_RATE_OVERSTEER:
            label = "Oversteer"
            mag = 0.45
        elif yaw_rate >= C.SPIN_YAW_RATE_CORRECTION:
            label = "Correction"
            mag = 0.25

        if label is None:
            return None

        st.last_report_time = state.game_time
        st.heading_accum = 0.0
        st.armed = False

        inc = Incident()
        inc.type = IncidentType.SPIN
        inc.severity = Severity.SEVERE if mag > 0.8 else \
            (Severity.MODERATE if mag > 0.5 else Severity.LIGHT)
        inc.driver_id = driver_id
        inc.game_time = state.game_time
        inc.magnitude = mag
        inc.active = True
        inc.world_pos = current.world_pos
        inc.description = label

        history.last_incident_time = state.game_time
        return inc


@dataclass
class SpinState:
    initialized: bool = False
    last_yaw: float = 0.0
    armed: bool = True
    heading_accum: float = 0.0
    last_report_time: float = -999.0


class DamageDetector(IDetector):
    def __init__(self) -> None:
        self._last_report_time: Dict[int, float] = {}

    @property
    def name(self) -> str:
        return "DamageDetector"

    def reset(self) -> None:
        self._last_report_time.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._last_report_time.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        if current.is_pitting or current.status == DriverStatus.PIT:
            return None

        dent_max = max(current.dent_severity) if current.dent_severity else 0
        detached = current.has_detached_parts
        if any(current.wheel_detached):
            detached = True

        if dent_max < C.DAMAGE_DENT_SEVERE and not detached:
            return None

        last = self._last_report_time.get(driver_id, -999.0)
        if (state.game_time - last) < C.DAMAGE_DEBOUNCE_SECONDS:
            return None
        self._last_report_time[driver_id] = state.game_time

        damaged_zones = [v for v in current.dent_severity if v >= C.DAMAGE_DENT_SEVERE]
        zone_count = len(damaged_zones)

        severity = Severity.LIGHT
        if detached or zone_count >= C.DAMAGE_DENT_SEVERE_ZONES:
            severity = Severity.SEVERE
        elif zone_count >= C.DAMAGE_DENT_MODERATE_ZONES:
            severity = Severity.MODERATE

        inc = Incident()
        inc.type = IncidentType.DAMAGE
        inc.severity = severity
        inc.driver_id = driver_id
        inc.game_time = state.game_time
        inc.magnitude = C.DAMAGE_MAGNITUDE_DETACHED if detached else C.DAMAGE_MAGNITUDE_DENT
        inc.active = True
        inc.world_pos = current.world_pos
        if detached:
            if zone_count:
                inc.description = f"Detached part ({zone_count} damaged zone(s))"
            else:
                inc.description = "Detached part"
        elif zone_count > 1:
            inc.description = f"Structural damage ({zone_count} zones)"
        else:
            inc.description = "Structural damage"

        history.last_incident_time = state.game_time
        return inc


class StoppedDetector(IDetector):
    def __init__(self) -> None:
        self._states: Dict[int, "StoppedState"] = {}

    @property
    def name(self) -> str:
        return "StoppedDetector"

    def reset(self) -> None:
        self._states.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._states.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        if current.is_pitting or current.status == DriverStatus.PIT or \
                current.in_garage_stall or current.pit_state > 0:
            self._states[driver_id] = StoppedState()
            return None

        st = self._states.setdefault(driver_id, StoppedState())

        if current.speed >= C.STOPPED_SPEED or current.status != DriverStatus.RUNNING:
            st.since = 0.0
            st.reported = False
            return None

        if st.since == 0.0:
            st.since = state.game_time

        elapsed = state.game_time - st.since
        if elapsed < C.STOPPED_DURATION or st.reported:
            return None

        st.reported = True

        inc = Incident()
        inc.type = IncidentType.STOPPED
        inc.driver_id = driver_id
        inc.game_time = st.since
        inc.magnitude = C.STOPPED_MAGNITUDE
        inc.active = True
        inc.world_pos = current.world_pos
        inc.description = "Stopped on track"

        history.last_incident_time = state.game_time
        return inc


@dataclass
class StoppedState:
    since: float = 0.0
    reported: bool = False


class MechanicalDetector(IDetector):
    def __init__(self) -> None:
        self._states: Dict[int, "MechanicalState"] = {}

    @property
    def name(self) -> str:
        return "MechanicalDetector"

    def reset(self) -> None:
        self._states.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._states.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        if state.race_phase == RacePhase.COUNTDOWN:
            self._states[driver_id] = MechanicalState()
            return None

        if state.is_full_course_yellow or state.is_safety_car:
            return None

        if current.is_pitting or current.status == DriverStatus.PIT or \
                current.in_garage_stall or current.pit_state > 0:
            self._states[driver_id] = MechanicalState()
            return None
        if current.status != DriverStatus.RUNNING:
            return None

        st = self._states.setdefault(driver_id, MechanicalState())

        detached = current.has_detached_parts
        if any(current.wheel_detached):
            detached = True

        if current.speed >= C.MECHANICAL_RACING_SPEED:
            st.had_racing_speed = True

        if st.had_racing_speed and current.speed < C.MECHANICAL_SLOW_SPEED:
            if st.slow_since == 0.0:
                st.slow_since = state.game_time
        else:
            st.slow_since = 0.0
        persistent_slow = st.had_racing_speed and st.slow_since > 0.0 and \
            (state.game_time - st.slow_since) >= C.MECHANICAL_SLOW_DURATION

        if not detached and not persistent_slow:
            return None

        last = st.last_report_time
        if (state.game_time - last) < C.MECHANICAL_DEBOUNCE_SECONDS:
            return None
        st.last_report_time = state.game_time

        inc = Incident()
        inc.type = IncidentType.MECHANICAL
        inc.driver_id = driver_id
        inc.game_time = state.game_time
        inc.magnitude = C.MECHANICAL_MAGNITUDE_DETACHED if detached else C.MECHANICAL_MAGNITUDE_SLOW
        inc.active = True
        inc.world_pos = current.world_pos
        inc.description = "Mechanical failure (detached part)" if detached \
            else "Mechanical failure (loss of performance)"

        history.last_incident_time = state.game_time
        return inc


@dataclass
class MechanicalState:
    had_racing_speed: bool = False
    slow_since: float = 0.0
    last_report_time: float = -999.0


class WheelLockDetector(IDetector):
    def __init__(self) -> None:
        self._last_report_time: Dict[int, float] = {}

    @property
    def name(self) -> str:
        return "WheelLockDetector"

    def reset(self) -> None:
        self._last_report_time.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._last_report_time.pop(driver_id, None)

    def detect(self, driver_id: int, current: DriverInfo, history: CarHistory,
               state: GameState) -> Optional[Incident]:
        rot = current.wheel_rotation
        if all(r == 0.0 for r in rot):
            return None

        if current.speed < C.WHEEL_LOCK_MIN_SPEED:
            return None
        if current.brake_input < C.WHEEL_LOCK_MIN_BRAKE:
            return None

        wheel_radius = C.WHEEL_LOCK_WHEEL_RADIUS
        vehicle_ms = current.speed / 3.6

        locked = 0
        for i in range(4):
            if current.wheel_flat[i]:
                continue
            wheel_ms = current.wheel_rotation[i] * wheel_radius
            if wheel_ms < vehicle_ms * C.WHEEL_LOCK_RATIO:
                locked += 1

        if locked == 0:
            return None

        last = self._last_report_time.get(driver_id, -999.0)
        if (state.game_time - last) < C.WHEEL_LOCK_DEBOUNCE_SECONDS:
            return None
        self._last_report_time[driver_id] = state.game_time

        inc = Incident()
        inc.type = IncidentType.WHEEL_LOCK
        inc.severity = Severity.MODERATE if locked >= 2 else Severity.LIGHT
        inc.driver_id = driver_id
        inc.game_time = state.game_time
        inc.magnitude = 0.6 if locked >= 2 else 0.35
        inc.active = True
        inc.description = f"Wheel lock: {locked} wheel(s) locked"

        history.last_incident_time = state.game_time
        return inc
