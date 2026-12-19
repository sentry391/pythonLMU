"""
Driver Autopilot Core - Base class for both standard and ML versions

This module contains the base class with shared logic for driver autopilots.
"""

import random
import threading
from datetime import datetime
from typing import List, Callable, Optional, Dict, Any
from loguru import logger

from models.race_car import RaceCar, CarClass
from autopilot.class_position_scoring import position_metrics, sporting_position_score
from incidents.models import Incident
from services.lmu_client import LmuClient
from services.race_data_service import RaceDataService
from services.pinned_car_service import PinnedCarService
from autopilot.race_data_buffer import RaceDataBuffer, RaceDataProducer

# Try to import enhanced components
try:
    from autopilot.race_phase_calculator import RacePhaseCalculator, RacePhase
    from autopilot.battle_tracker import BattleTracker
    from autopilot.class_focus_tracker import ClassFocusTracker
    from autopilot.overtake_predictor import OvertakePredictor
    from autopilot.autopilot_settings import AutopilotSettings, AutopilotMode
    ENHANCED_AVAILABLE = True
except ImportError as e:
    ENHANCED_AVAILABLE = False
    RacePhase = None
    logger.warning(f"[DriverAutopilotCore] Enhanced components not available: {e}")


class DriverAutopilotCore:
    """
    Base class with shared autopilot logic for both standard and ML versions.
    
    This class contains:
    - Common state management
    - Proximity and position scoring
    - Change decision logic
    - Focus management
    - Callback handling
    - Thread-safe data buffer for producer-consumer pattern
    """
    
    def __init__(
        self,
        client: LmuClient,
        race_data: RaceDataService,
        pinned_car_service: PinnedCarService,
        interval: int = 10,
        use_enhanced: bool = True,
        data_buffer_max_age_ms: float = 1000.0,
        data_poll_interval_ms: float = 500.0
    ):
        """
        Initialize the driver autopilot core.
        
        Args:
            client: LMU client for API calls
            race_data: Race data service
            pinned_car_service: Pinned car service
            interval: Default focus interval in seconds
            use_enhanced: Whether to use enhanced features
            data_buffer_max_age_ms: Max age of data in buffer before considered stale
            data_poll_interval_ms: Polling interval for data producer thread
        """
        self._client = client
        self._race_data = race_data
        self._pinned_car = pinned_car_service
        self._interval = interval
        self._use_enhanced = use_enhanced and ENHANCED_AVAILABLE
        
        # Thread-safe data buffer (Producer-Consumer pattern)
        self._data_buffer = RaceDataBuffer(max_age_ms=data_buffer_max_age_ms)
        self._data_producer = RaceDataProducer(
            buffer=self._data_buffer,
            race_data_service=race_data,
            poll_interval_ms=data_poll_interval_ms
        )
        
        # Enhanced components
        if self._use_enhanced:
            try:
                self._phase_calculator = RacePhaseCalculator()
                self._battle_tracker = BattleTracker()
                self._class_focus_tracker = ClassFocusTracker()
                self._overtake_predictor = OvertakePredictor()
                self._settings = AutopilotSettings()
            except Exception as e:
                logger.warning(f"[DriverAutopilotCore] Failed to initialize enhanced components: {e}")
                self._phase_calculator = None
                self._battle_tracker = None
                self._class_focus_tracker = None
                self._overtake_predictor = None
                self._settings = None
                self._use_enhanced = False
        else:
            self._phase_calculator = None
            self._battle_tracker = None
            self._class_focus_tracker = None
            self._overtake_predictor = None
            self._settings = None
        
        # State
        self._active = False
        self._random_mode = False
        self._random_interval = (8, 15)
        self._last_focus_slot: Optional[int] = None
        self._focus_change_count = 0
        self._last_focus_change_time = datetime.now()
        self._current_focus_car: Optional[RaceCar] = None
        
        # Callbacks
        self._focus_changed_callbacks: List[Callable[[RaceCar], None]] = []
        self._incident_detected_callbacks: List[Callable[[Incident], None]] = []
        self._on_overtake_callbacks: List[Callable[[int, int, str, str], None]] = []
        
        # Thread
        self._thread: Optional[threading.Thread] = None
        
        logger.info(f"[DriverAutopilotCore] Initialized (enhanced: {self._use_enhanced})")
    
    # ============== PROPERTIES ==============
    
    @property
    def is_active(self) -> bool:
        return self._active
    
    @property
    def is_random_mode_enabled(self) -> bool:
        return self._random_mode
    
    @property
    def last_focus_slot(self) -> Optional[int]:
        return self._last_focus_slot
    
    @property
    def current_focus_car(self) -> Optional[RaceCar]:
        return self._current_focus_car
    
    @property
    def settings(self) -> dict:
        return {
            "mode": getattr(self, '_mode', "TopBattle"),
            "interval": self._interval,
            "random_mode": self._random_mode,
            "use_enhanced": self._use_enhanced
        }
    
    # ============== BUFFERED DATA ACCESS ==============
    
    def get_cars_from_buffer(self) -> List[RaceCar]:
        """
        Get latest cars from thread-safe buffer.
        
        This is the preferred method for child classes to access race data,
        as it decouples decision making from network latency.
        
        Returns:
            List of RaceCar objects, or empty list if no fresh data
        """
        getter = getattr(getattr(self, "_race_data", None), "get_control_snapshot", None)
        pair = getter() if callable(getter) else None
        if isinstance(pair, tuple) and len(pair) == 2:
            return pair[0]
        cars = self._data_buffer.read_cars()
        if cars:
            return cars
        
        # Fallback to live race data service when the buffer has no fresh data
        race_data = getattr(self, "_race_data", None)
        if race_data is not None:
            try:
                cars = race_data.get_latest_race_data()
            except Exception as e:
                logger.warning(f"[DriverAutopilotCore] Fallback race data failed: {e}")
                return []
        return cars if cars else []
    
    def get_session_info_from_buffer(self):
        """Get latest session info from buffer."""
        getter = getattr(getattr(self, "_race_data", None), "get_control_snapshot", None)
        pair = getter() if callable(getter) else None
        if isinstance(pair, tuple) and len(pair) == 2:
            return pair[1]
        return self._data_buffer.read_session_info()
    
    @property
    def buffer_is_fresh(self) -> bool:
        """Check if buffer has fresh data."""
        return self._data_buffer.is_fresh
    
    @property
    def buffer_age_ms(self) -> float:
        """Get age of buffer data in milliseconds."""
        return self._data_buffer.age_ms
    
    @property
    def data_producer_active(self) -> bool:
        """Check if data producer is running."""
        return self._data_producer.is_running
    
    # ============== CALLBACK METHODS ==============
    
    def on_focus_changed(self, callback: Callable[[RaceCar], None]):
        """Register callback for focus change events."""
        self._focus_changed_callbacks.append(callback)
    
    def on_incident_detected(self, callback: Callable[[Incident], None]):
        """Register callback for incident detection."""
        self._incident_detected_callbacks.append(callback)
    
    def on_overtake(self, callback: Callable[[int, int, str, str], None]):
        """Register callback for overtakes."""
        self._on_overtake_callbacks.append(callback)
    
    # ============== PUBLIC METHODS ==============
    
    def start(self):
        """Start the autopilot (to be overridden by child classes)."""
        if self._active:
            return
        
        self._data_producer.start()
        
        self._active = True
        logger.info(f"[{self.__class__.__name__}] Started (data buffer active)")
    
    def stop(self):
        """Stop the autopilot."""
        self._active = False
        
        self._data_producer.stop()
        
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None
        
        self._data_buffer.clear()
        logger.info(f"[{self.__class__.__name__}] Stopped")
    
    def toggle_random_mode(self) -> bool:
        """Toggle random mode."""
        self._random_mode = not self._random_mode
        logger.info(f"[{self.__class__.__name__}] Random mode: {self._random_mode}")
        return self._random_mode
    
    def notify_manual_focus_change(self, slot_id: int, car: RaceCar):
        """Notify autopilot of manual focus change."""
        self._last_focus_slot = slot_id
        self._current_focus_car = car
        self._last_focus_change_time = datetime.now()
        self.current_focus_interest = None
        self._focus_change_count += 1
        
        if self._focus_change_count >= 3:
            self._focus_change_count = 0
    
    # ============== SCORING METHODS ==============
    
    def _calculate_proximity_score(self, car: RaceCar, cars: List[RaceCar]) -> float:
        """Calculate proximity score based on gaps."""
        gap_front = car.time_behind_next if car.time_behind_next else 0
        
        # Find car behind
        gap_rear = 0.0
        for c in cars:
            if c.position == car.position + 1:
                gap_rear = c.time_behind_leader - car.time_behind_leader
                break
        
        closest = gap_front if gap_front > 0 else 3.0
        if gap_rear > 0:
            closest = min(closest, gap_rear)
        
        closest = min(closest, 3.0)
        return 1.0 - (closest / 3.0)
    
    def _calculate_position_score(self, car: RaceCar, cars: List[RaceCar], phase) -> float:
        """Calculate position score based on phase."""
        metrics = position_metrics(cars)
        rank, size, gap = metrics.get(car.slot_id, (
            car.position, len(cars), getattr(car, "time_behind_leader", 0) or 0
        ))
        return sporting_position_score(rank, size, gap, phase)

    def _should_change_car(
        self,
        current_car_id: int,
        best_car_id: int,
        best_score: float,
        current_score: float
    ) -> bool:
        """Determine if should change to a different car."""
        timed = DriverAutopilotCore._timed_protection_remaining(self, current_car_id)
        if timed is not None and timed > 0 and best_car_id != current_car_id:
            return False
        # Legacy callers can supply zero before any focus has been issued.
        # Once focused, car zero gets the same minimum shot as every other car.
        if current_car_id is None or (current_car_id == 0 and getattr(self, '_last_focus_slot', None) is None):
            return True
        
        if best_car_id == current_car_id:
            return False
        
        since_last_change = (datetime.now() - self._last_focus_change_time).total_seconds()
        min_stay = self._get_min_stay_time()
        random_active = self._random_mode and getattr(getattr(self, '_mode', None), 'value', None) != 'AutoSession'
        if timed is None and current_score > 0 and not random_active:
            min_stay = max(min_stay, self._sporting_shot_minimum(current_car_id))
        
        if since_last_change < min_stay:
            return False
        
        base_ratio = self._get_change_ratio()
        ratio = best_score / max(current_score, 0.001)
        
        should_change = ratio > base_ratio
        
        if should_change:
            logger.info(f"[{self.__class__.__name__}] CHANGE: ratio={ratio:.2f} threshold={base_ratio:.2f}")
        
        return should_change
    
    def _timed_protection_remaining(self, slot):
        tracker = getattr(self, "_timed_shot_tracker", None)
        if tracker is None:
            return None
        return tracker.remaining(slot)

    def sporting_replay_protection_remaining(self) -> float:
        """Remaining protection of the current live sporting shot, in seconds."""
        slot = self.last_focus_slot
        if not self.is_active or slot is None or slot < 0:
            return 0.0
        timed = DriverAutopilotCore._timed_protection_remaining(self, slot)
        if timed is not None:
            return timed
        elapsed = max(0.0, (datetime.now() - self._last_focus_change_time).total_seconds())
        if elapsed >= 24.0:
            return 0.0
        return max(0.0, self._sporting_shot_minimum(slot) - elapsed)

    def _sporting_shot_minimum(self, slot_id: int) -> float:
        """Protect a developing sporting story without holding a shot forever."""
        if not self._use_enhanced:
            return 0.0
        minimum = 0.0
        if self._battle_tracker:
            pack_size = getattr(self._battle_tracker, 'get_pack_size', None)
            if callable(pack_size) and pack_size(slot_id) >= 3:
                minimum = 18.0
            battle = self._battle_tracker.get_battle_for_car(slot_id)
            if battle and battle.is_active:
                minimum = max(minimum, 16.0 if battle.is_intense else 12.0)
                cars = self.get_cars_from_buffer()
                metrics = position_metrics(cars)
                ranks = [metrics.get(participant, (0, 0, 0))[0]
                         for participant in (battle.car1_id, battle.car2_id)]
                if (sorted(ranks) == [1, 2]
                        and battle.car1_class == battle.car2_class
                        and battle.car1_class):
                    minimum = max(minimum, 24.0)
        if self._overtake_predictor:
            for prediction in self._overtake_predictor.get_imminent_overtakes():
                if slot_id in (prediction.chaser_id, prediction.leader_id):
                    minimum = max(minimum, 20.0)
                    break
        return minimum

    def _get_min_stay_time(self) -> float:
        """Get minimum stay time based on phase."""
        if not self._use_enhanced or not self._phase_calculator:
            return 4.0
        
        try:
            phase = self._phase_calculator.current_phase
            if phase and hasattr(phase, 'value'):
                phase_name = phase.value
                if phase_name == "Start":
                    return 2.0
                elif phase_name == "MidRace":
                    return 4.0
                elif phase_name == "ClosingLaps":
                    return 6.0
                elif phase_name == "Finish":
                    return 10.0
        except Exception:
            pass
        
        return 4.0
    
    def _get_change_ratio(self) -> float:
        """Get change ratio threshold based on phase."""
        if not self._use_enhanced or not self._phase_calculator:
            return 1.20
        
        try:
            phase = self._phase_calculator.current_phase
            if phase and hasattr(phase, 'value'):
                phase_name = phase.value
                if phase_name == "Start":
                    return 1.10
                elif phase_name == "MidRace":
                    return 1.25
                elif phase_name == "ClosingLaps":
                    return 1.15
                elif phase_name == "Finish":
                    return 1.30
        except Exception:
            pass
        
        return 1.20
    
    def _get_next_interval(self) -> float:
        """Get next interval based on mode."""
        if self._random_mode and getattr(getattr(self, '_mode', None), 'value', None) != 'AutoSession':
            return random.randint(*self._random_interval)
        return self._interval
    
    # ============== FOCUS METHODS ==============
    
    def _focus_on_car(self, slot_id: int):
        """Focus on a specific car."""
        previous_class = None
        if self._current_focus_car and hasattr(self._current_focus_car, 'car_class_raw'):
            previous_class = self._current_focus_car.car_class_raw
        
        success = self._client.focus_driver(slot_id)
        if success:
            self._last_focus_slot = slot_id
            self._last_focus_change_time = datetime.now()
            car = self._race_data.get_car_by_slot(slot_id)
            if car:
                self._current_focus_car = car
                
                # Update class focus tracker
                if self._use_enhanced and self._class_focus_tracker:
                    new_class = car.car_class_raw if hasattr(car, 'car_class_raw') else None
                    self._class_focus_tracker.on_focus_changed(new_class, previous_class)
                
                self._notify_focus_change(car)
                
                if self._use_enhanced:
                    phase_name = "Unknown"
                    if self._phase_calculator:
                        try:
                            phase_name = self._phase_calculator.current_phase.value
                        except Exception:
                            pass
                    logger.info(f"[{self.__class__.__name__}] Focus: {car.driver_name} ({car.car_class}) Phase: {phase_name}")
    
    def _notify_focus_change(self, car: RaceCar):
        """Notify focus change callbacks."""
        for callback in self._focus_changed_callbacks:
            try:
                callback(car)
            except Exception as e:
                logger.error(f"[DriverAutopilot] Focus callback error: {e}")
    
    # ============== HELPER METHODS ==============
    
    def _filter_problematic_cars(self, cars: List[RaceCar]) -> List[RaceCar]:
        """Filter out problematic cars."""
        return [c for c in cars if not c.is_problematic]
    
    def _get_class_adjustment(self, car: RaceCar) -> float:
        """Get class compensation adjustment."""
        if not self._use_enhanced or not self._class_focus_tracker:
            return 0.0
        
        try:
            car_class_str = car.car_class.value if hasattr(car.car_class, 'value') else str(car.car_class)
            return self._class_focus_tracker.get_adjustment(car_class_str)
        except Exception:
            return 0.0
    
    def _update_phase_and_battles(self, cars: List[RaceCar]):
        """Update phase and battle tracking."""
        if not self._use_enhanced:
            return
        
        try:
            session_info = self.get_session_info_from_buffer()
            if self._phase_calculator:
                self._phase_calculator.update_phase(cars, session_info)
            if self._battle_tracker:
                self._battle_tracker.update_battles(cars)
        except Exception as e:
            logger.debug(f"[DriverAutopilot] Update phase/battle error: {e}")
    
    # ============== METHODS FOR CHILD CLASSES ==============
    
    def _calculate_score(self, car: RaceCar) -> float:
        """
        Calculate priority score for a car.
        To be overridden by child classes.
        """
        raise NotImplementedError("Child classes must implement _calculate_score")
    
    def _select_candidate(self):
        """
        Select best candidate to focus on.
        To be overridden by child classes.
        """
        raise NotImplementedError("Child classes must implement _select_candidate")
    
    def get_top_candidates_with_score(self) -> List:
        """
        Get top candidates with scores.
        To be overridden by child classes.
        """
        raise NotImplementedError("Child classes must implement get_top_candidates_with_score")


# Module exports
__all__ = ['DriverAutopilotCore']
