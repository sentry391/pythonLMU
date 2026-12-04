"""Race monitors for track-limit violations and live fuel strategy.

These monitors consume the incident-engine GameState (built by the shared
memory reader) and emit lightweight events that the driver/camera autopilots
and the UI can react to:

* TrackLimitsMonitor: detects accumulation of track-limit steps, lap
  invalidation and cut/penalty flags per driver (cooldown + reset aware).
* FuelMonitor: estimates per-lap fuel consumption from the scored bicycle
  lap counts and fuel readings, then predicts the pit-stop lap and low-fuel
  conditions per driver.

Both monitors follow the slot_reset contract of GameState: per-driver
state is dropped when the occupant of a slot changes.
"""
from __future__ import annotations

import time
import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from loguru import logger

from incidents.models import DriverInfo, GameState


# ---------------------------------------------------------------------------
# Track limits
# ---------------------------------------------------------------------------

@dataclass
class TrackLimitEvent:
    """A single track-limit violation event for one driver."""
    slot_id: int = 0
    driver_name: str = ""
    violation_type: str = ""            # "cut" | "penalty" | "lap_invalidated" | "flag"
    steps: int = 0                      # current track_limits_steps
    laps_invalidated: int = 0           # count of invalidated laps seen
    flag: int = 0                       # per-driver flag state
    count_lap_flag: int = 0
    race_time: float = 0.0


DEFAULT_CUT_STEP_THRESHOLD = 2          # steps gained before reporting a cut
DEFAULT_TRACK_COOLDOWN = 8.0            # seconds between events per driver


class TrackLimitsMonitor:
    """Monitors per-driver track-limit accumulation with cooldown.

    Emits a TrackLimitEvent when:
      * track_limits_steps crosses the cut threshold (delta >= threshold),
      * a lap becomes invalidated (False -> True edge),
      * the per-driver cut penalty counter (count_lap_flag) increases.
    """

    def __init__(self, cut_step_threshold: int = DEFAULT_CUT_STEP_THRESHOLD,
                 cooldown: float = DEFAULT_TRACK_COOLDOWN):
        self._cut_step_threshold = max(1, int(cut_step_threshold))
        self._cooldown = max(0.5, float(cooldown))
        self._last_steps: Dict[int, int] = {}
        self._last_invalid_count: Dict[int, int] = {}
        self._last_flag_count: Dict[int, int] = {}
        self._last_event_time: Dict[int, float] = {}
        self._listeners: List[Callable[[TrackLimitEvent], None]] = []

    @property
    def name(self) -> str:
        return "TrackLimitsMonitor"

    def add_listener(self, callback: Callable[[TrackLimitEvent], None]) -> None:
        """Register a callback invoked for every emitted event."""
        self._listeners.append(callback)

    def reset(self) -> None:
        """Drop all per-driver state (e.g. on session change)."""
        self._last_steps.clear()
        self._last_invalid_count.clear()
        self._last_flag_count.clear()
        self._last_event_time.clear()

    def reset_driver(self, slot_id: int) -> None:
        """Drop per-driver state (slot reset contract)."""
        self._last_steps.pop(slot_id, None)
        self._last_invalid_count.pop(slot_id, None)
        self._last_flag_count.pop(slot_id, None)
        self._last_event_time.pop(slot_id, None)

    def analyze(self, game_state: GameState) -> List[TrackLimitEvent]:
        """Process the latest game state and return any new events."""
        if game_state is None:
            return []

        for slot_id in game_state.slot_resets:
            self.reset_driver(slot_id)

        events: List[TrackLimitEvent] = []
        now = time.time()

        for driver in game_state.drivers:
            ev = self._check_driver(driver, game_state, now)
            if ev is not None:
                events.append(ev)
                for cb in self._listeners:
                    try:
                        cb(ev)
                    except Exception as e:
                        logger.error(f"[TrackLimitsMonitor] Listener error: {e}")
        return events

    def _check_driver(self, driver: DriverInfo, game_state: GameState,
                      now: float) -> Optional[TrackLimitEvent]:
        if driver.is_pitting or driver.pit_state > 0:
            return None
        if driver.status == 2 or driver.status == 3:   # DNF / DSQ
            return None

        slot = driver.id
        event = TrackLimitEvent(
            slot_id=slot,
            driver_name=driver.name,
            steps=driver.track_limits_steps,
            flag=driver.flag,
            count_lap_flag=driver.count_lap_flag,
            race_time=game_state.game_time,
        )

        # Track-limit steps accumulation (baseline on first sighting)
        steps = driver.track_limits_steps
        seen = slot in self._last_steps
        prev_steps = self._last_steps.get(slot, steps)
        delta = steps - prev_steps
        if seen and steps > prev_steps and delta >= self._cut_step_threshold:
            event.violation_type = "cut"
        self._last_steps[slot] = steps if steps > 0 else 0

        # Lap invalidation (False -> True edge keeps flag until released)
        if driver.lap_invalidated:
            inv_count = self._last_invalid_count.get(slot, 0)
            if inv_count < 1:
                event.violation_type = event.violation_type or "lap_invalidated"
                event.laps_invalidated = 1
            self._last_invalid_count[slot] = 1
        else:
            self._last_invalid_count[slot] = 0

        # Cut penalty counter (count_lap_flag increases)
        flag_count = driver.count_lap_flag
        flag_seen = slot in self._last_flag_count
        prev_flag_count = self._last_flag_count.get(slot, flag_count)
        if flag_seen and flag_count > prev_flag_count:
            event.violation_type = event.violation_type or "penalty"
        self._last_flag_count[slot] = flag_count

        if not event.violation_type:
            return None

        # Cooldown per driver
        last_time = self._last_event_time.get(slot, 0.0)
        if now - last_time < self._cooldown:
            return None
        self._last_event_time[slot] = now
        logger.debug(
            f"[TrackLimitsMonitor] slot {slot} '{driver.name}' "
            f"{event.violation_type} steps={event.steps} flag={driver.flag}"
        )
        return event


# ---------------------------------------------------------------------------
# Fuel strategy
# ---------------------------------------------------------------------------

@dataclass
class FuelEvent:
    """Fuel strategy snapshot for one driver (window the UI/cameras want)."""
    slot_id: int = 0
    driver_name: str = ""
    fuel_liters: float = 0.0
    fuel_capacity: float = 0.0
    fuel_percent: float = 0.0
    consumption_per_lap: float = 0.0
    laps_left: float = 0.0
    seconds_left: float = 0.0
    predicted_stop_lap: int = 0
    scheduled_stops: int = 0
    is_critical: bool = False
    race_time: float = 0.0


DEFAULT_LOW_FUEL_PERCENT = 12.0         # trigger FUEL_LOW below this percent
DEFAULT_LOW_FUEL_LAPS = 2.0             # ... or below this many laps left
DEFAULT_FUEL_COOLDOWN = 30.0            # seconds between FUEL_LOW per driver


class FuelMonitor:
    """Estimates fuel consumption and pit-stop laps per driver.

    Consumption is derived from consecutive lap-boundary samples.
    Unknown consumption never triggers a low-autonomy warning. Low-fuel events are emitted with
    a per-driver cooldown to avoid spamming the pipeline.
    """

    def __init__(self, low_fuel_percent: float = DEFAULT_LOW_FUEL_PERCENT,
                 low_fuel_laps: float = DEFAULT_LOW_FUEL_LAPS,
                 cooldown: float = DEFAULT_FUEL_COOLDOWN):
        self._low_fuel_percent = max(1.0, float(low_fuel_percent))
        self._low_fuel_laps = max(0.1, float(low_fuel_laps))
        self._cooldown = max(5.0, float(cooldown))
        self._last_laps: Dict[int, int] = {}
        self._last_fuel: Dict[int, float] = {}
        self._consumption: Dict[int, float] = {}
        self._last_event_time: Dict[int, float] = {}
        self._last_critical: Dict[int, bool] = {}
        self._listeners: List[Callable[[FuelEvent], None]] = []

    @property
    def name(self) -> str:
        return "FuelMonitor"

    def add_listener(self, callback: Callable[[FuelEvent], None]) -> None:
        """Register a callback invoked for every low-fuel event."""
        self._listeners.append(callback)

    def reset(self) -> None:
        """Drop all per-driver state."""
        self._last_laps.clear()
        self._last_fuel.clear()
        self._consumption.clear()
        self._last_event_time.clear()
        self._last_critical.clear()

    def reset_driver(self, slot_id: int) -> None:
        """Drop per-driver state (slot reset contract)."""
        self._last_laps.pop(slot_id, None)
        self._last_fuel.pop(slot_id, None)
        self._consumption.pop(slot_id, None)
        self._last_event_time.pop(slot_id, None)
        self._last_critical.pop(slot_id, None)

    @staticmethod
    def _valid_fuel(driver):
        fuel, capacity = driver.fuel_liters, driver.fuel_capacity
        return (math.isfinite(fuel) and math.isfinite(capacity)
                and capacity > 0 and 0 < fuel <= capacity * 1.02)

    def get_snapshot(self, driver: DriverInfo, game_state: GameState) -> Optional[FuelEvent]:
        """Return the current fuel snapshot for a driver (no event emitted)."""
        if driver is None or driver.id < 0:
            return None
        if not self._valid_fuel(driver):
            return None

        slot = driver.id
        fuel = driver.fuel_liters
        capacity = driver.fuel_capacity
        percent = (fuel / capacity) * 100.0
        consumption = self._consumption.get(slot, 0.0)
        laps_left = fuel / consumption if consumption > 0.0 else 0.0
        seconds_left = laps_left * driver.estimated_lap_time if driver.estimated_lap_time > 0 else 0.0

        return FuelEvent(
            slot_id=slot,
            driver_name=driver.name,
            fuel_liters=fuel,
            fuel_capacity=capacity,
            fuel_percent=round(percent, 1),
            consumption_per_lap=round(consumption, 1),
            laps_left=round(laps_left, 1),
            seconds_left=seconds_left,
            predicted_stop_lap=int(driver.laps_completed + laps_left) if consumption > 0 else 0,
            scheduled_stops=driver.scheduled_stops,
            is_critical=percent < self._low_fuel_percent or (consumption > 0 and laps_left < self._low_fuel_laps),
            race_time=game_state.game_time,
        )

    def analyze(self, game_state: GameState) -> List[FuelEvent]:
        """Process the latest game state and return any new events."""
        if game_state is None:
            return []

        for slot_id in game_state.slot_resets:
            self.reset_driver(slot_id)

        events: List[FuelEvent] = []
        now = time.time()

        for driver in game_state.drivers:
            if driver is None or driver.id < 0:
                continue
            slot = driver.id
            if (not self._valid_fuel(driver) or driver.is_pitting
                    or driver.in_garage_stall or driver.is_pace_car
                    or driver.pit_state in (2, 3, 4) or driver.status in (2, 3)):
                self.reset_driver(slot)
                continue

            laps = driver.laps_completed
            fuel = driver.fuel_liters
            prev_laps = self._last_laps.get(slot)
            prev_fuel = self._last_fuel.get(slot, fuel)
            if prev_laps is not None and (laps < prev_laps or fuel > prev_fuel + 1.0):
                self.reset_driver(slot)
                prev_laps = None
            if prev_laps is None:
                self._last_laps[slot] = laps
            elif laps != prev_laps:
                # The first crossing seeds the boundary; only subsequent full
                # laps may produce a consumption estimate.
                if laps == prev_laps + 1 and slot in self._last_fuel:
                    consumed = prev_fuel - fuel
                    if consumed > 0.05:
                        avg = self._consumption.get(slot, 0.0)
                        self._consumption[slot] = (avg + consumed) / 2 if avg > 0 else consumed
                else:
                    self._consumption.pop(slot, None)
                self._last_laps[slot] = laps
                self._last_fuel[slot] = fuel

            snapshot = self.get_snapshot(driver, game_state)
            if snapshot is None or not snapshot.is_critical:
                self._last_critical[slot] = False
                continue

            # Cooldown and false-positive guard: only re-arm after non-critical.
            if self._last_critical.get(slot, False):
                continue
            if now - self._last_event_time.get(slot, 0.0) < self._cooldown:
                continue

            self._last_critical[slot] = True
            self._last_event_time[slot] = now
            events.append(snapshot)
            for cb in self._listeners:
                try:
                    cb(snapshot)
                except Exception as e:
                    logger.error(f"[FuelMonitor] Listener error: {e}")
        return events