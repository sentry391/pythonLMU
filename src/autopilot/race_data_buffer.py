"""Race Data Buffer - Thread-safe buffer for race telemetry data

This module implements a Producer-Consumer pattern to separate data capture
from decision making, preventing network latency from affecting camera switching.
"""
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Dict, Any

from models.race_car import RaceCar


@dataclass
class RaceDataSnapshot:
    """Immutable snapshot of race data at a point in time."""
    cars: List[RaceCar]
    session_info: Any
    timestamp: datetime = field(default_factory=datetime.now)
    
    @property
    def age_ms(self) -> float:
        """Get age of snapshot in milliseconds."""
        return (datetime.now() - self.timestamp).total_seconds() * 1000


class RaceDataBuffer:
    """
    Thread-safe buffer for race data.
    
    Producer thread (data fetcher) writes to this buffer,
    Consumer thread (decision maker) reads from it.
    
    Uses a lock to ensure thread safety and provides
    non-blocking reads for the latest snapshot.
    """
    
    def __init__(self, max_age_ms: float = 1000.0):
        """
        Initialize the buffer.
        
        Args:
            max_age_ms: Maximum age of data before considering it stale (default 1s)
        """
        self._lock = threading.RLock()
        self._snapshot: Optional[RaceDataSnapshot] = None
        self._max_age_ms = max_age_ms
        self._last_update: datetime = datetime.now()
        self._update_count: int = 0
        self._producer_active: bool = False
        
    def write(self, cars: List[RaceCar], session_info: Any = None):
        """
        Write new race data to buffer (Producer thread).
        
        Args:
            cars: List of RaceCar objects
            session_info: Optional session info
        """
        with self._lock:
            self._snapshot = RaceDataSnapshot(
                cars=cars,
                session_info=session_info,
                timestamp=datetime.now()
            )
            self._last_update = datetime.now()
            self._update_count += 1
    
    def read(self) -> Optional[RaceDataSnapshot]:
        """
        Read latest race data snapshot (Consumer thread).
        
        Returns:
            Latest snapshot or None if no data available
        """
        with self._lock:
            if self._snapshot is None:
                return None
            
            if self._is_stale():
                return None
            
            return self._snapshot
    
    def read_cars(self) -> List[RaceCar]:
        """
        Get latest list of cars from buffer.
        
        Returns:
            List of RaceCar objects, or empty list if no data
        """
        snapshot = self.read()
        return snapshot.cars if snapshot else []
    
    def read_session_info(self) -> Any:
        """Get latest session info from buffer."""
        snapshot = self.read()
        return snapshot.session_info if snapshot else None
    
    def _is_stale(self) -> bool:
        """Check if current data is stale."""
        age_ms = (datetime.now() - self._last_update).total_seconds() * 1000
        return age_ms > self._max_age_ms
    
    @property
    def is_fresh(self) -> bool:
        """Check if buffer has fresh data."""
        with self._lock:
            return self._snapshot is not None and not self._is_stale()
    
    @property
    def age_ms(self) -> float:
        """Get age of current data in milliseconds."""
        with self._lock:
            if self._snapshot is None:
                return float('inf')
            return self._snapshot.age_ms
    
    @property
    def update_count(self) -> int:
        """Get number of updates received."""
        with self._lock:
            return self._update_count
    
    def clear(self):
        """Clear the buffer."""
        with self._lock:
            self._snapshot = None
    
    def set_producer_active(self, active: bool):
        """Set producer active state."""
        with self._lock:
            self._producer_active = active
    
    @property
    def producer_active(self) -> bool:
        """Check if producer is active."""
        with self._lock:
            return self._producer_active


class RaceDataProducer:
    """
    Producer that continuously fetches race data from LMU.
    
    Runs in a separate thread, writing to the shared buffer.
    """
    
    def __init__(
        self,
        buffer: RaceDataBuffer,
        race_data_service,
        poll_interval_ms: float = 500.0
    ):
        """
        Initialize the producer.
        
        Args:
            buffer: Shared RaceDataBuffer
            race_data_service: Service to fetch data from
            poll_interval_ms: Polling interval in milliseconds
        """
        self._buffer = buffer
        self._race_data = race_data_service
        self._poll_interval = poll_interval_ms / 1000.0
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        
    def start(self):
        """Start the producer thread."""
        with self._lock:
            if self._running:
                return
            
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("Previous race data producer has not stopped")
            self._stop_event.clear()
            self._running = True
            self._buffer.set_producer_active(True)
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
    
    def stop(self):
        """Stop the producer thread."""
        with self._lock:
            if not self._running:
                return
            
            self._running = False
            self._stop_event.set()
            self._buffer.set_producer_active(False)
            worker = self._thread

        if worker and worker is not threading.current_thread():
            worker.join(timeout=2.0)
        with self._lock:
            if self._thread is worker and worker is not None and not worker.is_alive():
                self._thread = None
    
    def _run(self):
        """Main producer loop."""
        while self._running:
            try:
                getter = getattr(self._race_data, "get_control_snapshot", None)
                pair = getter() if callable(getter) else None
                if isinstance(pair, tuple) and len(pair) == 2:
                    cars, session_info = pair
                else:
                    cars = self._race_data.get_latest_race_data()
                    session_info = self._race_data.get_session_info()
                
                if not self._stop_event.is_set():
                    self._buffer.write(cars, session_info)
                
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning(f"[RaceDataProducer] Error: {e}")
            
            self._stop_event.wait(self._poll_interval)
    
    @property
    def is_running(self) -> bool:
        """Check if producer is running."""
        with self._lock:
            return self._running
