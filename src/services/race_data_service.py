"""Race Data Service"""
import threading
import time
import copy
from typing import Optional, List, Callable
from loguru import logger

from models.race_car import RaceCar
from models.driver_standing import DriverStanding
from models.session_info import SessionInfo
from models.class_mapper import ClassMapper
from services.lmu_client import LmuClient
from services.session_readiness import SessionReadiness


class RaceDataService:
    """Service for managing race data from LMU"""
    
    def __init__(self, client: LmuClient):
        self._client = client
        
        # Cached data
        self._latest_cars: List[RaceCar] = []
        self._latest_standings: List[DriverStanding] = []
        self._session_info: Optional[SessionInfo] = None
        self._last_update: float = 0
        self._last_rest_session_update: Optional[float] = None
        self._transition_guard = False
        self._readiness = SessionReadiness()
        
        # Thread safety
        self._lock = threading.Lock()
        
        # Cached sorted standings (avoid re-sorting on every call)
        self._sorted_standings: List[DriverStanding] = []
        self._standings_dirty = True
        
        # Callbacks
        self._on_update_callbacks: List[Callable[[], None]] = []
        self._training_observer = None
        self._source_comparison = None
        self._last_source_comparison = None
        
        # Update thread
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lifecycle_lock = threading.Lock()
    
    def enable_transition_guard(self):
        with self._lock:
            self._transition_guard = True
            self._readiness = SessionReadiness()

    def automatic_control_allowed(self):
        with self._lock:
            return not self._transition_guard or (self._running and self._readiness.ready(time.monotonic()))

    def get_control_snapshot(self):
        """One coherent cached pair; None selects the legacy/DEMO path.

        The live guard never returns the old board as eligible during recovery.
        No REST request is made by this accessor.
        """
        with self._lock:
            if not self._transition_guard:
                return None
            if not self._running or not self._readiness.ready(time.monotonic()):
                return [], None
            return list(self._latest_cars), self._session_info

    def get_narrator_snapshot(self):
        """One paired, fresh REST frame for the read-only local narrator."""
        with self._lock:
            now = time.monotonic()
            if (not self._transition_guard or not self._running
                    or not self._readiness.ready(now)):
                return None
            return (self._readiness.generation, now - self._readiness.last_good,
                    self._session_info, list(self._latest_standings))

    def control_generation(self):
        with self._lock:
            return self._readiness.generation if self._transition_guard else None

    def add_update_handler(self, callback: Callable[[], None]):
        """Add handler for data updates"""
        self._on_update_callbacks.append(callback)
    
    def set_training_observer(self, observer):
        """Optional observer of fresh, paired REST frames on the existing worker."""
        self._training_observer = observer

    def set_source_comparison(self, provider):
        """Shadow comparison only; never replace the authoritative REST pair."""
        self._source_comparison = provider
        self._last_source_comparison = None

    def _compare_sources(self, standings, session):
        if self._source_comparison is None:
            return
        now = time.monotonic()
        if self._last_source_comparison is not None and now-self._last_source_comparison < 10:
            return
        self._last_source_comparison = now
        try:
            from services.shm_rest_comparison import compare_sources
            from incidents.diagnostics import shared_diagnostics
            result = compare_sources(standings, session, self._source_comparison())
            shared_diagnostics().record('shm_rest_comparison', **result)
        except Exception as exc:
            logger.debug('[RaceData] Source comparison unavailable: {}', type(exc).__name__)

    def start(self):
        """Start the race data service."""
        with self._lifecycle_lock:
            if self._running:
                return
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("Previous race data worker has not stopped")
            self._stop_event.clear()
            with self._lock:
                self._last_rest_session_update = None
                self._readiness.invalidate()
            self._running = True
            self._thread = threading.Thread(target=self._update_loop, daemon=True)
            self._thread.start()
        logger.info("[RaceData] Started")

    def stop(self):
        """Stop the worker without allowing overlapping restarts."""
        with self._lifecycle_lock:
            self._running = False
            self._stop_event.set()
            worker = self._thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=2)
        with self._lifecycle_lock:
            if worker is not None and self._thread is worker:
                if worker.is_alive():
                    logger.warning("[RaceData] Worker still stopping")
                    return
                self._thread = None
        logger.info("[RaceData] Stopped")

    def _update_loop(self):
        """Main update loop (single REST call, derive both models)"""
        consecutive_failures = 0
        while self._running:
            try:
                standings = self._client.get_standings()
                if self._stop_event.is_set():
                    break
                session = self._client.get_session_info()
                if self._stop_event.is_set():
                    break

                with self._lock:
                    self._readiness.observe(session, bool(standings), time.monotonic())
                    if standings:
                        # Both models are already freshly allocated by REST.
                        # In guarded live mode publish new objects instead of
                        # mutating objects held by an in-flight decision.
                        cars = [s.to_race_car() for s in standings]
                        if self._transition_guard:
                            self._latest_standings = list(standings)
                            self._latest_cars = cars
                        else:
                            self._update_standings_inplace(standings)
                            self._update_cars_inplace(cars)
                        self._standings_dirty = True
                    
                    if session is not None:
                        self._session_info = session
                        self._last_rest_session_update = time.monotonic()
                
                self._compare_sources(standings, session)
                observer = self._training_observer
                if observer is not None:
                    try:
                        observer(cars if standings and session is not None else [], session)
                    except Exception as e:
                        logger.warning(f"[RaceData] Training observer error: {e}")

                # Notify callbacks (outside lock)
                for callback in self._on_update_callbacks:
                    try:
                        callback()
                    except Exception as e:
                        logger.error(f"[RaceData] Callback error: {e}")
                
                # Normal live polling remains 2 Hz. Back off only when a
                # complete pair cannot be obtained (menus/loading/disconnect).
                if standings and session is not None:
                    consecutive_failures = 0
                else:
                    consecutive_failures = min(3, consecutive_failures + 1)
                self._stop_event.wait(min(2.0, 0.5 * (2 ** consecutive_failures)))
                
            except Exception as e:
                with self._lock:
                    self._readiness.invalidate()
                logger.error(f"[RaceData] Update error: {e}")
                if self._training_observer is not None:
                    try:
                        self._training_observer([], None)
                    except Exception:
                        pass
                consecutive_failures = min(3, consecutive_failures + 1)
                self._stop_event.wait(min(2.0, 0.5 * (2 ** consecutive_failures)))
    
    def _update_cars_inplace(self, new_cars: List[RaceCar]):
        """Update existing cars in-place instead of replacing"""
        if not new_cars:
            return
        
        # Create index of new cars by slot_id
        new_index = {car.slot_id: car for car in new_cars}
        
        # Update existing cars or add new ones
        if not self._latest_cars:
            self._latest_cars = copy.copy(new_cars)
        else:
            existing_index = {car.slot_id: i for i, car in enumerate(self._latest_cars)}
            
            for new_car in new_cars:
                slot_id = new_car.slot_id
                if slot_id in existing_index:
                    # Update existing car in-place
                    existing_car = self._latest_cars[existing_index[slot_id]]
                    self._copy_car_data(existing_car, new_car)
                else:
                    # Add new car
                    self._latest_cars.append(new_car)
            
            # Remove cars that are no longer in new data
            self._latest_cars = [c for c in self._latest_cars if c.slot_id in new_index]
    
    def _update_standings_inplace(self, new_standings: List[DriverStanding]):
        """Update existing standings in-place instead of replacing"""
        if not new_standings:
            return
        
        # Create index of new standings by slot_id
        new_index = {s.slot_id: s for s in new_standings}
        
        if not self._latest_standings:
            self._latest_standings = copy.copy(new_standings)
        else:
            existing_index = {s.slot_id: i for i, s in enumerate(self._latest_standings)}
            
            for new_standing in new_standings:
                slot_id = new_standing.slot_id
                if slot_id in existing_index:
                    # Update existing standing in-place
                    existing = self._latest_standings[existing_index[slot_id]]
                    self._copy_standing_data(existing, new_standing)
                else:
                    # Add new standing
                    self._latest_standings.append(new_standing)
            
            # Remove standings that are no longer in new data
            self._latest_standings = [s for s in self._latest_standings if s.slot_id in new_index]
    
    def _copy_car_data(self, existing: RaceCar, new: RaceCar):
        """Copy data from new car to existing car"""
        for field in ['car_position', 'is_player', 'driver_name', 'car_class_raw', 'position', 'laps_completed', 
                      'last_lap_time', 'best_lap_time', 'lap_distance', 'sector', 
                      'pitting', 'penalties', 'vehicle_name', 'vehicle_filename',
                      'team_name', 'pit_stop_count', 'stint_laps', 'speed',
                      'time_behind_leader', 'time_behind_next', 'lap_delta',
                      'position_change', 'finish_status', 'fuel_fraction',
                      'tire_compound_front', 'tire_compound_rear',
                      'pit_status', 'in_garage_stall', 'position_in_class',
                      'disconnected', 'suspended', 'driver_status', 'car_number',
                      'battery_percent', 'battery_value', 'max_battery',
                      'laps_behind_next', 'laps_behind_leader',
                      'laps_behind_class_leader', 'time_behind_class_leader', 've_fraction', 've_available',
                      'estimated_lap_time', 'time_into_lap', 'current_sector_time_1', 'current_sector_time_2']:
            if hasattr(new, field):
                setattr(existing, field, getattr(new, field))
        # Recompute derived fields (staleness from in-place copy, H3)
        existing._car_class = existing._normalize_class(existing.car_class_raw)
        existing._pit_state = existing._determine_pit_state()
    
    def _copy_standing_data(self, existing: DriverStanding, new: DriverStanding):
        """Copy data from new standing to existing standing"""
        for field in ['car_position', 'is_player', 'driver_name', 'car_class', 'position', 'laps_completed',
                      'last_lap_time', 'best_lap_time', 'lap_distance', 'sector',
                      'pitting', 'penalties', 'vehicle_name', 'vehicle_filename',
                      'team_name', 'pit_stop_count', 'stint_laps', 'speed',
                      'tire_compound_name_front', 'tire_compound_name_rear',
                      'fuel_fraction', 'time_behind_leader', 'time_behind_next',
                      'lap_delta', 'position_change', 'finish_status',
                      'position_in_class', 'steam_id', 'car_number', 'has_focus',
                      'in_control', 'pit_status', 'in_garage_stall',
                      'laps_behind_next', 'laps_behind_leader', 'time_behind_leader',
                      'time_behind_next', 'speed', 'fuel_available', 'battery_available',
                      'battery_percent', 'battery_value', 'max_battery',
                      'best_sector_time_1', 'last_sector_time_2',
                      'forced_pit_stop', 'under_yellow', 'disconnected', 'suspended',
                      'actual_tyre_compound', 'tire_temp_front', 'tire_temp_rear',
                      'tire_pressure_front', 'tire_pressure_rear',
                      'tire_wear_front', 'tire_wear_rear',
                      'laps_behind_class_leader', 'time_behind_class_leader', 've_fraction', 've_available',
                      'estimated_lap_time', 'time_into_lap', 'current_sector_time_1', 'current_sector_time_2']:
            if hasattr(new, field):
                setattr(existing, field, getattr(new, field))
        # Recompute derived fields (staleness from in-place copy, H3)
        existing._car_class_order = ClassMapper.get_order(existing.car_class)
        existing._dorsal = existing._extract_dorsal()
    
    def get_latest_race_data(self) -> List[RaceCar]:
        """Get latest race data (thread-safe)"""
        with self._lock:
            return copy.copy(self._latest_cars)
    
    def get_latest_standings(self) -> List[DriverStanding]:
        """Get latest standings ordered by class, with real position tracked (thread-safe, cached)"""
        with self._lock:
            if not self._latest_standings:
                return []
            if self._standings_dirty:
                self._sorted_standings = sorted(
                    self._latest_standings,
                    key=lambda s: (s.car_class_order, s.position)
                    # Mantiene posición original del API en cada DriverStanding.position
                )
                self._standings_dirty = False
            return copy.copy(self._sorted_standings)
    
    def get_session_info(self) -> Optional[SessionInfo]:
        """Get current session info (thread-safe)"""
        with self._lock:
            return self._session_info
    
    def is_rest_session_fresh(self, max_age_seconds: float = 3.0) -> bool:
        """Whether the latest successful REST session poll is still recent."""
        with self._lock:
            updated = self._last_rest_session_update
            return self._running and updated is not None and (
                time.monotonic() - updated <= max_age_seconds
            )

    def get_latest_session_info(self) -> Optional[SessionInfo]:
        """Alias for get_session_info"""
        return self.get_session_info()
    
    def get_car_by_slot(self, slot_id: int) -> Optional[RaceCar]:
        """Get car by slot ID (thread-safe)"""
        with self._lock:
            for car in self._latest_cars:
                if car.slot_id == slot_id:
                    return car
            return None
    
    def get_standings_by_class(self, car_class: str) -> List[DriverStanding]:
        """Get standings filtered by car class (thread-safe)"""
        with self._lock:
            return [s for s in self._latest_standings if s.car_class == car_class]
    
    def get_leader(self) -> Optional[RaceCar]:
        """Get race leader (thread-safe)"""
        with self._lock:
            for car in self._latest_cars:
                if car.position == 1:
                    return car
            return None
    
    def get_focused_car(self) -> Optional[RaceCar]:
        """Use the same observed focus as the narrator, never a speculative camera cut."""
        with self._lock:
            if self._transition_guard:
                if not self._running or not self._readiness.ready(time.monotonic()):
                    return None
                marked = [s for s in self._latest_standings
                          if s.is_focused is True or s.has_focus is True]
                if len(marked) != 1 or marked[0].disconnected or marked[0].suspended:
                    return None
                return next((car for car in self._latest_cars if car.slot_id == marked[0].slot_id), None)
        # Legacy and mock sources do not publish validated frame pairs.
        focused_slot = self._client.last_focused_slot_id
        if focused_slot is not None and focused_slot >= 0:
            return self.get_car_by_slot(focused_slot)
        return None
    
    def update_session_info(self, session: SessionInfo):
        """Update session info (thread-safe)"""
        with self._lock:
            self._session_info = session
        logger.debug(f"[RaceData] Session updated: {session.session}")
