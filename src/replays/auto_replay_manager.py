"""Auto Replay Manager - Sync version for LMU Broadcasting

Automatically triggers replays of the last incident when accident auto focus is ON.
"""

import time
import threading
import queue
from typing import Optional, Callable, Any
from PyQt6.QtCore import QTimer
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
        
        # State
        self._last_replay_time = 0.0
        self._replay_callback: Optional[Callable] = None
        self._replay_in_progress = False
        self._scheduled = False
        
        # Queue for replay requests - ensures FIFO order
        self._incident_queue: queue.Queue = queue.Queue(maxsize=5)
        
        # Thread
        self._lock = threading.Lock()
        self._qtimer: Optional[QTimer] = None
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
        if not self.is_active:
            return
        
        try:
            self._incident_queue.put_nowait(incident)
            logger.debug(f"[AutoReplay] Queued incident: {getattr(incident, 'driver_name', 'unknown')} (queue size: {self._incident_queue.qsize()})")
        except queue.Full:
            logger.warning(f"[AutoReplay] Queue full - dropping incident: {getattr(incident, 'driver_name', 'unknown')}")
            return
        
        # If no replay in progress, start processing queue
        if not self._replay_in_progress:
            self._process_queue()
    
    def _process_queue(self):
        """Process the next incident from the queue."""
        logger.info(f"[AutoReplay] _process_queue called (active={self.is_active}, in_progress={self._replay_in_progress}, queue_size={self._incident_queue.qsize()})")
        
        # Verificar estado SINCRONICO sin lock primero (evita deadlock)
        if not self.is_active:
            logger.warning("[AutoReplay] Not active, returning")
            return
        if self._replay_in_progress:
            logger.debug("[AutoReplay] Replay in progress, skipping")
            return
        
        # Check cooldown (sin lock primero para evitar deadlock)
        now = time.time()
        cooldown_remaining = self._cooldown - (now - self._last_replay_time)
        if cooldown_remaining > 0:
            logger.warning(f"[AutoReplay] Cooldown active ({cooldown_remaining:.1f}s remaining), will retry in 1s...")
            # Schedule retry - ejecutar fuera del lock
            if self._main:
                QTimer.singleShot(1000, self._process_queue)
            else:
                # Headless mode: retry via threading.Timer (no Qt event loop)
                self._schedule_thread(1.0, self._process_queue)
            return
        
        # Ahora adquirir lock solo para operaciones atómicas
        with self._lock:
            # Double-check dentro del lock
            if not self.is_active:
                return
            if self._replay_in_progress or self._scheduled:
                logger.debug("[AutoReplay] Replay in progress or scheduled, skipping")
                return
            
            try:
                incident = self._incident_queue.get_nowait()
                self._scheduled = True
                logger.info(f"[AutoReplay] Got incident from queue: {getattr(incident, 'driver_name', 'unknown')}")
            except queue.Empty:
                logger.warning("[AutoReplay] Queue is empty, returning")
                return
        
        # scheduling fuera del lock (evita bloquear UI)
        if self._main:
            delay_ms = int(self._delay_before_replay * 1000)
            if self._qtimer:
                self._qtimer.stop()
                self._qtimer.deleteLater()
            self._qtimer = QTimer(self._main)
            self._qtimer.timeout.connect(
                lambda inc=incident: self._execute_queued_replay(inc)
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
                incident,
            )
    
    def _execute_queued_replay(self, incident: Any):
        """Execute the queued replay for a pending incident."""
        with self._lock:
            self._scheduled = False
            if not self.is_active or self._replay_in_progress:
                return
            
            self._replay_in_progress = True
            # Update time BEFORE callback to avoid cooldown stuck on error
            self._last_replay_time = time.time()
        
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
                self._last_replay_time = time.time()
            except Exception as e:
                logger.error(f"[AutoReplay] Force replay error: {e}")
    
    def get_status(self) -> dict:
        """Get current status."""
        now = time.time()
        cooldown_remaining = max(0, self._cooldown - (now - self._last_replay_time))
        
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
