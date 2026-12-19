"""Camera Autopilot - Automatic camera selection"""
import random
import threading
import time
from typing import List, Optional, Dict, Any
from loguru import logger
from datetime import datetime

from models.race_car import RaceCar, CarClass
from models.camera_type import Cameras
from autopilot.autopilot_settings import AutopilotMode
from services.lmu_client import LmuClient
from services.race_data_service import RaceDataService
from core.event_bus import EventType

# Try to import learning components
try:
    from core.feature_extractor import FeatureExtractor, RaceState
    from core.feedback_evaluator import FeedbackEvaluator
    from core.learning_engine import LearningEngine
    LEARNING_AVAILABLE = True
except ImportError:
    LEARNING_AVAILABLE = False
    FeatureExtractor = None
    FeedbackEvaluator = None
    LearningEngine = None


class CameraAutopilot:
    """Automatic camera selection for broadcasting (C# style)"""
    
    # Camera presets (single source of truth: models.camera_type.Cameras.ALL)
    AVAILABLE_CAMERAS = list(Cameras.ALL)
    
    # Camera priorities for different situations
    # Rare cameras: Persecucion - only CIRCUITO and Piloto should be common
    PRIORITIES = {
        "race_leader": ["CIRCUITO", "Piloto", "SWINGMAN"],
        "battle": ["CIRCUITO", "Piloto", "SWINGMAN"],
        "pit_stop": ["PITSTOP"],
        "incident": ["CIRCUITO", "SWINGMAN"],  # Swingman preferred for incidents
        "fcy": ["CIRCUITO"],
        "default": ["CIRCUITO", "Piloto", "SWINGMAN"]
    }
    
    def __init__(
        self, 
        client: LmuClient,
        race_data: RaceDataService,
        driver_autopilot=None,
        switch_interval: int = 15,
        learning_enabled: bool = True,
        ml_confidence_threshold: float = 0.5
    ):
        self._client = client
        self._race_data = race_data
        self._driver_autopilot = driver_autopilot
        self._switch_interval = switch_interval
        self._min_switch_cooldown = 8.0
        
        # Learning configuration
        self._learning_enabled = learning_enabled and LEARNING_AVAILABLE
        self._ml_confidence_threshold = ml_confidence_threshold
        
        # Learning components
        if self._learning_enabled:
            try:
                self._feature_extractor = FeatureExtractor()
                self._feedback_evaluator = FeedbackEvaluator()
                self._learning_engine = LearningEngine(
                    max_memory=2000,
                    model_dir="models/camera"
                )
                logger.info("[CameraAutopilot] Learning enabled")
            except Exception as e:
                logger.error(f"[CameraAutopilot] Failed to initialize learning: {e}")
                self._learning_enabled = False
                self._feature_extractor = None
                self._feedback_evaluator = None
                self._learning_engine = None
        else:
            self._feature_extractor = None
            self._feedback_evaluator = None
            self._learning_engine = None
            logger.info("[CameraAutopilot] Learning disabled")
        
        # Decision tracking (for learning)
        self._current_decision: Optional[Dict[str, Any]] = None
        self._previous_cars_state: List[Dict[str, Any]] = []
        self._decision_history: List[Dict[str, Any]] = []
        self._last_evaluation_time: float = 0
        self._last_camera_change_time: float = 0
        
        # Serialize operator presets with an automatic switch already in flight.
        self.command_lock = threading.Lock()
        self._paused = False
        
        # Statistics
        self._stats = {
            'total_decisions': 0,
            'ml_decisions': 0,
            'fallback_decisions': 0,
            'avg_feedback': 0.0,
            'evaluations_done': 0
        }
        
        # C# constants - camera probabilities
        self.BASE_CIRCUIT = 90
        self.BASE_PILOT = 10
        self.GT3_CIRCUIT = 95
        self.BATTLE_PILOT_STRONG = 15
        self.BATTLE_PILOT_MEDIUM = 7

        # Configurable camera behaviour (defaults reproduce the legacy logic so
        # existing installs behave identically until the operator overrides).
        self._available_cameras_override: Optional[List[str]] = None
        self._camera_roles = {
            "circuito": "CIRCUITO",
            "piloto": "Piloto",
            "swingman": "SWINGMAN",
            "pitstop": "PITSTOP",
        }
        self._probabilities = {
            "battle_pilot_close_gap": 0.5,
            "battle_swingman_far_gap": 1.0,
            "battle_swingman_close": 25.0,
            "battle_swingman_far": 15.0,
            "incident_swingman": 70.0,
            "default_swingman": 10.0,
        }
        
        # Random for camera selection
        self._random = random.Random()
        
        # State
        self._active = False
        self._current_camera = "CIRCUITO"  # Default camera (LMU standard)
        self._camera_view_known = True
        self._last_switch_time = datetime.now()
        self._pending_camera = None
        self._pending_camera_count = 0
        self._is_full_course_yellow = False
        self._impact_detected = False
        self._last_impact_time = 0
        self._track_limit_detected = False
        self._last_track_limit_time = 0
        self._track_limit_slot = 0
        self._fuel_low_detected = False
        self._last_fuel_low_time = 0
        self._fuel_low_slot = 0
        
        # Focused car tracking
        self._current_car: Optional[RaceCar] = None
        
        logger.info("[CameraAutopilot] Initialized (learning: {})".format(
            "enabled" if self._learning_enabled else "disabled"
        ))
        
        # Subscribe to driver autopilot focus changes
        if driver_autopilot and hasattr(driver_autopilot, 'on_focus_changed'):
            driver_autopilot.on_focus_changed(self._on_focus_changed)
        
        # Subscribe to accidents via event bus (always dispatched, no gate)
        if (driver_autopilot
                and hasattr(driver_autopilot, '_event_bus')
                and hasattr(driver_autopilot._event_bus, 'subscribe')):
            driver_autopilot._event_bus.subscribe(
                EventType.ACCIDENT_DETECTED, self._on_accident_event
            )
            # Track limits + fuel warnings (same bus)
            driver_autopilot._event_bus.subscribe(
                EventType.CUTS_CHANGED, self._on_track_limit_event
            )
            driver_autopilot._event_bus.subscribe(
                EventType.PENALTY_CHANGED, self._on_track_limit_event
            )
            driver_autopilot._event_bus.subscribe(
                EventType.FUEL_LOW, self._on_fuel_low_event
            )
        
        # Task
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._focus_wakeup = threading.Event()
        self._focus_request_lock = threading.Lock()
        self._focus_request = None
        
        logger.info("[CameraAutopilot] Initialized with C# style probabilities")
    
    @property
    def is_active(self) -> bool:
        return self._active
    
    def is_paused(self) -> bool:
        """Check if autopilot is temporarily paused (for replays)"""
        return getattr(self, '_paused', False)
    
    def pause(self):
        """Temporarily pause the autopilot (e.g., during replays)"""
        self._paused = True
        logger.info("[CameraAutopilot] Paused")
    
    def resume(self):
        """Resume the autopilot after pause"""
        with self._focus_request_lock:
            self._focus_request = None
        self._camera_view_known = False
        self._paused = False
        self._focus_wakeup.set()
        logger.info("[CameraAutopilot] Resumed")
    
    @property
    def current_camera(self) -> str:
        return self._current_camera
    
    def set_switch_interval(self, seconds: float):
        """Set the base switch interval."""
        self._switch_interval = max(2.0, min(30.0, float(seconds)))
    
    def get_switch_interval(self) -> float:
        """Get the base switch interval."""
        return float(self._switch_interval)
    
    def set_min_switch_cooldown(self, seconds: float):
        """Set minimum seconds between camera switches."""
        self._min_switch_cooldown = max(5.0, min(30.0, float(seconds)))
    
    def get_min_switch_cooldown(self) -> float:
        """Get minimum seconds between camera switches."""
        return float(self._min_switch_cooldown)
    
    @classmethod
    def get_available_cameras(cls) -> List[str]:
        """Get list of available camera names (class default)."""
        return [c.name for c in cls.AVAILABLE_CAMERAS]

    def set_available_cameras(self, camera_names) -> None:
        """Override the camera list used by the UI/get_cameras()."""
        if isinstance(camera_names, (list, tuple, set)) and camera_names:
            self._available_cameras_override = [str(c) for c in camera_names]
        else:
            self._available_cameras_override = None

    def get_cameras(self) -> List[str]:
        """Get the effective camera list (config override when present)."""
        override = getattr(self, "_available_cameras_override", None)
        if override:
            return list(override)
        return [c.name for c in type(self).AVAILABLE_CAMERAS]

    def set_camera_roles(self, roles: Dict[str, str]) -> None:
        """Remap logical camera roles (circuito/piloto/swingman/pitstop)."""
        if not isinstance(roles, dict):
            return
        merged = dict(self._camera_roles)
        for key, value in roles.items():
            if value:
                merged[str(key).lower()] = str(value)
        self._camera_roles = merged

    def get_camera_roles(self) -> Dict[str, str]:
        """Get the logical role -> camera name map."""
        return dict(self._camera_roles)

    def set_probabilities(self, probabilities: Dict[str, float]) -> None:
        """Override situation selection probabilities / gap thresholds."""
        if not isinstance(probabilities, dict):
            return
        merged = dict(self._probabilities)
        for key, value in probabilities.items():
            try:
                merged[str(key)] = max(0.0, float(value))
            except (TypeError, ValueError):
                continue
        self._probabilities = merged

    def get_probabilities(self) -> Dict[str, float]:
        """Get current camera selection probabilities / thresholds."""
        return dict(self._probabilities)

    def _camera(self, role: str) -> str:
        """Resolve a logical camera role to the configured camera name."""
        return self._camera_roles.get(role, role)

    def _prob(self, key: str) -> float:
        """Read a configured probability / threshold value."""
        return float(self._probabilities.get(key, 0.0))
    
    def resume_after_replay(self):
        """Replay commands bypass our cached live camera state."""
        if self._active:
            return
        self._camera_view_known = False
        self.start()

    def start(self):
        """Start the camera autopilot"""
        if self._active:
            return
        
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError("Previous camera worker has not stopped")
        self._stop_event.clear()
        self._active = True
        self._last_camera_change_time = time.time()
        
        logger.info(f"[CameraAutopilot] Starting thread with interval {self._switch_interval}s")
        
        # Use learning loop if enabled
        if self._learning_enabled:
            self._thread = threading.Thread(target=self._run_loop_v2, daemon=True)
            logger.info("[CameraAutopilot] Using _run_loop_v2 (learning)")
        else:
            self._thread = threading.Thread(target=self._run_loop_sync, daemon=True)
            logger.info("[CameraAutopilot] Using _run_loop_sync (no learning)")
        
        self._thread.start()
        logger.info(f"[CameraAutopilot] Started (learning: {self._learning_enabled})")
    
    def stop(self):
        """Stop the camera autopilot"""
        if not self._active:
            return
        
        self._active = False
        self._stop_event.set()
        with self._focus_request_lock:
            self._focus_request = None
        self._focus_wakeup.set()
        # Evaluate current decision before stopping
        if self._current_decision:
            self._evaluate_current_decision()
        
        # Save models if learning enabled
        if self._learning_enabled and self._learning_engine:
            self._learning_engine.save()
        
        self._active = False
        self._stop_event.set()
        if self._thread:
            if self._thread is not threading.current_thread():
                self._thread.join(timeout=2)
            if self._thread.is_alive():
                logger.warning("[CameraAutopilot] Worker still stopping")
                return
            self._thread = None
        logger.info("[CameraAutopilot] Stopped")
    
    def _automatic_camera_allowed(self) -> bool:
        """Automatic decisions require confirmed live mode when supported."""
        gate = getattr(getattr(self, "_race_data", None), "automatic_control_allowed", None)
        if callable(gate) and not gate():
            return False
        if self._paused or (getattr(self, '_stop_event', None) is not None and self._stop_event.is_set()):
            return False
        try:
            status = getattr(self._client, "get_replay_status", None)
            if callable(status):
                return status() is False
            legacy = getattr(self._client, "is_replay_active", None)
            return not legacy() if callable(legacy) else True
        except Exception:
            return False

    def _run_loop_sync(self):
        """Synchronous version for threading"""
        logger.info("[CameraAutopilot] _run_loop_sync started")
        
        while self._active:
            try:
                if not self._automatic_camera_allowed():
                    self._wait_for_camera_decision(self._switch_interval)
                    continue
                if self._apply_new_focus_camera():
                    self._wait_for_camera_decision(self._switch_interval)
                    continue
                logger.info("[CameraAutopilot] Loop iteration")
                
                situation = self._analyze_situation()
                camera = self._broadcast_camera(self._select_camera(situation))
                
                elapsed = (datetime.now() - self._last_switch_time).total_seconds()
                
                logger.info(f"[CameraAutopilot] situation={situation}, camera={camera}, elapsed={elapsed:.1f}s")
                
                # Skip switching if paused (during replay)
                if getattr(self, '_paused', False):
                    logger.info("[CameraAutopilot] Skipping switch (paused for replay)")
                    self._wait_for_camera_decision(self._switch_interval)
                    continue
                
                # Switch if: minimum cooldown passed AND camera is different
                if (self._camera_change_warranted(camera, situation)
                        and self._automatic_camera_allowed()):
                    logger.info(f"[CameraAutopilot] Switching: {self._current_camera} -> {camera}")
                    self._switch_camera(camera)
                else:
                    logger.info(f"[CameraAutopilot] NOT switching (elapsed={elapsed:.1f}s, camera same={camera == self._current_camera})")
                
                self._wait_for_camera_decision(self._switch_interval)
                
            except Exception as e:
                logger.error(f"[CameraAutopilot] Error in loop: {e}")
                import traceback
                traceback.print_exc()
                self._stop_event.wait(1)
        
        logger.info("[CameraAutopilot] _run_loop_sync ended")
    
    def _analyze_situation(self) -> str:
        """Analyze current race situation (C# style)"""
        # Check FCY first
        if self._is_full_course_yellow:
            return "fcy"
        
        # Check impact
        if self._impact_detected:
            elapsed = (datetime.now() - datetime.fromtimestamp(self._last_impact_time)).total_seconds()
            if elapsed < 10:
                return "incident"
            self._impact_detected = False
        
        # Track-limit violation: short incident window
        if self._track_limit_detected:
            elapsed = (datetime.now() - datetime.fromtimestamp(self._last_track_limit_time)).total_seconds()
            if elapsed < 10:
                return "incident"
            self._track_limit_detected = False
        
        # Low fuel: short incident window (focus the car running out)
        if self._fuel_low_detected:
            elapsed = (datetime.now() - datetime.fromtimestamp(self._last_fuel_low_time)).total_seconds()
            if elapsed < 10:
                return "incident"
            self._fuel_low_detected = False
        
        leader = self._race_data.get_leader()
        if not leader:
            logger.debug("[CameraAutopilot] No leader found")
            return "default"
        
        cars = self._race_data.get_latest_race_data()
        if not cars:
            logger.debug("[CameraAutopilot] No cars found")
            return "default"
        
        logger.debug(f"[CameraAutopilot] Found {len(cars)} cars, leader: {leader.driver_name}")
        
        current_car = self._get_current_focused_car(cars)
        
        # Check if current focused car is pitting
        is_pitting = False
        if current_car:
            try:
                is_pitting = current_car.pitting
            except AttributeError as e:
                logger.debug(f"[CameraAutopilot] pitting attribute error: {e}")
            except Exception as e:
                logger.warning(f"[CameraAutopilot] Error checking pitting status: {e}")
        
        # If focused car is pitting, try to get another car
        if is_pitting:
            non_pitting = [c for c in cars if not c.pitting]
            if non_pitting:
                current_car = non_pitting[0]
                is_pitting = False
            else:
                return "pit_stop"
        
        gap_front = current_car.time_behind_next if current_car else 999
        gap_rear = 0.0
        if current_car:
            for other in cars:
                if other.position == current_car.position + 1:
                    gap_rear = other.time_behind_leader - current_car.time_behind_leader
                    break
        
        in_battle = (
            (gap_front > 0 and gap_front < 1.2) or
            (gap_rear > 0 and gap_rear < 1.2)
        )
        
        if in_battle:
            return "battle"
        
        return "race_leader"
    
    def _get_current_focused_car(self, cars: List[RaceCar]) -> Optional[RaceCar]:
        """Get currently focused car from driver autopilot."""
        if self._driver_autopilot and hasattr(self._driver_autopilot, '_current_focus_car'):
            focused = self._driver_autopilot._current_focus_car
            if focused:
                try:
                    latest = next((c for c in cars if c.slot_id == focused.slot_id), None)
                    if latest is not None and not latest.is_problematic:
                        return latest
                except AttributeError:
                    pass
        
        if self._current_car is not None:
            latest = next((c for c in cars if c.slot_id == self._current_car.slot_id), None)
            if latest is not None and not latest.is_problematic:
                return latest

        # Fallback: return first non-problematic car
        valid_cars = [c for c in cars if not c.is_problematic]
        return valid_cars[0] if valid_cars else None
    
    @staticmethod
    def _broadcast_camera(camera: str) -> str:
        """Keep arcade-style chase cameras out of automatic decisions."""
        name = str(camera or "").upper()
        if name in ("SWINGMAN", "PERSECUCION", "PERSECUCIÓN", "CHASE", "3",
                    "PARACHOQUES", "BUMPER", "2"):
            return "CIRCUITO"
        return camera

    def _select_camera(self, situation: str) -> str:
        """Select best camera for situation."""
        if self._is_full_course_yellow:
            return self._camera("circuito")
        
        if self._impact_detected:
            elapsed = (datetime.now() - datetime.fromtimestamp(self._last_impact_time)).total_seconds()
            if elapsed < 10:
                # Use SWINGMAN for incidents - better trackside view
                return self._broadcast_camera(self._camera("circuito"))
            self._impact_detected = False
        
        # Track-limit violation: SWINGMAN for a few seconds
        if self._track_limit_detected:
            elapsed = (datetime.now() - datetime.fromtimestamp(self._last_track_limit_time)).total_seconds()
            if elapsed < 10:
                return self._broadcast_camera(self._camera("circuito"))
            self._track_limit_detected = False
        
        # Low fuel: SWINGMAN while the car runs low
        if self._fuel_low_detected:
            elapsed = (datetime.now() - datetime.fromtimestamp(self._last_fuel_low_time)).total_seconds()
            if elapsed < 10:
                return self._broadcast_camera(self._camera("circuito"))
            self._fuel_low_detected = False
        
        cars = self._race_data.get_latest_race_data()
        
        # Filter to cars with meaningful data (lenient filter)
        filtered = []
        for c in cars:
            if hasattr(c, 'is_problematic'):
                if c.position == 0 and not c.driver_name:
                    continue
                if not c.is_problematic:
                    filtered.append(c)
            else:
                filtered.append(c)
        cars = filtered
        
        current_car = self._get_current_focused_car(cars) if cars else None
        
        if current_car and current_car.is_pitting:
            return self._camera("pitstop")
        
        if situation == "battle" and current_car:
            try:
                gap_front = current_car.time_behind_next if current_car else 999
            except AttributeError as e:
                logger.debug(f"[CameraAutopilot] time_behind_next error: {e}")
                gap_front = 999
            
            pilot_close_gap = self._prob("battle_pilot_close_gap") or 0.5
            far_gap = self._prob("battle_swingman_far_gap") or 1.0
            # SWINGMAN for battles with close gaps
            if 0 < gap_front < pilot_close_gap:
                selected = self._camera("piloto")
            elif 0 < gap_front < far_gap:
                selected = self._camera("piloto") if self._random.randint(0, 99) < 20 else self._camera("circuito")
            else:
                selected = self._camera("circuito")
        elif situation == "pit_stop":
            selected = self._camera("pitstop")
        elif situation == "incident":
            selected = self._camera("circuito")
        elif situation == "fcy":
            selected = self._camera("circuito")
        else:
            # Occasional onboard view, with circuit cameras as the default.
            selected = self._camera("piloto") if self._random.randint(0, 99) < 10 else self._camera("circuito")
        
        return self._broadcast_camera(selected)
    
    def _camera_change_warranted(self, camera: str, situation: str) -> bool:
        """Debounce ordinary camera proposals; special situations retain priority."""
        if camera == self._current_camera and getattr(self, "_camera_view_known", True):
            self._pending_camera = None
            self._pending_camera_count = 0
            return False
        elapsed = (datetime.now() - self._last_switch_time).total_seconds()
        if situation in ("incident", "fcy", "pit_stop"):
            self._pending_camera = None
            self._pending_camera_count = 0
            return elapsed >= self._min_switch_cooldown
        if camera != self._pending_camera:
            self._pending_camera = camera
            self._pending_camera_count = 1
        else:
            self._pending_camera_count = min(2, self._pending_camera_count + 1)
        return (self._pending_camera_count >= 2
                and elapsed >= max(20.0, self._min_switch_cooldown)
                and not self._sporting_camera_hold(situation))

    def _sporting_camera_hold(self, situation: str) -> bool:
        """Keep the current angle during an early protected sporting shot."""
        if situation in ("incident", "fcy", "pit_stop"):
            return False
        director = self._driver_autopilot
        if director is None or not getattr(director, "is_active", False):
            return False
        slot_id = getattr(director, "last_focus_slot", None)
        timed = getattr(director, "_timed_protection_remaining", None)
        if callable(timed):
            remaining = timed(slot_id)
            if isinstance(remaining, (int, float)):
                return remaining > 0
        protection = getattr(director, "_sporting_shot_minimum", None)
        if slot_id is None or not callable(protection):
            return False
        try:
            # Measure from the driver's actual focus change as well as the
            # last camera switch, so a new sporting shot is not cut immediately.
            focus_since = getattr(director, "_last_focus_change_time", None)
            shot_since = self._last_switch_time
            if isinstance(focus_since, datetime):
                shot_since = max(shot_since, focus_since)
            elapsed = (datetime.now() - shot_since).total_seconds()
            return elapsed < protection(slot_id)
        except Exception as exc:
            logger.debug(f"[CameraAutopilot] Sporting hold unavailable: {exc}")
            return False

    def _switch_camera(self, camera: str) -> bool:
        """Recheck the operator pause after any pending camera command."""
        with self.command_lock:
            if self.is_paused() or self._stop_event.is_set():
                return False
            return self._send_automatic_camera(camera)

    def _send_automatic_camera(self, camera: str) -> bool:
        # CIRCUITO (ID 4) should have cycle=true, others cycle=false
        # SWINGMAN should not cycle - it's a specific broadcast angle
        cycle = (camera.upper() == "CIRCUITO")
        
        success = self._client.change_camera(camera, cycle=cycle)
        if success:
            self._camera_view_known = True
            self._current_camera = camera
            self._last_switch_time = datetime.now()
            self._pending_camera = None
            self._pending_camera_count = 0
            
            # Update feature extractor for ML
            if self._feature_extractor:
                self._feature_extractor.update_camera_change_time()
            
            logger.info(f"[CameraAutopilot] Switched to {camera} (cycle={cycle})")
        return bool(success)
    
    def set_camera(self, camera: str) -> bool:
        """Manually set camera"""
        # Manual camera set - disable cycling
        success = self._client.change_camera(camera, cycle=False)
        if success:
            self.note_manual_camera(camera)
        return success

    def note_manual_camera(self, camera: str):
        """Keep automatic decisions in sync with a successful operator cut."""
        self._camera_view_known = True
        self._current_camera = camera
        self._last_switch_time = datetime.now()
        self._last_camera_change_time = time.time()
        self._pending_camera = None
        self._pending_camera_count = 0
        with self._focus_request_lock:
            self._focus_request = None
        logger.info(f"[CameraAutopilot] Manual camera set to {camera}")
    
    def on_flag_status_changed(self, phase: int, yellow_flag: int):
        """Handle flag status change from telemetry"""
        was_fcy = self._is_full_course_yellow
        self._is_full_course_yellow = (yellow_flag != 0)
    
    def on_impact_detected(self, magnitude: float, slot_id: int = 0):
        """Handle impact detection from telemetry.

        Direct entry point (mirrors the ACCIDENT_DETECTED event handler) so
        consumers without an event bus can flag an incident camera switch.
        """
        self._impact_detected = True
        self._last_impact_time = datetime.now().timestamp()
        logger.info(
            f"[CameraAutopilot] Impact detected: mag={magnitude:.2f} slot={slot_id}"
        )
    
    def _on_accident_event(self, event):
        """Handle ACCIDENT_DETECTED event from the driver autopilot event bus.

        The event is always dispatched (accident autofocus gates only the
        driver autopilot's freeze/focus behaviour, not the detection itself).
        """
        self._impact_detected = True
        self._last_impact_time = datetime.now().timestamp()
        data = getattr(event, 'data', {}) or {}
        logger.debug(
            f"[CameraAutopilot] Accident received: slot={data.get('slot_id', 0)} "
            f"mag={data.get('magnitude', 0.0):.2f}"
        )

    def _on_track_limit_event(self, event):
        """Handle CUTS_CHANGED / PENALTY_CHANGED events.

        Reacts by switching to the offending car and preferring an incident
        camera for a short window (mirrors the accident reaction).
        """
        data = getattr(event, 'data', {}) or {}
        slot = data.get('slot_id', 0)
        if slot <= 0:
            return
        self._track_limit_detected = True
        self._last_track_limit_time = datetime.now().timestamp()
        self._track_limit_slot = slot
        logger.debug(
            f"[CameraAutopilot] Track limit received: slot={slot} "
            f"type={data.get('violation_type', 'cut')} steps={data.get('steps', 0)}"
        )

    def _on_fuel_low_event(self, event):
        """Handle FUEL_LOW events from the driver autopilot event bus."""
        data = getattr(event, 'data', {}) or {}
        slot = data.get('slot_id', 0)
        if slot <= 0:
            return
        self._fuel_low_detected = True
        self._last_fuel_low_time = datetime.now().timestamp()
        self._fuel_low_slot = slot
        logger.debug(
            f"[CameraAutopilot] Fuel low received: slot={slot} "
            f"fuel={data.get('fuel_percent', 0.0):.1f}% laps_left={data.get('laps_left', 0.0):.1f}"
        )
    
    def _on_focus_changed(self, car: RaceCar):
        """Queue the accepted sporting focus for the camera worker, not a second REST writer."""
        self._current_car = car
        if not self._auto_session_selected():
            return
        context = getattr(self._driver_autopilot, "current_focus_interest", None)
        if not context or context[0] != car.slot_id:
            return
        getter = getattr(self._race_data, "control_generation", None)
        generation = getter() if callable(getter) else None
        with self._focus_request_lock:
            self._focus_request = (car.slot_id, generation, context[1],
                                   getattr(self._driver_autopilot, "_last_focus_change_time", None))
            self._focus_wakeup.set()

    def _wait_for_camera_decision(self, interval):
        self._focus_wakeup.wait(interval)
        self._focus_wakeup.clear()

    def _apply_new_focus_camera(self):
        """A new sporting shot gets one immediate camera decision.

        Same-type proposals keep the angle; undocumented group/advance
        behaviour is not used to force variety. Regular in-shot changes keep
        their existing debounce and protection. All commands stay on this worker.
        """
        with self._focus_request_lock:
            request = self._focus_request
            self._focus_request = None
        if request is None or not self._auto_session_selected():
            return False
        slot, generation, interest, focus_time = request
        getter = getattr(self._race_data, "control_generation", None)

        def still_current():
            return (getattr(self._driver_autopilot, "last_focus_slot", None) == slot
                    and getattr(self._driver_autopilot, "_last_focus_change_time", None) == focus_time
                    and getattr(self._driver_autopilot, "current_focus_interest", None) == (slot, interest)
                    and (not callable(getter) or getter() == generation))

        if not still_current():
            return False
        car = self._race_data.get_car_by_slot(slot)
        if car is None or car.is_problematic or car.is_pitting:
            return True
        self._pending_camera = None
        self._pending_camera_count = 0
        # A safety/incident view wins over an earlier sporting proposal.
        situation = self._analyze_situation()
        if situation in ("incident", "fcy"):
            camera = self._camera("circuito")
        elif interest in ("lap_improvement", "grid_gain_attempt",
                          "class_best_attempt", "overtake_attempt"):
            camera = self._camera("piloto")
        else:
            camera = self._camera("circuito")
        camera = self._broadcast_camera(camera)
        if camera not in self.get_cameras():
            return True
        if not self._automatic_camera_allowed() or not still_current():
            return True
        changed = False
        if camera != self._current_camera or not self._camera_view_known:
            changed = self._switch_camera(camera)
        logger.info("[CameraAutopilot] Sporting focus: slot={} interest={} camera={} changed={}",
                    slot, interest, camera, changed)
        return True
    
    # ============== LEARNING METHODS (V2 features) ==============
    
    def _run_loop_v2(self):
        """Enhanced run loop with learning capabilities."""
        self._last_camera_change_time = time.time()
        
        while self._active:
            try:
                if not self._automatic_camera_allowed():
                    self._current_decision = None
                    self._wait_for_camera_decision(self._switch_interval)
                    continue

                if self._apply_new_focus_camera():
                    self._current_decision = None
                    self._wait_for_camera_decision(self._switch_interval)
                    continue
                if self._auto_session_selected():
                    self._current_decision = None
                elif self._current_decision:
                    self._evaluate_current_decision()

                cars = self._race_data.get_latest_race_data()
                if not cars:
                    self._wait_for_camera_decision(self._switch_interval)
                    continue

                features = self._extract_features(cars)
                
                # Add time since last change to features
                time_since_change = time.time() - self._last_camera_change_time
                features['time_since_camera_change'] = time_since_change
                
                # Get camera and interval from ML
                situation = self._analyze_situation()
                if situation in ('incident', 'fcy', 'pit_stop'):
                    camera, decision_source = self._select_camera(situation), 'sporting_override'
                else:
                    camera, decision_source = self._decide_with_learning(features, cars)
                camera = self._broadcast_camera(camera)
                interval = self._get_ml_interval(features)
                
                # Check time since last change (minimum cooldown seconds)
                time_since_change = time.time() - self._last_camera_change_time
                if (self._camera_change_warranted(camera, situation)
                        and self._automatic_camera_allowed()):
                    if not self._switch_camera(camera):
                        self._wait_for_camera_decision(interval)
                        continue
                    self._last_camera_change_time = time.time()
                    
                    # Don't record decisions during replay
                    if not self._auto_session_selected() and self._automatic_camera_allowed():
                        self._record_decision(
                            camera=camera,
                            features=features,
                            decision_source=decision_source,
                            cars_state=cars,
                            interval_seconds=interval
                        )
                
                # Use ML interval or fallback
                self._wait_for_camera_decision(interval)
                
            except Exception as e:
                logger.error(f"[CameraAutopilot] Error: {e}")
                self._stop_event.wait(1)
    
    def _extract_features(self, cars: List[RaceCar]) -> Dict[str, float]:
        """Extract features for learning."""
        if not self._learning_enabled or not self._feature_extractor:
            return self._get_basic_features(cars)
        
        try:
            cars_dict = [
                {
                    'slot_id': c.slot_id,
                    'position': c.position,
                    'time_behind_leader': c.time_behind_leader,
                    'time_behind_next': c.time_behind_next,
                    'lap_distance': c.lap_distance,
                    'speed': c.speed,
                    'pitting': c.is_pitting,
                    'laps_completed': c.laps_completed
                }
                for c in cars
            ]
            race_state = RaceState(
                cars=cars_dict,
                session_time=0,
                lap_number=max((c.laps_completed for c in cars), default=0),
                track_status="green",
                weather="dry",
                is_racing=True
            )
            focused_id = self._current_car.slot_id if self._current_car else None
            return self._feature_extractor.extract(race_state, focused_id)
        except Exception as e:
            logger.warning(f"[CameraAutopilot] Feature extraction error: {e}")
            return self._get_basic_features(cars)
    
    def _get_basic_features(self, cars: List[RaceCar]) -> Dict[str, float]:
        """Get basic features without ML."""
        if not cars:
            return {'battle_intensity': 0, 'is_fcy': 0, 'is_pitting': 0}
        
        current = self._current_car or cars[0]
        return {
            'position': float(current.position),
            'time_behind_leader': current.time_behind_leader,
            'time_behind_next': current.time_behind_next,
            'battle_intensity': 1.0 if current.time_behind_next < 3 else 0.5,
            'is_fcy': 1.0 if self._is_full_course_yellow else 0.0,
            'is_pitting': 1.0 if current.is_pitting else 0.0,
        }
    
    def _auto_session_selected(self):
        director = getattr(self, '_driver_autopilot', None)
        getter = getattr(director, 'get_mode', None)
        return callable(getter) and getter() == AutopilotMode.AUTO_SESSION

    def _decide_with_learning(
        self,
        features: Dict[str, float],
        cars: List[RaceCar]
    ) -> tuple:
        """Decide camera using learning or fallback."""
        if not self._auto_session_selected() and self._learning_enabled and self._learning_engine:
            try:
                predicted_camera, confidence = self._learning_engine.predict_best_camera(
                    features,
                    self._current_camera
                )
                
                if (predicted_camera and confidence > 0 and confidence >= self._ml_confidence_threshold
                        and predicted_camera in Cameras.get_all_names()):
                    if self._broadcast_camera(predicted_camera) == predicted_camera:
                        self._stats['ml_decisions'] += 1
                        return predicted_camera, "ml"
                    
            except Exception as e:
                logger.warning(f"[CameraAutopilot] ML prediction error: {e}")
        
        self._stats['fallback_decisions'] += 1
        situation = self._analyze_situation()
        camera = self._select_camera(situation)
        return camera, "fallback"
    
    def _get_ml_interval(self, features: Dict[str, float]) -> int:
        """Get interval from ML or fallback."""
        if not self._auto_session_selected() and self._learning_enabled and self._learning_engine:
            try:
                interval, confidence = self._learning_engine.predict_camera_interval(features)
                if confidence >= 0.4:
                    return interval
            except Exception:
                pass
        
        return self._calculate_fallback_interval(features)
    
    def _calculate_fallback_interval(self, features: Dict[str, float]) -> int:
        """Calculate fallback interval based on race conditions."""
        battle_intensity = features.get('battle_intensity', 0)
        is_fcy = features.get('is_fcy', 0)
        is_pitting = features.get('is_pitting', 0)
        
        if is_fcy > 0.5:
            return 15
        if is_pitting > 0.5:
            return 15
        if battle_intensity > 0.7:
            return 8
        elif battle_intensity > 0.4:
            return 10
        
        return self._switch_interval
    
    def _record_decision(
        self,
        camera: str,
        features: Dict[str, Any],
        decision_source: str,
        cars_state: List[RaceCar],
        interval_seconds: int
    ):
        """Record a decision for learning."""
        self._current_decision = {
            'camera': camera,
            'timestamp': datetime.now(),
            'features': features,
            'decision_source': decision_source,
            'interval_seconds': interval_seconds
        }
        self._stats['total_decisions'] += 1
    
    def _evaluate_current_decision(self):
        """Evaluate current decision and update learning."""
        if not self._current_decision:
            return
        
        # Evaluate even if learning is disabled, but don't record to ML
        
        try:
            cars = self._race_data.get_latest_race_data()
            if not cars:
                return
            
            focused_car = self._current_car
            if not focused_car:
                return
            
            feedback = self._simple_evaluate(focused_car, cars)
            self._update_stats(feedback)
            
            if self._learning_engine:
                self._learning_engine.record_decision(
                    decision_type="camera",
                    features=self._current_decision['features'],
                    decision=self._current_decision['camera'],
                    feedback=feedback,
                    interval_seconds=self._current_decision.get('interval_seconds')
                )
            
            self._decision_history.append({
                **self._current_decision,
                'feedback': feedback
            })
            self._current_decision = None
            
        except Exception as e:
            logger.warning(f"[CameraAutopilot] Decision evaluation error: {e}")
    
    def _simple_evaluate(self, focused_car: RaceCar, cars: List[RaceCar]) -> float:
        """Simple evaluation of camera decision."""
        if not focused_car:
            return 0.5
        
        score = 0.5
        
        try:
            if focused_car.position <= 3:
                score += 0.2
            
            gap = focused_car.time_behind_next
            if 0 < gap < 2.0:
                score += 0.15
            
            if focused_car.is_pitting:
                score -= 0.1
                
        except Exception:
            pass
        
        return max(0.0, min(1.0, score))
    
    def _update_stats(self, feedback: float):
        """Update learning statistics."""
        self._stats['evaluations_done'] += 1
        n = self._stats['evaluations_done']
        self._stats['avg_feedback'] = (self._stats['avg_feedback'] * (n - 1) + feedback) / n
    
    def get_learning_stats(self) -> Dict[str, Any]:
        """Get learning statistics."""
        stats = self._stats.copy()
        stats['learning_enabled'] = self._learning_enabled
        stats['is_trained'] = self.is_trained() if hasattr(self, 'is_trained') else False
        return stats
    
    def add_manual_feedback(self, feedback: float) -> bool:
        """Add manual feedback for current decision."""
        if not self._current_decision or not self._learning_engine:
            return False
        
        try:
            self._update_stats(feedback)
            self._learning_engine.record_decision(
                decision_type="camera",
                features=self._current_decision['features'],
                decision=self._current_decision['camera'],
                feedback=feedback,
                interval_seconds=self._current_decision.get('interval_seconds')
            )
            return True
        except Exception as e:
            logger.error(f"[CameraAutopilot] Manual feedback error: {e}")
            return False
    
    def get_current_decision_info(self) -> Optional[Dict[str, Any]]:
        """Get info about current decision."""
        return self._current_decision
    
    def get_recent_decisions(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent decisions."""
        return self._decision_history[-limit:] if self._decision_history else []
    
    def export_learning_data(self, filepath: str = "learning_data/camera_decisions.csv"):
        """Export learning data to CSV."""
        if not self._decision_history:
            logger.warning("[CameraAutopilot] No learning data to export")
            return
        
        try:
            import os
            os.makedirs(os.path.dirname(filepath), exist_ok=True)
            
            with open(filepath, 'w') as f:
                f.write("timestamp,camera,decision_source,feedback\n")
                for d in self._decision_history:
                    f.write(f"{d.get('timestamp', '')},{d.get('camera', '')},"
                           f"{d.get('decision_source', '')},{d.get('feedback', '')}\n")
            logger.info(f"[CameraAutopilot] Learning data exported to {filepath}")
        except Exception as e:
            logger.error(f"[CameraAutopilot] Export error: {e}")
    
    def reset_learning(self):
        """Reset learning data."""
        if self._learning_engine:
            self._learning_engine.reset_learning()
        self._stats = {
            'total_decisions': 0,
            'ml_decisions': 0,
            'fallback_decisions': 0,
            'avg_feedback': 0.0,
            'evaluations_done': 0
        }
        self._decision_history = []
        logger.info("[CameraAutopilot] Learning reset")
    
    def save_models(self):
        """Save learned models."""
        if self._learning_engine:
            self._learning_engine.save()
            logger.info("[CameraAutopilot] Models saved")
    
    def load_models(self):
        """Load learned models."""
        if self._learning_engine:
            self._learning_engine.load()
            logger.info("[CameraAutopilot] Models loaded")
    
    def force_train(self):
        """Force training of the model."""
        if self._learning_engine:
            self._learning_engine.train()
            logger.info("[CameraAutopilot] Model trained")
    
    def is_learning_enabled(self) -> bool:
        """Check if learning is enabled."""
        return self._learning_enabled
    
    def is_trained(self) -> bool:
        """Check if model is trained."""
        if self._learning_engine:
            return self._learning_engine.is_trained()
        return False
    
    def enable_learning(self):
        """Enable learning (if components available)."""
        if LEARNING_AVAILABLE and not self._learning_enabled:
            self._learning_enabled = True
            logger.info("[CameraAutopilot] Learning enabled")
            self._restart_thread()
    
    def disable_learning(self):
        """Disable learning."""
        was_enabled = self._learning_enabled
        self._learning_enabled = False
        logger.info("[CameraAutopilot] Learning disabled")
        if was_enabled:
            self._restart_thread()
    
    def _restart_thread(self):
        """Restart the camera autopilot thread with the correct loop."""
        if not self._active:
            return
        
        logger.info("[CameraAutopilot] Restarting thread with new learning state")
        
        self._active = False
        self._stop_event.set()
        if self._thread:
            if self._thread is not threading.current_thread():
                self._thread.join(timeout=2)
            if self._thread.is_alive():
                logger.warning("[CameraAutopilot] Worker still stopping")
                return
            self._thread = None
        
        self._stop_event.clear()
        self._active = True
        if self._learning_enabled:
            self._thread = threading.Thread(target=self._run_loop_v2, daemon=True)
            logger.info("[CameraAutopilot] Using _run_loop_v2 (learning)")
        else:
            self._thread = threading.Thread(target=self._run_loop_sync, daemon=True)
            logger.info("[CameraAutopilot] Using _run_loop_sync (no learning)")
        
        self._thread.start()
        logger.info(f"[CameraAutopilot] Thread restarted (learning: {self._learning_enabled})")
    
    def get_feature_importance(self) -> Dict[str, float]:
        """Get feature importance from the model."""
        if self._learning_engine:
            return self._learning_engine.get_feature_importance()
        return {}
