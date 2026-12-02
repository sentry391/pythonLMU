"""
Autopilot Utils - Thread-safe helper functions for Driver Autopilot

This module provides safe utility functions for data validation,
safe attribute access, and thread-safe state management.
"""

import threading
import time
import datetime
import os
from typing import Any, Dict, List, Optional
from loguru import logger


def safe_divide(a: float, b: float, default: float = 0.0) -> float:
    """Safe division with zero-check."""
    return a / b if b != 0 else default


def safe_getattr(obj: Any, attr_name: str, default: Any = None) -> Any:
    """Get attribute safely with default fallback."""
    if obj is None:
        return default
    try:
        value = getattr(obj, attr_name, default)
        return value if value is not None else default
    except (AttributeError, TypeError):
        return default


def safe_setattr(obj: Any, attr_name: str, value: Any) -> bool:
    """Set attribute safely."""
    if obj is None:
        return False
    try:
        setattr(obj, attr_name, value)
        return True
    except (AttributeError, TypeError):
        return False


def safe_getattr_safe(obj: Any, attr_name: str, default: Any = None) -> Any:
    """Get attribute safely with exception handling."""
    if obj is None:
        return default
    try:
        value = getattr(obj, attr_name, default)
        return value if value is not None else default
    except Exception:
        return default


def safe_call_with_fallback(func: callable, fallback: Any = None, *args, **kwargs) -> Any:
    """Call function with fallback on error."""
    try:
        return func(*args, **kwargs)
    except Exception as e:
        return fallback


def safe_execute(func: callable, error_handler: callable = None) -> Any:
    """Execute function with safe error handling."""
    try:
        return func()
    except Exception as e:
        if error_handler:
            error_handler(e)
        return None


def validate_car_data(car: Any) -> bool:
    """Validate car data before processing."""
    required_fields = ['slot_id', 'driver_name', 'position', 'car_class_raw']
    for field in required_fields:
        if not hasattr(car, field):
            return False
    if car.slot_id is None or car.position is None:
        return False
    return True


def safe_get_car_by_slot(race_data: Any, slot_id: int) -> Optional[Any]:
    """Get car by slot_id with safe fallback."""
    if not race_data:
        return None
    try:
        car = race_data.get_car_by_slot(slot_id)
        return car if car else None
    except Exception:
        return None


def safe_update_focus_car(safe: Any, race_data: Any, slot_id: int) -> bool:
    """Update _current_focus_car safely."""
    if not safe:
        return False
    try:
        car = safe_get_car_by_slot(race_data, slot_id)
        if not car:
            return False
        return True
    except Exception:
        return False


def calculate_cooldown_status(
    current_time: datetime.datetime, 
    last_focused_time: datetime.datetime, 
    cooldown_seconds: float
) -> bool:
    """Calculate if cooldown has expired safely."""
    if not last_focused_time:
        return False
    
    try:
        timestamp = last_focused_time.timestamp() if hasattr(last_focused_time, 'timestamp') else last_focused_time
        seconds_since = current_time.timestamp() - timestamp
        return seconds_since < cooldown_seconds
    except (AttributeError, TypeError, OverflowError):
        return False


def get_cooldown_time_remaining(
    current_time: datetime.datetime,
    last_focused_time: datetime.datetime,
    cooldown_seconds: float
) -> float:
    """Get remaining cooldown time in seconds."""
    if not last_focused_time:
        return cooldown_seconds
    
    try:
        timestamp = last_focused_time.timestamp() if hasattr(last_focused_time, 'timestamp') else last_focused_time
        seconds_since = current_time.timestamp() - timestamp
        remaining = max(0, cooldown_seconds - seconds_since)
        return remaining
    except (AttributeError, TypeError, OverflowError):
        return cooldown_seconds


def check_replay_active(client: Any, timeout: float = 1.0) -> bool:
    """Check if replay is active with timeout."""
    try:
        is_replay = client.is_replay_active() if client else False
        return is_replay
    except Exception:
        return False


def safe_publish_event(event_bus: Any, event_type: str, data: Dict, source: str) -> bool:
    """Publish event safely with error handling."""
    if not event_bus:
        return False
    
    try:
        event_bus.publish(event_type, data, source)
        return True
    except Exception:
        logger.opt(exception=True).debug(f"[EventBus] Failed to publish {event_type}")
        return False


def safe_subscribe_event(event_bus: Any, event_type: str, callback: callable, source: str = None) -> bool:
    """Subscribe to event safely with error handling."""
    if not event_bus:
        return False
    
    try:
        event_bus.subscribe(event_type, callback, source)
        return True
    except Exception:
        logger.opt(exception=True).debug(f"[EventBus] Failed to subscribe to {event_type}")
        return False


def safe_extract_telemetry(telemetry_data: Dict, slot_id: int) -> Dict:
    """Extract telemetry data safely for a slot."""
    if not telemetry_data or slot_id not in telemetry_data:
        return {}
    return telemetry_data[slot_id]


def calculate_position_score(car: Any, cars: List[Any], phase: str = None) -> float:
    """Calculate position score with safe division."""
    if not cars:
        return 0.0
    
    try:
        positions = sorted([c.position for c in cars])
        car_pos = car.position
        max_position = max(positions) if positions else 1
        min_position = min(positions) if positions else 1
        
        if max_position == min_position:
            return 100.0
        
        normalized_pos = safe_divide(car_pos, max_position) * 100
        return normalized_pos
    except (AttributeError, TypeError):
        return 0.0


def calculate_proximity_score(car: Any, cars: List[Any]) -> float:
    """Calculate proximity score with safe division."""
    if not cars or not car:
        return 0.0
    
    try:
        if car.slot_id not in [c.slot_id for c in cars]:
            return 0.0
        
        # Get closest car
        min_gap = float('inf')
        for other in cars:
            if other.slot_id == car.slot_id:
                continue
            
            try:
                gap = abs(other.time_behind_leader - car.time_behind_leader)
                if gap > 0 and gap < min_gap:
                    min_gap = gap
            except (AttributeError, TypeError):
                continue
        
        if min_gap <= 0:
            return 50.0  # Max score when directly behind
        
        proximity = safe_divide(3.0, min_gap) * 50
        return min(100, proximity)
    except (AttributeError, TypeError):
        return 0.0


class ThreadSafeState:
    """Thread-safe state management."""
    
    def __init__(self):
        self._state: Dict[str, Any] = {}
        self._lock = threading.Lock()
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get state value safely."""
        with self._lock:
            return self._state.get(key, default)
    
    def set(self, key: str, value: Any) -> None:
        """Set state value safely."""
        with self._lock:
            self._state[key] = value
    
    def delete(self, key: str) -> None:
        """Delete state value safely."""
        with self._lock:
            if key in self._state:
                del self._state[key]
    
    def copy(self) -> Dict[str, Any]:
        """Get copy of state safely."""
        with self._lock:
            return self._state.copy()
    
    def __contains__(self, key: str) -> bool:
        """Check if key exists safely."""
        with self._lock:
            return key in self._state


class SafeCallbacks:
    """Thread-safe callback management."""
    
    def __init__(self):
        self._callbacks: List[callable] = []
        self._lock = threading.Lock()
    
    def register(self, callback: callable) -> None:
        """Register callback safely."""
        if callable(callback):
            with self._lock:
                self._callbacks.append(callback)
    
    def unregister(self, callback: callable) -> None:
        """Unregister callback safely."""
        with self._lock:
            if callback in self._callbacks:
                self._callbacks.remove(callback)
    
    def call_all(self, *args, **kwargs) -> List[Any]:
        """Call all callbacks safely."""
        with self._lock:
            callbacks = list(self._callbacks)
        
        results = []
        for callback in callbacks:
            try:
                result = callback(*args, **kwargs)
                results.append(result)
            except Exception as e:
                results.append(None)
        
        return results
    
    def clear(self) -> None:
        """Clear all callbacks safely."""
        with self._lock:
            self._callbacks.clear()


class ThreadSafeStats:
    """Thread-safe statistics management."""
    
    def __init__(self):
        self._stats: Dict[str, float] = {
            'total_decisions': 0,
            'ml_decisions': 0,
            'fallback_decisions': 0,
            'early_switches': 0,
            'avg_feedback': 0.0,
            'evaluations_done': 0,
            'overtakes_captured': 0,
            'time_improvements': 0
        }
        self._lock = threading.Lock()
    
    def increment(self, key: str) -> None:
        """Increment stat safely."""
        with self._lock:
            if key in self._stats:
                self._stats[key] += 1
    
    def set_avg(self, key: str, value: float) -> None:
        """Set average stat safely."""
        with self._lock:
            if key in self._stats:
                self._stats[key] = value
    
    def get(self, key: str, default: float = 0.0) -> float:
        """Get stat safely."""
        with self._lock:
            return self._stats.get(key, default)
    
    def copy(self) -> Dict[str, float]:
        """Copy stats safely."""
        with self._lock:
            return self._stats.copy()
    
    def reset(self) -> None:
        """Reset stats safely."""
        with self._lock:
            self._stats = {
                'total_decisions': 0,
                'ml_decisions': 0,
                'fallback_decisions': 0,
                'early_switches': 0,
                'avg_feedback': 0.0,
                'evaluations_done': 0,
                'overtakes_captured': 0,
                'time_improvements': 0
            }
    
    def set(self, key: str, value: float) -> None:
        """Set stat value safely."""
        with self._lock:
            if key in self._stats:
                self._stats[key] = value


class SafeLogger:
    """Safe logger with error handling."""
    
    def __init__(self, name: str = "[DriverAutopilot]"):
        self.name = name
    
    def info(self, msg: str, *args, **kwargs) -> None:
        """Log info message safely."""
        try:
            if args or kwargs:
                logger.info(f"{self.name} {msg.format(*args, **kwargs)}")
            else:
                logger.info(f"{self.name} {msg}")
        except Exception as e:
            logger.warning(f"Logger error: {e}")
    
    def error(self, msg: str, *args, **kwargs) -> None:
        """Log error message safely."""
        try:
            if args or kwargs:
                logger.error(f"{self.name} {msg.format(*args, **kwargs)}")
            else:
                logger.error(f"{self.name} {msg}")
        except Exception as e:
            logger.warning(f"Logger error: {e}")
    
    def debug(self, msg: str, *args, **kwargs) -> None:
        """Log debug message safely."""
        try:
            if args or kwargs:
                logger.debug(f"{self.name} {msg.format(*args, **kwargs)}")
            else:
                logger.debug(f"{self.name} {msg}")
        except Exception as e:
            logger.warning(f"Logger error: {e}")


def safe_create_telemetry_snapshot(
    client: Any, 
    race_data: Any, 
    pinned_car_service: Any
) -> Optional[Dict[str, Any]]:
    """Create telemetry snapshot safely."""
    try:
        cars = race_data.get_all_cars() if race_data else []
        if not cars:
            logger.warning("No cars in buffer for snapshot")
            return None
        
        human_car = None
        for car in cars:
            if hasattr(car, 'slot_id') and car.slot_id > 0:
                human_car = car
                break
        
        if not human_car:
            logger.warning("Human car not found for snapshot")
            return None
        
        snapshot = {
            'timestamp': datetime.datetime.now().isoformat(),
            'human_selected_slot_id': human_car.slot_id,
            'human_selected_driver': human_car.driver_name,
            'cars_data': [],
            'autopilot_candidates': [],
            'race_phase': 'Unknown'
        }
        
        # Extract car data safely
        for car in cars:
            try:
                snapshot['cars_data'].append({
                    'slot_id': safe_getattr(car, 'slot_id'),
                    'driver_name': safe_getattr(car, 'driver_name', ''),
                    'position': safe_getattr(car, 'position', 0),
                    'car_class': safe_getattr(car, 'car_class_raw', ''),
                })
            except Exception:
                continue
        
        # Extract candidates safely
        candidates = race_data.get_candidates() if race_data else []
        for candidate in candidates:
            try:
                snapshot['autopilot_candidates'].append({
                    'slot_id': safe_getattr(candidate, 'slot_id'),
                    'score': safe_getattr(candidate, 'score', 0),
                })
            except Exception:
                continue
        
        return snapshot
        
    except Exception as e:
        logger.error(f"Error creating telemetry snapshot: {e}")
        return None


def safe_export_learning_data(decision_history: List[Dict], filepath: str) -> bool:
    """Export learning data safely."""
    if not decision_history:
        logger.warning("No learning data to export")
        return False
    
    try:
        # Create directory safely
        dir_path = os.path.dirname(filepath)
        if dir_path:
            try:
                os.makedirs(dir_path, exist_ok=True)
            except Exception as e:
                logger.error(f"Failed to create directory: {dir_path}")
                return False
        
        # Export data safely
        with open(filepath, 'w') as f:
            f.write("timestamp,slot_id,position,battle_intensity,feedback\n")
            
            for d in decision_history:
                try:
                    timestamp = safe_getattr(d, 'timestamp', '')
                    slot_id = safe_getattr(d, 'slot_id', '')
                    position = safe_getattr(d, 'position', '')
                    battle_intensity = safe_getattr(d, 'battle_intensity', '')
                    feedback = safe_getattr(d, 'feedback', '')
                    
                    f.write(f"{timestamp},{slot_id},{position},{battle_intensity},{feedback}\n")
                except Exception as e:
                    logger.error(f"Error writing decision: {e}")
                    continue
        
        return True
        
    except Exception as e:
        logger.error(f"Error exporting learning data: {e}")
        return False
