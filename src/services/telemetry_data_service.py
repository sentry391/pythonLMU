"""Telemetry Data Service"""
import asyncio
import threading
import time
from typing import Optional, Callable, List
from loguru import logger
from dataclasses import dataclass

from sharedmemory.lmu_shared_memory_reader import LMUSharedMemoryReader, MockSharedMemoryReader
from incidents.incident_detector import IncidentDetector
from incidents.contact_evidence import ContactEvidence
from services.telemetry_cpu import TelemetryCpuWindow
from incidents.models import Incident, Severity
from incidents.diagnostics import shared_diagnostics
from autopilot.race_monitors import (
    TrackLimitEvent, FuelEvent, TrackLimitsMonitor, FuelMonitor,
)


@dataclass
class ImpactEvent:
    magnitude: float
    slot_id: int
    timestamp: float
    race_time: float = 0.0


class TelemetryDataService:
    """Service for reading telemetry data from LMU"""

    def __init__(self, shared_memory_reader: Optional[LMUSharedMemoryReader] = None, use_mock: bool = False):
        if use_mock:
            if shared_memory_reader is not None and not isinstance(shared_memory_reader, MockSharedMemoryReader):
                raise ValueError("DEMO mode requires a mock shared memory reader")
            self._reader = shared_memory_reader if shared_memory_reader is not None else MockSharedMemoryReader()
        else:
            self._reader = shared_memory_reader if shared_memory_reader is not None else LMUSharedMemoryReader()

        self._running = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._task: Optional[asyncio.Task] = None
        self._lifecycle_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._impact_callbacks: List[Callable[[ImpactEvent], None]] = []
        self._incident_callbacks: List[Callable[[Incident], None]] = []
        self._track_limit_callbacks: List[Callable[[TrackLimitEvent], None]] = []
        self._fuel_low_callbacks: List[Callable[[FuelEvent], None]] = []

        # Incident engine (port of the C++ broadcast incident pipeline)
        self._incident_detector = IncidentDetector()
        self.contact_evidence = ContactEvidence()
        self._native_contact_evidence_enabled = False
        self._live_gate = None
        self._detection_suspended = False
        self._standings_snapshot = None
        self._editorial_snapshot = None
        self._last_detection_diagnostic = 0.0
        self._poll_interval = 0.1
        self._secondary_key = None
        self._last_secondary_et = None
        self._last_snapshot_wall = None

        # Race monitors (track limits + fuel strategy)
        self._track_limits_monitor = TrackLimitsMonitor()
        self._fuel_monitor = FuelMonitor()
        self._track_limits_monitor.add_listener(self._dispatch_track_limit)
        self._fuel_monitor.add_listener(self._dispatch_fuel_low)

        # State
        self._last_speed = {}
        self._last_position = {}

    def set_poll_interval_ms(self, milliseconds):
        """Set before starting the service; preserve slower legacy launchers."""
        if self._running or milliseconds not in (25, 50, 100, 250):
            raise ValueError('Unsupported telemetry interval or service already running')
        self._poll_interval = milliseconds / 1000.0

    def set_native_contact_evidence(self, enabled):
        self._native_contact_evidence_enabled = bool(enabled)
        if not enabled:
            self.contact_evidence.clear()

    @property
    def is_shared_memory_connected(self) -> bool:
        return self._reader.is_connected

    @property
    def impact_detected(self):
        """Event: impact detected (legacy)"""
        return self._impact_callbacks

    @property
    def incident_detected(self):
        """Event: classified incident detected (Incident model)"""
        return self._incident_callbacks

    def add_impact_handler(self, callback: Callable[[ImpactEvent], None]):
        """Add handler for legacy impact events"""
        self._impact_callbacks.append(callback)

    def add_incident_handler(self, callback: Callable[[Incident], None]):
        """Add handler for classified incidents from the incident engine."""
        self._incident_callbacks.append(callback)

    def add_track_limit_handler(self, callback: Callable[[TrackLimitEvent], None]):
        """Add handler for track-limit violation events (cuts/penalty/invalidated lap)."""
        self._track_limit_callbacks.append(callback)

    def add_fuel_low_handler(self, callback: Callable[[FuelEvent], None]):
        """Add handler for low-fuel / pit-stop prediction events."""
        self._fuel_low_callbacks.append(callback)

    def _run_loop(self):
        """Own the telemetry loop and release its reader only after polling ends."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        task = loop.create_task(self._update_loop())
        self._task = task
        try:
            loop.run_until_complete(task)
        except asyncio.CancelledError:
            pass
        finally:
            loop.close()
            self._loop = None
            self._task = None
            self._running = False
            self._reader.disconnect()

    def start(self):
        """Start the telemetry service."""
        with self._lifecycle_lock:
            if self._running:
                return
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("Previous telemetry worker has not stopped")
            self._reader.connect()
            self._running = True
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
        logger.info("[Telemetry] Started")

    def stop(self):
        """Request cancellation without disconnecting an active reader."""
        with self._lifecycle_lock:
            self._running = False
            loop, task, worker = self._loop, self._task, self._thread
            if loop is not None and task is not None:
                try:
                    loop.call_soon_threadsafe(task.cancel)
                except RuntimeError:
                    pass  # The worker may already be closing its loop.
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=2)
        with self._lifecycle_lock:
            if self._thread is worker and worker is not None:
                if worker.is_alive():
                    logger.warning("[Telemetry] Worker still stopping")
                    return
                self._thread = None
        logger.info("[Telemetry] Stopped")

    def set_live_gate(self, gate: Callable[[], bool]):
        """Local application replay ownership gate (no network polling)."""
        self._live_gate = gate

    def get_standings_snapshot(self, max_age=1.0):
        """Return the recent live scoring snapshot without a new SHM read."""
        snapshot = self._standings_snapshot
        if snapshot is None or time.monotonic() - snapshot[0] > max_age:
            return None
        if self._live_gate is not None and self._live_gate() is not True:
            return None
        return snapshot[1:]

    def get_editorial_snapshot(self, max_age=1.0):
        """Reuse a published SHM frame; no SDK or HTTP call on the UI thread."""
        snapshot = self._editorial_snapshot
        if snapshot is None or not 0 <= time.monotonic() - snapshot[0] <= max_age:
            return None
        if self._live_gate is not None and self._live_gate() is not True:
            return None
        return snapshot[1]

    def _analyze_live_state(self, game_state):
        live = self._live_gate is None or self._live_gate() is True
        now = time.monotonic()
        if now - self._last_detection_diagnostic >= 5.0:
            self._last_detection_diagnostic = now
            shared_diagnostics().record('detector_input', live_allowed=live,
                game_phase=game_state.game_phase, game_time=game_state.game_time,
                drivers=len(game_state.drivers),
                impacts=sum(bool(d.has_impact) for d in game_state.drivers),
                impact_samples=[dict(slot=d.id, impact_et=d.last_impact_et,
                    impact_magnitude=d.last_impact_magnitude,
                    dents=list(d.dent_severity), detached=d.has_detached_parts,
                    speed=d.speed, yaw_rate=d.yaw_rate) for d in game_state.drivers])
        if not live:
            self.contact_evidence.clear()
            self._detection_suspended = True
            self._standings_snapshot = None
            self._editorial_snapshot = None
            self._secondary_key = None
            self._last_secondary_et = None
            self._last_snapshot_wall = None
            return
        if self._detection_suspended:
            self._incident_detector.reseed()
            self._track_limits_monitor.reset()
            self._fuel_monitor.reset()
            self._detection_suspended = False
        if self._native_contact_evidence_enabled:
            self.contact_evidence.observe(game_state)
        key = (game_state.session, game_state.track_name, game_state.game_phase)
        et = game_state.game_time
        reset = (key != self._secondary_key or self._last_secondary_et is None
                 or et < self._last_secondary_et or bool(game_state.slot_resets))
        if reset or self._last_snapshot_wall is None or now - self._last_snapshot_wall >= .25:
            self._last_snapshot_wall = now
            # The reader builds a new GameState per call. Publish by reference
            # after capture; downstream editorial consumers are read-only.
            self._editorial_snapshot = (now, game_state)
            self._standings_snapshot = (now, et, {
            d.id: (d.name, d.laps_completed, d.gap_leader, d.gap_next,
                   d.last_lap_time, d.best_lap_time, d.fuel_liters,
                   d.fuel_capacity, d.battery_percent,
                   d.front_tire_compound, d.rear_tire_compound)
                for d in game_state.drivers
            })
        for inc in self._incident_detector.analyze(game_state):
            self._dispatch_incident(inc, game_state.game_time)
        # Keep edge-sensitive track/fuel monitoring at its previous game-time
        # cadence, and process slot/session changes immediately.
        if reset or et - self._last_secondary_et + 1e-9 >= .1:
            self._secondary_key = key
            self._last_secondary_et = et
            self._track_limits_monitor.analyze(game_state)
            self._fuel_monitor.analyze(game_state)

    async def _update_loop(self):
        """Main update loop"""
        cpu = TelemetryCpuWindow()
        while self._running:
            try:
                cycle_wall = time.monotonic()
                started = time.thread_time()
                # The full game state already reads telemetry and scoring and
                # refreshes the reader's caches. The legacy player-only read
                # fed an empty hook and could reparse all telemetry on cache miss.
                # Explicit get_current_telemetry() remains available to callers.
                game_state = self._reader.get_game_state()
                read_finished = time.thread_time()
                if game_state is not None:
                    self._analyze_live_state(game_state)
                else:
                    if (not self._reader.is_connected or
                            (self._live_gate is not None and self._live_gate() is not True)):
                        self.contact_evidence.clear()
                    else:
                        self.contact_evidence.note_missing_frame()
                    self._standings_snapshot = None
                    self._editorial_snapshot = None
                    self._secondary_key = None
                    self._last_secondary_et = None
                    self._last_snapshot_wall = None
                    now = time.monotonic()
                    if now - self._last_detection_diagnostic >= 5.0:
                        self._last_detection_diagnostic = now
                        shared_diagnostics().record('detector_no_state', connected=self._reader.is_connected)
                    if not self._reader.is_connected:
                        self._reader.connect()

                cpu.add_cycle(read_finished - started, time.thread_time() - read_finished)
                report = cpu.report_if_due()
                if report is not None:
                    shared_diagnostics().record('telemetry_cpu_window',
                        native_contacts=self._native_contact_evidence_enabled,
                        target_interval_ms=round(self._poll_interval * 1000), **report)
                # Target start-to-start interval, no catch-up burst on overrun.
                await asyncio.sleep(max(.005, self._poll_interval - (time.monotonic() - cycle_wall)))
            except asyncio.CancelledError:
                break
            except Exception as e:
                self._editorial_snapshot = None
                logger.error(f"[Telemetry] Update error: {e}")
                await asyncio.sleep(1)

    def _dispatch_incident(self, incident: Incident, game_time: float):
        """Forward a classified incident to all registered handlers.

        Impact handlers (e.g. driver autopilot focus, auto-replay in
        autonomous mode) and incident handlers (UI list, manual replay)
        are *always* called.  Policy decisions live in the consumers
        (DriverAutopilot controls accident autofocus, ReplayManager
        controls replay independently).
        """
        race_time = incident.game_time if incident.game_time > 0 else game_time
        timestamp = time.time()

        impact = ImpactEvent(
            magnitude=self._severity_magnitude(incident),
            slot_id=incident.driver_id,
            timestamp=timestamp,
            race_time=race_time,
        )
        for callback in self._impact_callbacks:
            try:
                callback(impact)
            except Exception as e:
                logger.error(f"[Telemetry] Impact callback error: {e}")

        for callback in self._incident_callbacks:
            try:
                callback(incident)
            except Exception as e:
                logger.error(f"[Telemetry] Incident callback error: {e}")

    def _dispatch_track_limit(self, event: TrackLimitEvent):
        """Forward a track-limit violation to all registered handlers."""
        for callback in self._track_limit_callbacks:
            try:
                callback(event)
            except Exception as e:
                logger.error(f"[Telemetry] Track-limit callback error: {e}")

    def _dispatch_fuel_low(self, event: FuelEvent):
        """Forward a low-fuel / pit-stop prediction to all registered handlers."""
        for callback in self._fuel_low_callbacks:
            try:
                callback(event)
            except Exception as e:
                logger.error(f"[Telemetry] Fuel callback error: {e}")

    @staticmethod
    def _severity_magnitude(incident: Incident) -> float:
        """Map incident severity to a 0..1 magnitude for legacy handlers."""
        mapping = {
            Severity.LIGHT: 0.3,
            Severity.MODERATE: 0.5,
            Severity.SEVERE: 0.7,
            Severity.CRITICAL: 1.0,
        }
        return mapping.get(incident.severity, 0.5)

    def _process_telemetry(self, data: dict):
        """Process telemetry data"""
        # Could add telemetry-based scoring here
        pass

    def _process_graphics(self, data: dict):
        """Process graphics data"""
        # Could detect game state changes here
        pass

    def get_current_telemetry(self) -> Optional[dict]:
        """Get current telemetry snapshot"""
        return self._reader.get_realtime_data()

    def get_graphics(self) -> Optional[dict]:
        """Get current graphics data"""
        return self._reader.get_graphics_data()
