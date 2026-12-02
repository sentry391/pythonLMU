"""Auto Replay Manager - Sync version for LMU Broadcasting

Automatically triggers replays of the last incident when accident auto focus is ON.
"""

import time
import threading
import queue
from typing import Optional, Callable, Any
from loguru import logger


class AutoReplayManager:
    """
    Automatically replays the last incident.
    
    Works in conjunction with accident auto focus. When both are enabled,
    it triggers a replay of the most recent incident after a short delay.
    """
    
    def __init__(self, main_window=None):
        self._enabled = False
        self._replay_duration = 10  # seconds
        self._cooldown = 12  # seconds between replays
        self._delay_before_replay = 1  # seconds to wait after incident
        self._main = main_window
        self._qtimer_type = None
        if main_window is not None:
            # Only legacy Qt hosts need the GUI-thread timer implementation.
            from PyQt6.QtCore import QTimer
            self._qtimer_type = QTimer
        
        # State
        self._last_replay_time = 0.0
        self._replay_callback: Optional[Callable] = None
        self._replay_in_progress = False
        self._scheduled = False
        self._retry_scheduled = False
        self._generation = 0
        self._recent_incidents = {}
        
        # Queue for replay requests - ensures FIFO order
        self._incident_queue: queue.Queue = queue.Queue(maxsize=5)
        
        # Thread
        self._lock = threading.Lock()
        self._qtimer: Optional[Any] = None
        self._thread_timer: Optional[threading.Timer] = None
        # Headless timers still pending (cooldown retry / scheduled replay) so
        # they can be cancelled on disable() instead of accumulating.
        self._pending_timers = set()
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    @property
    def is_active(self) -> bool:
        """Auto replay is driven only by its own enabled flag.
        
        It no longer depends on accident autofocus: replays always trigger
        when enabled regardless of the driver autopilot focus preference.
        """
        return self._enabled
    
    @property
    def is_replay_in_progress(self) -> bool:
        """Check if a replay is currently executing."""
        return self._replay_in_progress
    
    def enable(self):
        """Enable auto replay."""
        self._enabled = True
        logger.info("[AutoReplay] Enabled")
    
    def disable(self):
        """Disable auto replay."""
        self._enabled = False
        self._cancel_pending()
        logger.info("[AutoReplay] Disabled")
    
    def set_accident_focus_enabled(self, enabled: bool):
        """Kept for API compatibility; auto replay is independent of autofocus."""
        logger.debug("[AutoReplay] set_accident_focus_enabled ignored (autoreplay independent of autofocus)")
    
    def set_replay_duration(self, duration: int):
        self._replay_duration = max(5, min(30, duration))
    
    def set_cooldown(self, cooldown: int):
        self._cooldown = max(5, min(60, cooldown))
    
    def set_delay(self, delay: int):
        self._delay_before_replay = max(1, min(10, delay))
    
    def set_replay_callback(self, callback: Callable):
        """Set the callback to trigger a replay."""
        self._replay_callback = callback
    
    def on_incident_detected(self, incident: Any):
        """
        Called when an incident is detected.
        
        If auto replay is active, adds incident to queue.
        Queue ensures FIFO order - multiple incidents will replay in sequence.
        """
        with self._lock:
            if not self.is_active:
                return
            now = time.monotonic()
            self._recent_incidents = {
                key: seen for key, seen in self._recent_incidents.items()
                if now - seen < 30.0
            }
            driver_id = getattr(incident, "driver_id", None)
            game_time = getattr(incident, "game_time", None)
            if driver_id is not None and game_time is not None:
                key = (driver_id, float(game_time))
                if any(k[0] == driver_id and abs(k[1] - key[1]) < 0.5
                       for k in self._recent_incidents):
                    return
            else:
                key = None
            try:
                self._incident_queue.put_nowait(incident)
            except queue.Full:
                logger.warning("[AutoReplay] Queue full - dropping incident")
                return
            if key is not None:
                self._recent_incidents[key] = now
        self._process_queue()

    def _retry_queue(self, generation):
        with self._lock:
            if generation != self._generation:
                return
            self._retry_scheduled = False
        self._process_queue()

    def _process_queue(self):
        """Reserve at most one replay or cooldown retry."""
        with self._lock:
            if (not self.is_active or self._replay_in_progress or
                    self._scheduled or self._retry_scheduled or
                    self._incident_queue.empty()):
                return
            generation = self._generation
            remaining = self._cooldown - (time.monotonic() - self._last_replay_time)
            if self._last_replay_time and remaining > 0:
                self._retry_scheduled = True
                incident = None
            else:
                incident = self._incident_queue.get_nowait()
                self._scheduled = True
        if incident is None:
            if self._main is not None:
                self._qtimer_type.singleShot(max(1, int(remaining * 1000)), 
                                  lambda: self._retry_queue(generation))
            else:
                self._schedule_thread(remaining, self._retry_queue, generation)
            return

        # scheduling fuera del lock (evita bloquear UI)
        if self._main is not None:
            delay_ms = int(self._delay_before_replay * 1000)
            if self._qtimer:
                self._qtimer.stop()
                self._qtimer.deleteLater()
            self._qtimer = self._qtimer_type(self._main)
            self._qtimer.timeout.connect(
                lambda inc=incident: self._execute_queued_replay(inc, generation)
            )
            self._qtimer.setSingleShot(True)
            self._qtimer.start(delay_ms)
            
            logger.info(
                f"[AutoReplay] Scheduled replay: "
                f"{getattr(incident, 'type_str', 'unknown')} - "
                f"{getattr(incident, 'driver_name', 'unknown')} "
                f"(in {self._delay_before_replay}s, queue: {self._incident_queue.qsize()})"
            )
        else:
            self._schedule_thread(
                self._delay_before_replay,
                self._execute_queued_replay,
                incident, generation,
            )
    
    def _execute_queued_replay(self, incident: Any, generation=None):
        """Execute the queued replay for a pending incident."""
        with self._lock:
            if generation is not None and generation != self._generation:
                return
            self._scheduled = False
            if not self.is_active or self._replay_in_progress:
                return
            
            self._replay_in_progress = True
            # Update time BEFORE callback to avoid cooldown stuck on error
            self._last_replay_time = time.monotonic()
        
        # Execute outside lock to avoid blocking
        if self._replay_callback:
            try:
                logger.info(
                    f"[AutoReplay] Triggering replay: "
                    f"{getattr(incident, 'type_str', 'unknown')} - "
                    f"{getattr(incident, 'driver_name', 'unknown')}"
                )
                self._replay_callback(incident)
            except Exception as e:
                logger.error(f"[AutoReplay] Replay callback error: {e}")
        
        with self._lock:
            self._replay_in_progress = False
        
        # Process next item in queue if any
        self._process_queue()
    
    def _execute_replay(self, incident: Any):
        """Legacy method - now redirects to queued version."""
        self._execute_queued_replay(incident)
    
    def _schedule_thread(self, delay, fn, *args):
        """Schedule a cancellable headless timer, tracked for cleanup."""
        t = threading.Timer(
            delay,
            lambda: self._timer_finish(t, fn, *args),
        )
        t.daemon = True
        with self._lock:
            self._pending_timers.add(t)
        t.start()
        return t

    def _timer_finish(self, t, fn, *args):
        with self._lock:
            self._pending_timers.discard(t)
        fn(*args)

    def _cancel_pending(self):
        """Cancel any pending replay."""
        if self._qtimer:
            self._qtimer.stop()
            self._qtimer = None
        # Cancel pending headless timers so they cannot fire after disable.
        with self._lock:
            self._scheduled = False
            self._retry_scheduled = False
            self._generation += 1
            self._recent_incidents.clear()
            for t in list(self._pending_timers):
                t.cancel()
            self._pending_timers.clear()
        # Clear queue
        while not self._incident_queue.empty():
            try:
                self._incident_queue.get_nowait()
            except queue.Empty:
                break
    
    def force_trigger(self, incident: Any):
        """Force trigger a replay immediately (bypasses cooldown)."""
        if self._replay_callback:
            try:
                self._replay_callback(incident)
                self._last_replay_time = time.monotonic()
            except Exception as e:
                logger.error(f"[AutoReplay] Force replay error: {e}")
    
    def get_status(self) -> dict:
        """Get current status."""
        now = time.monotonic()
        cooldown_remaining = max(0, self._cooldown - (now - self._last_replay_time)) if self._last_replay_time else 0
        
        return {
            'enabled': self._enabled,
            'active': self.is_active,
            'cooldown_remaining': cooldown_remaining,
            'queue_size': self._incident_queue.qsize(),
            'replay_in_progress': self._replay_in_progress,
            'replay_duration': self._replay_duration,
            'delay': self._delay_before_replay,
        }
    
    def stop(self):
        """Stop and cleanup."""
        self._enabled = False
        self._cancel_pending()
