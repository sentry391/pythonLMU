"""
Main Autonomous Entry Point

This is the main entry point for the autonomous LMU broadcasting system
with self-learning capabilities.

Features:
- Initialize all services
- Initialize learning components
- Graceful shutdown handling
- Command line arguments
- Configuration from environment variables
"""

import os
import sys

# Configure existing streams in place instead of swapping sys.stdout/stderr:
# wrapping them in new TextIOWrapper objects breaks frozen builds (no .buffer),
# double-buffers output and orphans libraries that keep the old stream refs (C6).
for _stream in (sys.stdout, sys.stderr):
    _reconfigure = getattr(_stream, 'reconfigure', None)
    if _reconfigure:
        try:
            _reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError, OSError):
            pass

import signal
import argparse
import logging
import time
from datetime import datetime
from typing import Optional

# Add src to path (handles both source and PyInstaller frozen modes)
if getattr(sys, 'frozen', False):
    _base_dir = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    for _candidate in (_base_dir, os.path.join(_base_dir, 'src')):
        if _candidate not in sys.path:
            sys.path.insert(0, _candidate)
    del _base_dir, _candidate
else:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from loguru import logger

# Services
from services.lmu_client import LmuClient
from services.race_data_service import RaceDataService
from services.telemetry_data_service import TelemetryDataService
from services.settings_service import SettingsService
from services.pinned_car_service import PinnedCarService
from services.driver_history_tracker import DriverHistoryTracker

# Autopilots (unified with learning support)
from autopilot.driver_autopilot import DriverAutopilot
from autopilot.camera_autopilot import CameraAutopilot

# Learning components
from core.feature_extractor import FeatureExtractor
from core.feedback_evaluator import FeedbackEvaluator
from core.learning_engine import LearningEngine
from core.metrics_dashboard import LearningDashboard

# Autoreplay (headless, no Qt UI needed)
from replays.auto_replay_manager import AutoReplayManager
from incidents.models import Incident, IncidentType, Severity

# Shared config application (persisted settings from the normal-mode UI)
from services.autopilot_settings_applier import apply_autopilot_settings


class AutonomousBroadcastingSystem:
    """
    Main system for autonomous broadcasting with self-learning.
    
    This class orchestrates all components:
    - LMU client connections
    - Race data services
    - Autopilots (driver and camera)
    - Learning engine
    - Metrics dashboard
    """
    
    def __init__(self, debug: bool = False, mock: bool = False, autoreplay: bool = True):
        """
        Initialize the autonomous system.
        
        Args:
            debug: Enable debug logging
            mock: Use mock shared memory data (no LMU needed)
            autoreplay: Enable automatic accident replays
        """
        self._debug = debug
        self._mock = mock
        self._autoreplay_enabled = autoreplay
        self._replay_in_progress = False
        self._last_replay_time = 0.0
        self._running = False
        self._shutdown_requested = False
        
        # Configure logging
        self._setup_logging()
        
        # Initialize components
        self._init_components()
        
        logger.info("=" * 50)
        logger.info("LMU BROADCASTING AUTONOMOUS SYSTEM")
        logger.info("=" * 50)
    
    def _setup_logging(self):
        """Configure logging."""
        # Remove default logger
        logger.remove()
        
        # Add console logger
        level = "DEBUG" if self._debug else "INFO"
        logger.add(
            sys.stderr,
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
            level=level
        )
        
        # Add file logger
        os.makedirs("logs", exist_ok=True)
        logger.add(
            f"logs/autonomous_{datetime.now():%Y%m%d_%H%M%S}.log",
            rotation="10 MB",
            retention="7 days",
            level="DEBUG"
        )
    
    def _init_components(self):
        """Initialize all system components."""
        logger.info("[System] Initializing components...")
        
        # Settings
        self._settings = SettingsService()
        self._settings.load()
        logger.info("[System] Settings loaded")
        
        # LMU Client
        api_url = os.getenv("LMU_API_URL", "http://localhost:6397")
        logger.info(f"[System] Connecting to LMU at {api_url}")
        self._client = LmuClient(base_url=api_url)
        
        # Race Data Service
        self._race_data = RaceDataService(self._client)
        self._race_data.start()
        logger.info("[System] Race data service started")
        
        # Telemetry Service
        self._telemetry = TelemetryDataService(use_mock=self._mock)
        self._telemetry.set_live_gate(lambda: not self._replay_in_progress)
        self._telemetry.start()
        logger.info(f"[System] Telemetry service initialized (mock: {self._mock})")
        
        # Pinned Car Service
        self._pinned_car = PinnedCarService()
        logger.info("[System] Pinned car service initialized")
        
        # History Tracker
        self._history_tracker = DriverHistoryTracker()
        logger.info("[System] History tracker initialized")
        
        # Learning Components
        self._feature_extractor = FeatureExtractor()
        self._feedback_evaluator = FeedbackEvaluator()
        
        # Learning Components - pasarlos a los autopilots
        # NO crear un LearningEngine separado - los autopilots crean el suyo propio
        model_dir = os.getenv("MODEL_DIR", "models")
        logger.info(f"[System] Learning models directory: {model_dir}")
        
        # Dashboard
        reports_dir = os.getenv("REPORTS_DIR", "reports")
        self._dashboard = LearningDashboard(output_dir=reports_dir)
        logger.info(f"[System] Dashboard initialized (reports: {reports_dir})")
        
        # Autopilots (unified with learning support)
        learning_enabled = os.getenv("LEARNING_ENABLED", "true").lower() == "true"
        
        self._driver_autopilot = DriverAutopilot(
            client=self._client,
            race_data=self._race_data,
            pinned_car_service=self._pinned_car,
            interval=int(os.getenv("DRIVER_INTERVAL", "10")),
            learning_enabled=learning_enabled
        )
        logger.info(f"[System] Driver autopilot initialized (learning: {learning_enabled})")
        
        self._camera_autopilot = CameraAutopilot(
            client=self._client,
            race_data=self._race_data,
            driver_autopilot=self._driver_autopilot,
            switch_interval=int(os.getenv("CAMERA_INTERVAL", "10")),
            learning_enabled=learning_enabled
        )
        logger.info(f"[System] Camera autopilot initialized (learning: {learning_enabled})")

        # Reuse the preferences saved by the normal-mode UI (classes, weights,
        # mode, cooldowns, camera roles/probabilities...). Environment variables
        # keep precedence over the persisted values so start_autonomous.bat
        # can still override intervals without touching settings.json.
        env_overrides = {}
        for env_key, setting_key in (
            ("DRIVER_INTERVAL", "autopilot_driver_interval"),
            ("CAMERA_INTERVAL", "autopilot_camera_interval"),
        ):
            env_value = os.getenv(env_key)
            if env_value:
                env_overrides[setting_key] = env_value
        apply_autopilot_settings(
            self._driver_autopilot,
            self._camera_autopilot,
            self._settings,
            overrides=env_overrides,
        )
        logger.info("[System] Autopilot settings applied from config/settings.json")
        
        # Auto Replay Manager (headless - uses threading.Timer, no Qt needed)
        self._auto_replay_manager = AutoReplayManager(main_window=None)
        self._auto_replay_manager.set_replay_callback(self._replay_incident)
        if self._autoreplay_enabled:
            self._auto_replay_manager.enable()
        logger.info(f"[System] Auto replay {'ENABLED' if self._autoreplay_enabled else 'DISABLED'}")
        
        # Telemetry impact handler (single accident detection source)
        self._telemetry.add_impact_handler(self._on_impact_detected)
        self._telemetry.add_incident_handler(self._on_classified_incident)
        logger.info("[System] Impact handler registered")
        
        # Track limits + fuel strategy handlers
        self._telemetry.add_track_limit_handler(self._on_track_limit_detected)
        self._telemetry.add_fuel_low_handler(self._on_fuel_low_detected)
        logger.info("[System] Track-limit & fuel handlers registered")
        
        logger.info("[System] All components initialized")
    
    def start(self):
        """Start the autonomous system."""
        logger.info("=" * 50)
        logger.info("STARTING AUTONOMOUS SYSTEM")
        logger.info("=" * 50)
        
        self._running = True
        
        # Start autopilots
        self._driver_autopilot.start()
        self._camera_autopilot.start()
        
        logger.info("[System] Autopilots started")
        
        # Print startup info
        self._print_startup_info()
    
    def stop(self):
        """Stop the autonomous system gracefully."""
        if not self._running:
            return
        
        logger.info("=" * 50)
        logger.info("STOPPING AUTONOMOUS SYSTEM")
        logger.info("=" * 50)
        
        self._running = False
        
        # Stop autopilots
        logger.info("[System] Stopping autopilots...")
        self._camera_autopilot.stop()
        self._driver_autopilot.stop()
        
        # Save models
        logger.info("[System] Saving learning models...")
        self._driver_autopilot.save_models()
        self._camera_autopilot.save_models()
        
        # Generate final report
        logger.info("[System] Generating final report...")
        self._generate_final_report()
        
        # Print final stats
        self._print_final_stats()
        
        # Stop services
        logger.info("[System] Stopping services...")
        self._race_data.stop()
        self._telemetry.stop()
        
        logger.info("[System] System stopped")
    
    def _print_startup_info(self):
        """Print startup information."""
        autoreplay_state = "ENABLED  (accidents only)" if self._autoreplay_enabled else "DISABLED"
        print(f"""
╔══════════════════════════════════════════════════════════╗
║                  AUTONOMOUS BROADCASTING                  ║
╠══════════════════════════════════════════════════════════╣
║                                                              ║
║  Driver Autopilot:  ENABLED  (with learning)                ║
║  Camera Autopilot: ENABLED  (with learning)                ║
║  Auto Replay:      {autoreplay_state:<38}║
║                                                              ║
║  Controls:                                                   ║
║    Ctrl+C        - Shutdown gracefully                      ║
║    D + Enter      - Print driver stats                      ║
║    C + Enter      - Print camera stats                      ║
║    L + Enter      - Print learning stats                    ║
║    R + Enter      - Generate report                         ║
║    TR + Enter     - Toggle auto replay                      ║
║    Q + Enter      - Quit                                   ║
║                                                              ║
╚══════════════════════════════════════════════════════════╝
        """)
    
    def _print_final_stats(self):
        """Print final statistics."""
        driver_stats = self._driver_autopilot.get_learning_stats()
        camera_stats = self._camera_autopilot.get_learning_stats()
        
        print(f"""
╔══════════════════════════════════════════════════════════╗
║                    FINAL STATISTICS                         ║
╠══════════════════════════════════════════════════════════╣
║  DRIVER AUTOPILOT:                                         ║
║    Total decisions:     {driver_stats.get('total_decisions', 0):>6}                         ║
║    ML decisions:        {driver_stats.get('ml_decisions', 0):>6}                         ║
║    Fallback decisions:  {driver_stats.get('fallback_decisions', 0):>6}                         ║
║    Early switches:      {driver_stats.get('early_switches', 0):>6}                         ║
║    Overtakes captured:  {driver_stats.get('overtakes_captured', 0):>6}                         ║
║    Avg feedback:        {driver_stats.get('avg_feedback', 0):>6.2f}                         ║
║                                                              ║
║  CAMERA AUTOPILOT:                                         ║
║    Total decisions:     {camera_stats.get('total_decisions', 0):>6}                         ║
║    ML decisions:         {camera_stats.get('ml_decisions', 0):>6}                         ║
║    Fallback decisions:   {camera_stats.get('fallback_decisions', 0):>6}                         ║
║    Avg feedback:         {camera_stats.get('avg_feedback', 0):>6.2f}                         ║
║                                                              ║
║  LEARNING ENGINE:                                          ║
║    Camera samples:       {driver_stats.get('camera_samples', 0):>6}                         ║
║    Driver samples:       {driver_stats.get('driver_samples', 0):>6}                         ║
║    Training count:       {driver_stats.get('training_count', 0):>6}                         ║
║                                                              ║
╚══════════════════════════════════════════════════════════╝
        """)
    
    def _generate_final_report(self):
        """Generate final HTML report."""
        try:
            # Get all learning data
            self._dashboard.record_decision('driver', 0.8, 'test')
            
            # Generate report
            report_path = self._dashboard.generate_report()
            logger.info(f"[System] Report generated: {report_path}")
        except Exception as e:
            logger.error(f"[System] Failed to generate report: {e}")
    
    def run_interactive(self):
        """Run in interactive mode."""
        self.start()
        
        try:
            while self._running and not self._shutdown_requested:
                try:
                    cmd = input("> ").strip().lower()
                    
                    if cmd == 'q':
                        break
                    elif cmd == 'd':
                        self._print_driver_stats()
                    elif cmd == 'c':
                        self._print_camera_stats()
                    elif cmd == 'l':
                        self._print_learning_stats()
                    elif cmd == 'r':
                        self._generate_report()
                    elif cmd == 'td':
                        self._toggle_driver_autopilot()
                    elif cmd == 'tc':
                        self._toggle_camera_autopilot()
                    elif cmd == 'tm':
                        self._toggle_ml_mode()
                    elif cmd == 'ta':
                        self._toggle_accident_focus()
                    elif cmd == 'tr':
                        self._toggle_autoreplay()
                    elif cmd == 'h':
                        self._print_help()
                    else:
                        print("Unknown command. Press 'h' for help.")
                        
                except EOFError:
                    break
                except KeyboardInterrupt:
                    print("\nShutdown requested...")
                    break
                    
        finally:
            self.stop()
    
    def _print_driver_stats(self):
        """Print driver autopilot statistics."""
        stats = self._driver_autopilot.get_learning_stats()
        print(f"\n[Driver Autopilot Stats]")
        print(f"  Total decisions: {stats.get('total_decisions', 0)}")
        print(f"  ML decisions: {stats.get('ml_decisions', 0)}")
        print(f"  Fallback: {stats.get('fallback_decisions', 0)}")
        print(f"  Avg feedback: {stats.get('avg_feedback', 0):.2f}")
        print(f"  Overtakes captured: {stats.get('overtakes_captured', 0)}")
    
    def _print_camera_stats(self):
        """Print camera autopilot statistics."""
        stats = self._camera_autopilot.get_learning_stats()
        print(f"\n[Camera Autopilot Stats]")
        print(f"  Total decisions: {stats.get('total_decisions', 0)}")
        print(f"  ML decisions: {stats.get('ml_decisions', 0)}")
        print(f"  Fallback: {stats.get('fallback_decisions', 0)}")
        print(f"  Avg feedback: {stats.get('avg_feedback', 0):.2f}")
    
    def _print_learning_stats(self):
        """Print learning engine statistics."""
        driver_stats = self._driver_autopilot.get_learning_stats()
        camera_stats = self._camera_autopilot.get_learning_stats()
        print(f"\n[Learning Engine Stats]")
        print(f"  Driver samples: {driver_stats.get('total_decisions', 0)}")
        print(f"  Camera samples: {camera_stats.get('total_decisions', 0)}")
        print(f"  Driver ML decisions: {driver_stats.get('ml_decisions', 0)}")
        print(f"  Camera ML decisions: {camera_stats.get('ml_decisions', 0)}")
    
    def _generate_report(self):
        """Generate and show report."""
        try:
            path = self._dashboard.generate_report()
            print(f"\n[Report] Generated: {path}")
        except Exception as e:
            print(f"\n[Error] Failed to generate report: {e}")
    
    def _print_help(self):
        """Print help."""
        print("""
Commands:
  d  - Driver autopilot statistics
  c  - Camera autopilot statistics  
  l  - Learning engine statistics
  r  - Generate HTML report
  td - Toggle Driver Autopilot (start/stop)
  tc - Toggle Camera Autopilot (start/stop)
  tm - Toggle ML Mode (on/off)
  ta - Toggle Accident Auto Focus (on/off)
  tr - Toggle Auto Replay (on/off)
  q  - Quit
  h  - Show this help
        """)
    
    def _toggle_driver_autopilot(self):
        """Toggle driver autopilot."""
        if self._driver_autopilot.is_active:
            self._driver_autopilot.stop()
            print("[Driver Autopilot] STOPPED")
        else:
            self._driver_autopilot.start()
            print("[Driver Autopilot] STARTED")
    
    def _toggle_camera_autopilot(self):
        """Toggle camera autopilot."""
        if self._camera_autopilot.is_active:
            self._camera_autopilot.stop()
            print("[Camera Autopilot] STOPPED")
        else:
            self._camera_autopilot.start()
            print("[Camera Autopilot] STARTED")
    
    def _toggle_ml_mode(self):
        """Toggle ML mode on driver autopilot."""
        current = self._driver_autopilot.is_learning_enabled()
        self._driver_autopilot._learning_enabled = not current
        self._camera_autopilot._learning_enabled = not current
        state = "ON" if not current else "OFF"
        print(f"[ML Mode] {state}")
    
    def _toggle_accident_focus(self):
        """Toggle accident autofocus (driver autopilot focuses the impacted car)."""
        if hasattr(self, '_driver_autopilot') and self._driver_autopilot:
            if hasattr(self._driver_autopilot, 'is_accident_autofocus'):
                current = self._driver_autopilot.is_accident_autofocus()
            else:
                current = getattr(self._driver_autopilot, '_accident_autofocus_enabled', True)
            self._driver_autopilot.set_accident_autofocus(not current)
            state = "ON" if not current else "OFF"
            print(f"[Accident Auto Focus] {state}")
        else:
            print("[Accident Auto Focus] Not available")
    
    def _toggle_autoreplay(self):
        """Toggle automatic accident replay (on/off)."""
        self._autoreplay_enabled = not self._autoreplay_enabled
        if hasattr(self, '_auto_replay_manager') and self._auto_replay_manager:
            if self._autoreplay_enabled:
                self._auto_replay_manager.enable()
            else:
                self._auto_replay_manager.disable()
        state = "ON" if self._autoreplay_enabled else "OFF"
        print(f"[Auto Replay] {state}")
    
    # ============== AUTO REPLAY (accidents only) ==============
    
    def _on_impact_detected(self, impact):
        """Handle a physical impact from telemetry - trigger autoreplay if enabled.

        Accidents are always forwarded by the telemetry service.  Accident
        autofocus (focusing the impacted car) is controlled by the driver
        autopilot independently; this method always notifies the autopilot
        and lets autoreplay decide based on its own enabled flag.
        """
        logger.info(f"[Autoreplay] Impact detected: magnitude={getattr(impact, 'magnitude', 0.0):.2f} on slot {getattr(impact, 'slot_id', 0)}")
        
        # Notify driver autopilot (event bus, impact state)
        if hasattr(self, '_driver_autopilot') and hasattr(self._driver_autopilot, 'on_impact_detected'):
            try:
                self._driver_autopilot.on_impact_detected(
                    getattr(impact, 'magnitude', 0.0),
                    getattr(impact, 'slot_id', 0)
                )
            except Exception as e:
                logger.debug(f"[Autoreplay] driver on_impact_detected error: {e}")
        
    def _on_classified_incident(self, incident):
        """Keep original severity, physical magnitude and participants."""
        if not self._autoreplay_enabled or self._replay_in_progress:
            return
        if incident.type != IncidentType.ACCIDENT:
            return
        car = self._race_data.get_car_by_slot(incident.driver_id)
        incident.driver_name = car.driver_name if car else "Unknown"
        incident.offset_seconds = 3
        self._auto_replay_manager.on_incident_detected(incident)

    def _on_track_limit_detected(self, event):
        """Handle a track-limit violation - notify the driver autopilot."""
        logger.info(
            f"[System] Track limit: slot={getattr(event, 'slot_id', 0)} "
            f"{getattr(event, 'driver_name', '')} - {getattr(event, 'violation_type', 'cut')}"
        )
        if hasattr(self, '_driver_autopilot') and hasattr(self._driver_autopilot, 'on_track_limit_detected'):
            try:
                self._driver_autopilot.on_track_limit_detected(event)
            except Exception as e:
                logger.debug(f"[System] driver on_track_limit_detected error: {e}")

    def _on_fuel_low_detected(self, event):
        """Handle a low-fuel / pit-stop prediction - notify the driver autopilot."""
        logger.info(
            f"[System] Fuel low: slot={getattr(event, 'slot_id', 0)} "
            f"{getattr(event, 'driver_name', '')} - {getattr(event, 'fuel_percent', 0.0):.1f}% "
            f"stop lap ~{getattr(event, 'predicted_stop_lap', 0)}"
        )
        if hasattr(self, '_driver_autopilot') and hasattr(self._driver_autopilot, 'on_fuel_low'):
            try:
                self._driver_autopilot.on_fuel_low(event)
            except Exception as e:
                logger.debug(f"[System] driver on_fuel_low error: {e}")
    
    def _build_incident(self, impact):
        """Build an Accident Incident from an impact event."""
        slot_id = getattr(impact, 'slot_id', 0)
        car = self._race_data.get_car_by_slot(slot_id) if slot_id > 0 else None
        session = self._race_data.get_session_info()
        event_time = getattr(impact, 'race_time', 0.0)
        if event_time <= 0 and session:
            event_time = getattr(session, 'current_event_time', 0.0)

        return Incident(
            type=IncidentType.ACCIDENT,
            severity=getattr(impact, 'severity', Severity.LIGHT),
            driver_id=slot_id,
            driver_name=car.driver_name if car else "Unknown",
            game_time=event_time,
            description=f"Impacto detectado por telemetría (mag {getattr(impact, 'magnitude', 0.0):.2f})",
            magnitude=getattr(impact, 'magnitude', 0.0),
            offset_seconds=3,
        )

    def _replay_incident(self, incident):
        """Execute a headless accident replay (called from AutoReplayManager thread)."""
        logger.info(f"[Autoreplay] Replaying incident: {incident.type_str} - "
                    f"{incident.driver_name} (slot {incident.driver_id})")

        driver_was_active = self._driver_autopilot.is_active
        camera_was_active = self._camera_autopilot.is_active
        self._replay_in_progress = True

        try:
            if driver_was_active:
                logger.info("[Autoreplay] Stopping driver autopilot")
                self._driver_autopilot.stop()
            if camera_was_active:
                logger.info("[Autoreplay] Stopping camera autopilot")
                self._camera_autopilot.stop()

            target_time = max(0, incident.game_time - incident.offset_seconds)

            session = self._race_data.get_session_info()
            current_time = getattr(session, 'current_event_time', 0.0) if session else 0.0
            if target_time > current_time:
                logger.warning(f"[Autoreplay] target {target_time:.0f}s > current {current_time:.0f}s, adjusting")
                target_time = max(0, current_time - incident.offset_seconds)

            # Enter replay mode
            if self._client.get_replay_status() is False:
                self._client.toggle_replay_active()
            time.sleep(0.5)

            if self._client.get_replay_status() is not True:
                logger.warning("[Autoreplay] Failed to confirm replay, returning to live")
                self._return_to_live(driver_was_active, camera_was_active)
                return

            if not self._client.set_replay_time(target_time):
                raise RuntimeError("Replay seek failed")
            logger.info(f"[Autoreplay] Replay time set to {target_time:.0f}s")

            if incident.driver_id > 0:
                if not self._client.focus_driver(incident.driver_id):
                    raise RuntimeError("Replay driver focus failed")
                logger.info(f"[Autoreplay] Focused on slot {incident.driver_id} ({incident.driver_name})")

            if not self._client.change_camera("CIRCUITO", incident.driver_id):
                raise RuntimeError("Replay camera selection failed")
            logger.info(f"[Autoreplay] Circuit camera selected")

            # Hold replay for the configured duration, refreshing focus
            duration = getattr(self._auto_replay_manager, '_replay_duration', 10)
            end_time = time.monotonic() + duration
            while self._running and time.monotonic() < end_time:
                if self._client.get_replay_status() is not True:
                    break
                if incident.driver_id > 0:
                    try:
                        self._client.focus_driver(incident.driver_id)
                    except Exception as e:
                        logger.debug(f"[Autoreplay] Focus refresh error: {e}")
                time.sleep(1)
            
            # Return to live
            self._return_to_live(driver_was_active, camera_was_active)
        except Exception as e:
            logger.error(f"[Autoreplay] Replay error: {e}")
            self._return_to_live(driver_was_active, camera_was_active)
        finally:
            self._replay_in_progress = False
    
    def _return_to_live(self, driver_was_active: bool, camera_was_active: bool):
        """Return to live mode and restart autopilots if they were active."""
        attempts = 0
        while self._running and not self._shutdown_requested:
            try:
                status = self._client.get_replay_status()
                if status is True:
                    self._client.toggle_replay_active()
                    time.sleep(0.5)
                    status = self._client.get_replay_status()
                if status is False:
                    logger.info("[Autoreplay] Back to live confirmed")
                    break
            except Exception as e:
                logger.warning(f"[Autoreplay] Return to live error: {e}")
            attempts += 1
            if attempts == 3:
                logger.error("[Autoreplay] Live status unknown; autopilots remain paused")
            time.sleep(1.0)
        else:
            return

        if not self._running or self._shutdown_requested:
            return
        
        if driver_was_active:
            try:
                self._driver_autopilot.start()
                logger.info("[Autoreplay] Driver autopilot restarted")
            except Exception as e:
                logger.error(f"[Autoreplay] Failed to restart driver autopilot: {e}")
        if camera_was_active:
            try:
                self._camera_autopilot.start()
                logger.info("[Autoreplay] Camera autopilot restarted")
            except Exception as e:
                logger.error(f"[Autoreplay] Failed to restart camera autopilot: {e}")


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="LMU Broadcasting - Autonomous System with Self-Learning",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main_autonomous.py                 # Run with real LMU client
  python main_autonomous.py --debug          # Run with debug logging
  python main_autonomous.py --mock           # Run with mock data (no LMU needed)
  python main_autonomous.py --autoreplay off # Run without automatic accident replays
  python main_autonomous.py --reset-learning # Reset learning and start fresh
        """
    )
    
    parser.add_argument(
        '--debug', '-d',
        action='store_true',
        help='Enable debug logging'
    )
    
    parser.add_argument(
        '--reset-learning', '-r',
        action='store_true',
        help='Reset all learning data before starting'
    )
    
    parser.add_argument(
        '--mock', '-m',
        action='store_true',
        help='Run with mock shared memory data (no LMU needed)'
    )
    
    parser.add_argument(
        '--autoreplay',
        choices=['on', 'off'],
        default='on',
        help='Enable or disable automatic accident replays (default: on)'
    )
    
    return parser.parse_args()


def main():
    """Main entry point."""
    args = parse_args()
    
    # Create system
    system = AutonomousBroadcastingSystem(
        debug=args.debug,
        mock=args.mock,
        autoreplay=(args.autoreplay == 'on')
    )
    
    # Reset learning if requested
    if args.reset_learning:
        print("\n[!] Resetting all learning data...")
        # Reset autopilots learning
        system._driver_autopilot.reset_learning()
        system._camera_autopilot.reset_learning()
        system._dashboard.reset()
        print("[!] Learning data reset complete\n")
    
    # Setup signal handlers
    def signal_handler(sig, frame):
        print("\n\n[Signal] Interrupt received, shutting down...")
        system._shutdown_requested = True
        system.stop()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Run interactive
    try:
        system.run_interactive()
    except Exception as e:
        logger.exception(f"[System] Fatal error: {e}")
        system.stop()
        sys.exit(1)
    
    print("\n[System] Goodbye!")
    sys.exit(0)


if __name__ == "__main__":
    main()
