"""
Event Bus Module - Centralized event system for the broadcasting system.

This module provides a singleton EventBus that allows different components
to communicate without direct dependencies.

Classes:
    EventType: Enum of all event types in the system
    EventBus: Singleton event bus for publish/subscribe pattern
"""

import logging
from typing import Callable, Dict, List, Any, Optional, Union
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
import threading

logger = logging.getLogger(__name__)


class EventType(Enum):
    """Types of events that can be published on the event bus."""
    
    # Focus events
    FOCUS_CHANGED = "focus_changed"
    FOCUS_REQUESTED = "focus_requested"
    
    # Incident events
    INCIDENT_DETECTED = "incident_detected"
    INCIDENT_CLEARED = "incident_cleared"
    
    # Race events
    OVERTAKE = "overtake"
    IMMINENT_OVERTAKE = "imminent_overtake"
    BATTLE_STARTED = "battle_started"
    BATTLE_ENDED = "battle_ended"
    PIT_STOP = "pit_stop"
    LEADER_CHANGED = "leader_changed"
    
    # Data events
    CARS_UPDATED = "cars_updated"
    STANDINGS_UPDATED = "standings_updated"
    SESSION_UPDATED = "session_updated"
    
    # Penalty events
    PENALTY_CHANGED = "penalty_changed"
    CUTS_CHANGED = "cuts_changed"
    FUEL_LOW = "fuel_low"
    ACCIDENT_DETECTED = "accident_detected"
    
    # Autopilot events
    DRIVER_AUTOPILOT_STARTED = "driver_autopilot_started"
    DRIVER_AUTOPILOT_STOPPED = "driver_autopilot_stopped"
    CAMERA_AUTOPILOT_STARTED = "camera_autopilot_started"
    CAMERA_AUTOPILOT_STOPPED = "camera_autopilot_stopped"
    
    # Learning events
    DECISION_RECORDED = "decision_recorded"
    MODEL_TRAINED = "model_trained"
    FEEDBACK_RECEIVED = "feedback_received"
    
    # System events
    SYSTEM_STARTING = "system_starting"
    SYSTEM_STOPPING = "system_stopping"
    ERROR_OCCURRED = "error_occurred"


@dataclass
class Event:
    """
    Represents an event on the event bus.
    
    Attributes:
        event_type: Type of the event
        data: Event data (any type)
        source: Source component that published the event
        timestamp: When the event was created
        event_id: Unique identifier for the event
    """
    event_type: EventType
    data: Any = None
    source: str = ""
    timestamp: datetime = field(default_factory=datetime.now)
    event_id: str = ""
    
    def __post_init__(self):
        if not self.event_id:
            import uuid
            self.event_id = f"{self.event_type.value}_{uuid.uuid4().hex[:8]}"
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert event to dictionary."""
        return {
            'event_type': self.event_type.value,
            'data': self.data,
            'source': self.source,
            'timestamp': self.timestamp.isoformat(),
            'event_id': self.event_id
        }
    
    def __repr__(self) -> str:
        return f"Event({self.event_type.value}, source={self.source}, id={self.event_id})"


class EventBus:
    """
    Singleton event bus for publish/subscribe communication.
    
    This class allows components to subscribe to events and publish events
    without knowing about each other directly.
    
    Usage:
        # Subscribe to an event
        EventBus().subscribe(EventType.FOCUS_CHANGED, my_callback)
        
        # Publish an event
        EventBus().publish(EventType.FOCUS_CHANGED, {"car_id": 5})
        
        # Unsubscribe
        EventBus().unsubscribe(EventType.FOCUS_CHANGED, my_callback)
    """
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._initialized = False
                    cls._instance = instance
        return cls._instance
    
    def __init__(self):
        """Initialize the event bus."""
        if self._initialized:
            return
        
        self._listeners: Dict[EventType, List[Callable]] = {}
        self._once_listeners: Dict[EventType, List[Callable]] = {}
        self._async_listeners: Dict[EventType, List[Callable]] = {}
        self._event_history: List[Event] = []
        self._max_history = 100
        self._enabled = True
        self._initialized = True
        
        # Thread safety
        self._listeners_lock = threading.RLock()
        
        # Initialize all event types
        for event_type in EventType:
            self._listeners[event_type] = []
            self._once_listeners[event_type] = []
            self._async_listeners[event_type] = []
        
        logger.info("[EventBus] Initialized")
    
    def subscribe(self, event_type: EventType, callback: Callable):
        """
        Subscribe a callback to an event type.
        
        Args:
            event_type: Type of event to subscribe to
            callback: Function to call when event occurs
        """
        with self._listeners_lock:
            if callback not in self._listeners[event_type]:
                self._listeners[event_type].append(callback)
                logger.debug(f"[EventBus] Subscribed to {event_type.value}")
    
    def subscribe_once(self, event_type: EventType, callback: Callable):
        """
        Subscribe a callback that will be called only once.
        
        Args:
            event_type: Type of event to subscribe to
            callback: Function to call when event occurs (once)
        """
        with self._listeners_lock:
            if callback not in self._once_listeners[event_type]:
                self._once_listeners[event_type].append(callback)
                logger.debug(f"[EventBus] Subscribed once to {event_type.value}")
    
    def subscribe_async(self, event_type: EventType, callback: Callable):
        """
        Subscribe an async callback to an event type.
        
        Args:
            event_type: Type of event to subscribe to
            callback: Async function to call when event occurs
        """
        with self._listeners_lock:
            if callback not in self._async_listeners[event_type]:
                self._async_listeners[event_type].append(callback)
                logger.debug(f"[EventBus] Subscribed async to {event_type.value}")
    
    def unsubscribe(self, event_type: EventType, callback: Callable):
        """
        Unsubscribe a callback from an event type.
        
        Args:
            event_type: Type of event to unsubscribe from
            callback: Callback to remove
        """
        with self._listeners_lock:
            if callback in self._listeners[event_type]:
                self._listeners[event_type].remove(callback)
                logger.debug(f"[EventBus] Unsubscribed from {event_type.value}")
    
    def publish(self, event_type: EventType, data: Any = None, source: str = ""):
        """
        Publish an event to all subscribers.
        
        Args:
            event_type: Type of event to publish
            data: Event data
            source: Source component name
        """
        if not self._enabled:
            return
        
        event = Event(event_type=event_type, data=data, source=source)
        
        with self._listeners_lock:
            # Store in history
            self._event_history.append(event)
            if len(self._event_history) > self._max_history:
                self._event_history.pop(0)
            
            logger.debug(f"[EventBus] Publishing {event_type.value} from {source}")
            
            # Snapshot the listeners so callbacks run OUTSIDE the lock: a slow
            # or blocking listener must not stall other publishers, and
            # subscribe/unsubscribe during a callback must not mutate the list
            # we are iterating.
            listeners = self._listeners[event_type].copy()
            once_listeners = self._once_listeners[event_type].copy()
        
        # Call synchronous listeners
        for callback in listeners:
            try:
                callback(event)
            except Exception as e:
                logger.error(f"[EventBus] Error in listener for {event_type.value}: {e}")
        
        # Call once listeners (then remove them)
        for callback in once_listeners:
            try:
                callback(event)
            except Exception as e:
                logger.error(f"[EventBus] Error in once-listener for {event_type.value}: {e}")
            finally:
                with self._listeners_lock:
                    if callback in self._once_listeners[event_type]:
                        self._once_listeners[event_type].remove(callback)
        
        # Call async listeners outside the lock to avoid blocking
        with self._listeners_lock:
            async_callbacks = self._async_listeners[event_type].copy()
        
        for callback in async_callbacks:
            try:
                import asyncio
                if asyncio.iscoroutinefunction(callback):
                    asyncio.create_task(callback(event))
                else:
                    callback(event)
            except Exception as e:
                logger.error(f"[EventBus] Error in async listener for {event_type.value}: {e}")
    
    def publish_sync(self, event_type: EventType, data: Any = None, source: str = "") -> List[Any]:
        """
        Publish an event and collect results from listeners.
        
        Args:
            event_type: Type of event to publish
            data: Event data
            source: Source component name
            
        Returns:
            List of results from listeners
        """
        if not self._enabled:
            return []
        
        event = Event(event_type=event_type, data=data, source=source)
        results = []
        
        with self._listeners_lock:
            callbacks = self._listeners[event_type].copy()
        
        for callback in callbacks:
            try:
                result = callback(event)
                results.append(result)
            except Exception as e:
                logger.error(f"[EventBus] Error in listener for {event_type.value}: {e}")
                results.append(None)
        
        return results
    
    def clear(self):
        """Clear all listeners and event history."""
        with self._listeners_lock:
            for event_type in EventType:
                self._listeners[event_type].clear()
                self._once_listeners[event_type].clear()
                self._async_listeners[event_type].clear()
            self._event_history.clear()
        logger.info("[EventBus] Cleared all listeners")
    
    def enable(self):
        """Enable event processing."""
        self._enabled = True
        logger.info("[EventBus] Enabled")
    
    def disable(self):
        """Disable event processing."""
        self._enabled = False
        logger.info("[EventBus] Disabled")
    
    def get_listener_count(self, event_type: Optional[EventType] = None) -> int:
        """
        Get number of listeners for an event type.
        
        Args:
            event_type: Specific event type or None for total
            
        Returns:
            Number of listeners
        """
        if event_type:
            return (len(self._listeners[event_type]) + 
                    len(self._once_listeners[event_type]) + 
                    len(self._async_listeners[event_type]))
        
        total = 0
        for et in EventType:
            total += (len(self._listeners[et]) + 
                     len(self._once_listeners[et]) + 
                     len(self._async_listeners[et]))
        return total
    
    def get_event_history(self, limit: int = 50) -> List[Event]:
        """
        Get recent event history.
        
        Args:
            limit: Maximum number of events to return
            
        Returns:
            List of recent events
        """
        with self._listeners_lock:
            return self._event_history[-limit:]
    
    def has_listeners(self, event_type: EventType) -> bool:
        """
        Check if an event type has any listeners.
        
        Args:
            event_type: Event type to check
            
        Returns:
            True if there are listeners
        """
        return (len(self._listeners[event_type]) > 0 or
                len(self._once_listeners[event_type]) > 0 or
                len(self._async_listeners[event_type]) > 0)
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Get event bus statistics.
        
        Returns:
            Dictionary with statistics
        """
        return {
            'enabled': self._enabled,
            'total_listeners': self.get_listener_count(),
            'event_history_size': len(self._event_history),
            'listeners_by_type': {
                et.value: self.get_listener_count(et)
                for et in EventType
                if self.get_listener_count(et) > 0
            }
        }


# Convenience functions for easier access
def subscribe(event_type: EventType, callback: Callable):
    """Convenience function to subscribe to an event."""
    EventBus().subscribe(event_type, callback)


def publish(event_type: EventType, data: Any = None, source: str = ""):
    """Convenience function to publish an event."""
    EventBus().publish(event_type, data, source)


def unsubscribe(event_type: EventType, callback: Callable):
    """Convenience function to unsubscribe from an event."""
    EventBus().unsubscribe(event_type, callback)


# Module exports
__all__ = [
    'EventBus',
    'EventType',
    'Event',
    'subscribe',
    'publish',
    'unsubscribe'
]