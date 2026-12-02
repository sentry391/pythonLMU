"""Replay Events Store - Stores replay events for overlay access"""
from typing import List, Dict, Any
from dataclasses import dataclass, field
from datetime import datetime
from loguru import logger


@dataclass
class ReplayEventData:
    event_id: str
    timestamp: datetime
    event_type: str
    slot_id: int
    driver_name: str
    description: str
    data: Dict[str, Any] = field(default_factory=dict)


class ReplayEventsStore:
    """Store for replay events accessible by overlay server"""
    
    def __init__(self, max_events: int = 100):
        self._max_events = max_events
        self._events: List[ReplayEventData] = []
    
    def add_event(self, event: ReplayEventData):
        """Add a new event"""
        self._events.insert(0, event)
        
        # Trim to max size
        if len(self._events) > self._max_events:
            self._events = self._events[:self._max_events]
    
    def get_events(self, event_type: str = None, limit: int = 20) -> List[Dict[str, Any]]:
        """Get events, optionally filtered by type"""
        events = self._events
        
        if event_type:
            events = [e for e in events if e.event_type == event_type]
        
        return [
            {
                "event_id": e.event_id,
                "timestamp": e.timestamp.isoformat(),
                "type": e.event_type,
                "slot_id": e.slot_id,
                "driver_name": e.driver_name,
                "description": e.description,
                **e.data
            }
            for e in events[:limit]
        ]
    
    def clear(self):
        """Clear all events"""
        self._events.clear()
        logger.info("[ReplayEventsStore] Cleared")
    
    def get_last_event(self) -> ReplayEventData:
        """Get the most recent event"""
        return self._events[0] if self._events else None