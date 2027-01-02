"""LMU Broadcasting - ImGui entry point.

Replaces the PyQt6 GUI (src/main.py) with a Dear ImGui dashboard while reusing
the Qt-free services/autopilots/replay backend.
"""

import os
import sys
import threading
import time
import argparse

from loguru import logger

if getattr(sys, "frozen", False):
    script_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
else:
    script_dir = os.path.dirname(os.path.abspath(__file__))
if script_dir not in sys.path:
    sys.path.append(script_dir)

logger.add("logs/lmu_broadcasting_imgui.log", rotation="10 MB", retention="7 days")

from services.service_initializer import ServiceInitializer
from autopilot.driver_autopilot import DriverAutopilot
from autopilot.camera_autopilot import CameraAutopilot
from autopilot.autopilot_settings import AutopilotMode
from core.camera_system import CameraSystem, CAMERA_PRESETS
from incidents.replay_manager import ReplayManager, ReplayIncidentEvent
from incidents.models import IncidentType, Severity, GameState, accident_shown
from services.lmu_replay_controller import LmuReplayController

try:
    from services.lmu_websocket_client import LmuWebSocketClient
    WEBSOCKET_AVAILABLE = True
except ImportError:
    WEBSOCKET_AVAILABLE = False
    LmuWebSocketClient = None


class UiState:
    """Immutable-ish snapshot of what the dashboard renders each frame."""

    def __init__(self):
        self.rest_ok = False
        self.control_ready = True
        self.ws_ok = False
        self.sm_ok = False
        self.accidents_enabled = True
        self.session = None
        self.standings = []
        self.candidates = []
        self.focused = None
        self.dap_active = False
        self.cap_active = False
        self.ml_enabled = False
        self.random_mode = False
        self.lstm_enabled = False
        self.lstm_unavailable_reason = ""
        self.training_recording = False
        self.training_requested = False
        self.adaptive_requested = False
        self.dap_requested = False
        self.cap_requested = False
        self.training_samples = 0
        self.adaptive_enabled = False
        self.adaptive_stats = {"status": "disabled"}
        self.hybrid_review_requested = False
        self.hybrid_review = {"state": "blocked", "reasons": ["manual_review_disabled"], "actuation_enabled": False}
        self.editorial_stats = {}
        self.timed_lap_events = ()
        self.mode = None
        self.replay_active = False
        self.replay_in_progress = False
        self.replay_state_name = "Idle"
        self.replay_cooldown_remaining = 0.0
        self.replay_cooldown_seconds = 0.0
        self.replay_queue = []
        self.incidents = []
        self.pinned = None
        self.focused_slot = -1
        self.focused_driver = ""
        self.last_status = ""
        self.cameras = []
        self.camera_manual = None
        self.last_impact_text = ""
        self.session_time = 0.0

        self.autopilot_interval = 10.0
        self.dap_current_slot = 0
        self.dap_current_name = ""
        self.preferred_cars = []
        self.custom_weights = {}
        self.enabled_classes = []
        self.autopilot_stats = {}
        self.camera_interval = 10.0
        self.camera_min_cooldown = 8.0
        self.cam_active_name = "CIRCUITO"


class BroadcastBackend:
    """Qt-free orchestration: services, autopilots and replay wiring."""

    def __init__(self, mock: bool = False, native_contacts: bool = False, telemetry_ms: int = 50, camera_diagnostics: bool = False):
        self._lock = threading.Lock()
        self._incidents_lock = threading.Lock()

        services = ServiceInitializer.create_services(use_mock=mock)
        self.client = services["client"]
        self.race_data = services["race_data"]
        if not mock:
            self.race_data.enable_transition_guard()
        self.telemetry = services["telemetry"]
        self.telemetry.set_poll_interval_ms(telemetry_ms)
        self.pinned_car = services["pinned_car"]
        self.history_tracker = services["history_tracker"]
        self.hybrid_data = services["hybrid_data"]
        self.replay_events = services["replay_events"]
        self.overlay_server = services["overlay_server"]
        self.settings = services["settings"]

        self.driver_autopilot = DriverAutopilot(
            self.client, self.race_data, self.pinned_car,
            interval=10, use_enhanced=True, learning_enabled=True,
            shared_memory_reader=(
                self.hybrid_data._shared_memory_reader
                if hasattr(self.hybrid_data, "_shared_memory_reader") else None
            ),
        )
        self.camera_autopilot = CameraAutopilot(
            self.client, self.race_data, self.driver_autopilot,
            switch_interval=10, learning_enabled=True,
        )
        from services.camera_observer import CameraObserver
        self.camera_observer = CameraObserver(
            self.client.base_url, self._camera_observation_context) if camera_diagnostics and not mock else None
        self.camera_system = CameraSystem(self.client)
        self.replay_manager = ReplayManager()
        if not mock:
            from incidents.replay_target import make_replay_target_validator
            self.replay_manager.set_target_validator(make_replay_target_validator(self.race_data))
        self.replay_manager.set_controller(LmuReplayController(self.client, self.camera_system))
        self.replay_manager.set_autopilots(self.driver_autopilot, self.camera_autopilot)
        self.telemetry.set_live_gate(self.replay_manager.live_detection_allowed)
        if not mock:
            self.replay_manager.set_live_activity_provider(self.telemetry.get_editorial_snapshot)
            self.race_data.set_source_comparison(self.telemetry.get_editorial_snapshot)
        from services.embedded_narrator_service import EmbeddedNarratorService
        self.embedded_narrator = EmbeddedNarratorService()
        self.native_contact_monitor = None
        self.telemetry.set_native_contact_evidence(bool(native_contacts and not mock))
        if not mock and native_contacts:
            from services.native_contact_monitor import NativeContactMonitor
            from services.lmu_client import LmuClient
            self.native_contact_monitor = NativeContactMonitor(
                LmuClient(self.client.base_url), self.race_data,
                self.replay_manager.live_detection_allowed,
                on_contact=self._on_native_contact,
                evidence=self.telemetry.contact_evidence,
                # Native contacts are auxiliary evidence only for now.
                # SHM owns classified accidents and automatic replays.
                on_evaluation=self._on_native_evaluation)
        if not mock:
            from services.narrator_bridge import make_narrator_provider
            from services.weather_forecast import ForecastFeed
            self.overlay_server.narrator_provider = make_narrator_provider(
                self.race_data, self.replay_manager.narrator_live_allowed,
                self.replay_manager.narrator_replay_snapshot,
                incident_snapshot=self._narrator_incident_snapshot)
            self.narrator_feed = ForecastFeed(self.overlay_server.narrator_provider, self.client.base_url)
        from services.risan_features import RisanFeatures
        self.risan = RisanFeatures(self)
        self.driving_mode = False
        self._init_remote_control()
        from autopilot.lstm_training_recorder import LSTMTrainingRecorder
        from autopilot.adaptive_worker import AdaptiveWorker
        self.adaptive_worker = AdaptiveWorker()
        # Persist only the operator's request to evaluate, never a gate result.
        self.hybrid_review_requested = not mock and self.settings.get("hybrid_review_requested", False) is True
        from autopilot.editorial_monitor import EditorialMonitor
        from autopilot.editorial_report import EditorialReportWriter
        self.editorial_writer = EditorialReportWriter()
        self.editorial_monitor = EditorialMonitor(report_sink=self.editorial_writer.submit)
        self.adaptive_enabled = False
        self.training_recorder = LSTMTrainingRecorder(event_sink=self.adaptive_worker.submit)
        from autopilot.timed_training_recorder import TimedTrainingRecorder
        self.timed_training_recorder = TimedTrainingRecorder(event_sink=self.adaptive_worker.submit)
        from autopilot.timed_lap_tracker import TimedLapTracker
        self.timed_lap_tracker = TimedLapTracker()
        from autopilot.timed_shot_tracker import TimedShotTracker
        self.driver_autopilot._timed_shot_tracker = TimedShotTracker()
        self.race_data.set_training_observer(self._record_training_frame)
        self.replay_manager.set_state_callback(self._on_replay_state)
        self._settle_replay_config()
        if self.settings.get("driving_mode") is True and not self._mock:
            # Si el programa se reinicia mientras conduces, sigue sin tocar nada.
            self._enter_driving_mode(save=False)
        self._last_tick = 0.0
        self._settings_save_due = None

        try:
            self.cameras = list(CameraAutopilot.get_available_cameras())
        except Exception:
            self.cameras = []

        self._incidents = []
        self._incident_generation = None
        self._incident_absent_since = {}
        self._incident_roster_generation = None
        self._mock = mock
        self._ws_client = None
        self._rest_ok = False
        self._session_cache = None
        self._session_cache_time = 0.0
        self._camera_manual = None
        self._confirmed_camera = None
        self._camera_request = None
        self.focused_driver_name = ""
        self.last_status = "Modo DEMO (sin LMU)" if mock else "Inicializando..."
        self.last_impact_text = ""
        self.state = UiState()
        self._load_autopilot_settings()
        from services.runtime_preferences import RuntimePreferences
        self.runtime_preferences = RuntimePreferences(self.settings, mock=self._mock)

    def _camera_observation_context(self):
        return {"generation": self.race_data.control_generation(),
                "data_ready": self.race_data.automatic_control_allowed(),
                "live": self.replay_manager.live_detection_allowed(),
                "last_commanded_slot": self.client.last_focused_slot_id,
                "director_camera": self.camera_autopilot.current_camera}

    def _record_training_frame(self, cars, session):
        live = (not self._mock and self.race_data.automatic_control_allowed()
                and self.replay_manager.live_detection_allowed())
        achievements = self.timed_lap_tracker.observe(cars, session, live)
        director = self.driver_autopilot
        try:
            self.editorial_monitor.observe(cars, session, self.client.last_focused_slot_id,
                                           self.camera_autopilot.current_camera,
                                           live and director.is_active and not director._impact_detected
                                           and not self.pinned_car.is_pinned)
        except Exception:
            # Diagnostic observation must not interrupt training or broadcasting.
            pass
        director._timed_shot_tracker.observe(
            cars, session, director.last_focus_slot,
            live and director.is_active and not director._impact_detected
            and not self.pinned_car.is_pinned,
            lambda car: bool(director._filter_problematic_cars([car])),
            achievements)
        for event in achievements:
            logger.info(f"[TimedLap] {event.mode} slot={event.slot_id} class={event.car_class} "
                        f"lap={event.lap} time={event.lap_time:.3f} "
                        f"PB={event.personal_best} first={event.first_time} class_best={event.class_best} "
                        f"rank={event.previous_rank}->{event.current_rank}")
        if self.training_recorder.enabled:
            self.training_recorder.observe(cars, session, live)
        if self.timed_training_recorder.enabled:
            self.timed_training_recorder.observe(cars, session, live, achievements)

    def _remember_runtime(self, key, enabled):
        self.runtime_preferences.request(key, enabled)
        if not self._mock:
            self._schedule_settings_save()

    def _apply_pending_runtime(self):
        prefs = self.runtime_preferences
        if not prefs.pending:
            return
        if not self._mock:
            if not (self.race_data.automatic_control_allowed()
                    and self.replay_manager.narrator_live_allowed()):
                return
            from models.session_mode import classify_session, SessionMode
            session = self.race_data.get_latest_session_info()
            if session is None or classify_session(session) == SessionMode.UNKNOWN:
                return
            if prefs.take("training_recording_requested"):
                self.training_recorder.set_enabled(True)
                self.timed_training_recorder.set_enabled(True)
            if self.training_recorder.enabled and prefs.take("adaptive_learning_requested"):
                self._set_adaptive_runtime(True)
        for key, pilot in (("director_driver_requested", self.driver_autopilot),
                           ("director_camera_requested", self.camera_autopilot)):
            if prefs.take(key) and not pilot.is_active:
                self._safe(pilot.start, "Restaurar director")

    def set_training_recording(self, enabled):
        if self._mock:
            self.last_status = "La recopilación no está disponible en DEMO"
            return
        self._remember_runtime("training_recording_requested", enabled)
        if not enabled:
            self.training_recorder.set_enabled(False)
            self.timed_training_recorder.set_enabled(False)
            self.set_adaptive_learning(False)
        self._apply_pending_runtime()
        self.last_status = "Recopilación solicitada" if enabled else "Recopilación detenida"

    def set_adaptive_learning(self, enabled):
        if self._mock or (enabled and not self.runtime_preferences.requested["training_recording_requested"]):
            self.last_status = "Activa primero la recopilación de datos en directo"
            return
        self._remember_runtime("adaptive_learning_requested", enabled)
        if enabled:
            self._apply_pending_runtime()
        else:
            self._set_adaptive_runtime(False)

    def _set_adaptive_runtime(self, enabled):
        if not enabled:
            self.adaptive_enabled = False
            # A worker stop is not a request to change the saved preference.
            self.adaptive_worker.stop()
            return
        if self._mock or not self.training_recorder.enabled:
            self.last_status = "Activa primero la recopilación de datos en directo"
            return
        if self.adaptive_enabled:
            return
        # A fresh learner must not reuse a previous run's report identity.
        self.training_recorder.new_segment()
        self.timed_training_recorder.new_segment()
        self.adaptive_enabled = self.adaptive_worker.start()
        self.last_status = ("Aprendizaje adaptativo en observación" if self.adaptive_enabled
                            else "Aprendizaje adaptativo no disponible")

    def set_hybrid_review(self, enabled):
        # This is an evaluation preference, not permission to control LMU.
        if self._mock:
            return
        self.hybrid_review_requested = bool(enabled)
        self.settings.set("hybrid_review_requested", self.hybrid_review_requested)
        self._schedule_settings_save()

    def _hybrid_review_state(self, st):
        from autopilot.hybrid_gate import assess, decision
        from models.session_mode import classify_session
        from datetime import datetime
        mode = classify_session(st.session)
        director = self.driver_autopilot
        recorder = self.timed_training_recorder if mode.timed else self.training_recorder
        session_id = recorder.shadow_session_id(st.session)
        now = time.monotonic()
        live = bool(st.adaptive_enabled and st.rest_ok and st.dap_active and not st.random_mode
                    and self.replay_manager.live_detection_allowed()
                    and getattr(st.session, "game_phase", None) == 5
                    and str(getattr(st.session, "yellow_flag_state", "") or "").strip().casefold() in ("", "none", "0"))
        incident = bool(director._impact_detected)
        pinned = bool(self.pinned_car.is_pinned)
        protected = focus_seconds = None
        competing = bool(st.lstm_enabled or st.ml_enabled)
        if (self.hybrid_review_requested and live and not incident and not pinned and not competing
                and not assess(st.adaptive_stats, mode.value, session_id, now)):
            try:
                protected = director.sporting_replay_protection_remaining()
                if director.last_focus_slot is not None and director.last_focus_slot >= 0:
                    focus_seconds = (datetime.now() - director._last_focus_change_time).total_seconds()
            except Exception:
                protected = focus_seconds = None
        return decision(st.adaptive_stats, mode.value, session_id, now,
                        opted_in=self.hybrid_review_requested, live=live, incident=incident,
                        pinned=pinned, protected=protected, focus_seconds=focus_seconds,
                        competing_model=competing)

    def _settle_replay_config(self):
        cfg = self.replay_manager.get_config()
        cfg.enabled = True
        saved = self.settings.get("replay_settings", {})
        if not isinstance(saved, dict):
            return
        for key in ("auto_replay_enabled", "show_accident_light", "show_accident_medium",
                    "show_accident_strong", "show_accident_very_strong", "adaptive_timing"):
            if isinstance(saved.get(key), bool):
                setattr(cfg, key, saved[key])
        for key, lo, hi in (("cooldown_seconds", 2, 30), ("delay_seconds", 0, 10),
                            ("duration_seconds", 3, 30), ("offset_seconds", 0, 60),
                            ("max_queue_size", 1, 20), ("max_replay_depth", 60, 10800)):
            value = saved.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                import math
                if math.isfinite(value):
                    value = max(lo, min(hi, value))
                    setattr(cfg, key, int(value) if key == "max_queue_size" else float(value))

    def _save_replay_settings(self):
        from dataclasses import asdict
        self.settings.set("replay_settings", asdict(self.replay_manager.get_config()))
        self._schedule_settings_save()

    def set_replay_adaptive_timing(self, enabled):
        self.replay_manager.get_config().adaptive_timing = bool(enabled)
        self._save_replay_settings()

    # ------------------------------------------------- autopilot persistence
    def _load_autopilot_settings(self):
        from services.autopilot_settings_applier import apply_autopilot_settings

        ok = apply_autopilot_settings(
            self.driver_autopilot, self.camera_autopilot, self.settings)
        try:
            # Camera list override may have changed: refresh the UI camera list.
            self.cameras = list(self.camera_autopilot.get_cameras())
        except Exception:
            pass
        if ok:
            logger.info("[Backend] Autopilot settings loaded")
        else:
            logger.error("[Backend] Load autopilot settings error")

    def _schedule_settings_save(self):
        # Apply settings in memory immediately; persist after the slider settles.
        self._settings_save_due = time.monotonic() + 0.5

    def _flush_settings(self, force=False):
        due = getattr(self, "_settings_save_due", None)
        if due is not None and (force or time.monotonic() >= due):
            self._settings_save_due = None
            if self.settings.save() is False and not force:
                self._settings_save_due = time.monotonic() + 5.0

    def set_visual_preference(self, key, value):
        if key not in ("manual_replay_seconds", "incident_severity_filter",
                       "incident_status_filter", "standings_category", "simple_mode"):
            return
        if self.settings.get(key) != value:
            self.settings.set(key, value)
            self._schedule_settings_save()

    def _save_autopilot_settings(self):
        try:
            self.settings.set("autopilot_mode", self.driver_autopilot.get_mode_name())
            interval = getattr(self.driver_autopilot, "_interval", 10.0) or 10.0
            self.settings.set("autopilot_driver_interval", float(interval))
            self.settings.set("autopilot_camera_interval", self.camera_autopilot.get_switch_interval())
            self.settings.set("autopilot_camera_cooldown", self.camera_autopilot.get_min_switch_cooldown())
            self.settings.set("autopilot_enabled_classes", sorted(self.driver_autopilot.get_enabled_classes()))
            self.settings.set("autopilot_weights", self.driver_autopilot.get_custom_weights())
            # Favourite slots are session-local; never persist them across launches.
            self.settings.set("autopilot_preferred_cars", [])

            cooldown = self.driver_autopilot.get_cooldown_config()
            self.settings.set("autopilot_driver_cooldown_seconds",
                              float(cooldown.get("cooldown_seconds", 40)))
            self.settings.set("autopilot_driver_cooldown_intensity_threshold",
                              float(cooldown.get("intensity_threshold", 0.8)))
            self.settings.set("autopilot_driver_enable_cooldown",
                              bool(cooldown.get("enabled", True)))
            self.settings.set("autopilot_driver_hard_exclude",
                              bool(cooldown.get("hard_exclude", True)))
            self.settings.set("autopilot_camera_list", self.camera_autopilot.get_cameras())
            self.settings.set("autopilot_camera_roles", self.camera_autopilot.get_camera_roles())
            self.settings.set("autopilot_camera_probabilities",
                              self.camera_autopilot.get_probabilities())
            self._schedule_settings_save()
        except Exception as e:
            logger.error(f"[Backend] Save autopilot settings error: {e}")

    def _snapshot_autopilot(self):
        snap = {}
        try:
            snap["weights"] = self.driver_autopilot.get_custom_weights()
            snap["classes"] = sorted(self.driver_autopilot.get_enabled_classes())
            snap["preferred"] = self.driver_autopilot.get_preferred_cars()
        except Exception:
            pass
        return snap

    def _restore_autopilot(self, snap):
        try:
            for key, value in (snap.get("weights") or {}).items():
                self.driver_autopilot.set_custom_weight(str(key), float(value))
            self.driver_autopilot.set_enabled_classes(snap.get("classes") or self.driver_autopilot.get_enabled_classes())
            for sid in (snap.get("preferred") or []):
                self.driver_autopilot.add_preferred_car(int(sid))
        except Exception as e:
            logger.error(f"[Backend] Restore autopilot error: {e}")

    def _on_replay_state(self, old_state, new_state):
        self.last_status = f"Replay: {self.replay_manager.get_state_name()}"

    # ------------------------------------------------------------ lifecycle
    @staticmethod
    def _safe(fn, name):
        try:
            fn()
            return True
        except Exception as e:
            logger.warning(f"[Backend] {name} start failed: {e}")
            return False

    def start(self):
        if not self._mock:
            self.editorial_writer.start()
        self._safe(self.client.connect, "Client")
        self._safe(self.race_data.start, "RaceData")
        self._safe(self.telemetry.start, "Telemetry")
        if self.native_contact_monitor is not None:
            self._safe(self.native_contact_monitor.start, "NativeContacts")
        if self.camera_observer is not None:
            self._safe(self.camera_observer.start, "CameraObserver")

        self.driver_autopilot.on_focus_changed(self._on_focus_changed)
        self.pinned_car.on_car_pinned(self._on_car_pinned)
        self.pinned_car.on_car_unpinned(self._on_car_unpinned)
        self.telemetry.add_impact_handler(self._on_impact_detected)
        self.telemetry.add_incident_handler(self._on_incident_detected)
        self.telemetry.add_track_limit_handler(self._on_track_limit_detected)
        self.telemetry.add_fuel_low_handler(self._on_fuel_low_detected)

        self._safe(self.overlay_server.start, "OverlayServer")
        self._safe(self.risan.start, "Risan")
        if not self._mock:
            # Default on for new/existing profiles, unless explicitly disabled.
            self._safe(lambda: self.embedded_narrator.start(
                getattr(self, "narrator_feed", self.overlay_server.narrator_provider),
                enabled=self.settings.get("narrator_requested", True) is not False),
                "EmbeddedNarrator")

        if not self._mock:
            self._init_websocket()
            self.last_status = "Listo"
        logger.info("[Backend] Started")

    def stop(self):
        try:
            self.risan.stop()
        except Exception:
            pass
        try:
            self.embedded_narrator.stop()
        except Exception as exc:
            logger.warning(f"[Narrator] Stop failed: {exc}")
        if self.native_contact_monitor is not None:
            self.native_contact_monitor.stop()
        if self.camera_observer is not None:
            self.camera_observer.stop()
        self.training_recorder.close()
        self.timed_training_recorder.close()
        self._set_adaptive_runtime(False)
        self._flush_settings(force=True)
        try:
            self.replay_manager.abort_replay()
        except Exception:
            pass
        try:
            self.driver_autopilot.stop()
        except Exception:
            pass
        try:
            self.camera_autopilot.stop()
        except Exception:
            pass
        try:
            self.race_data.stop()
        except Exception:
            pass
        self.editorial_monitor.close()
        if not self.editorial_writer.close():
            logger.warning("[Editorial] Report writer did not finish before shutdown")
        try:
            self.telemetry.stop()
        except Exception:
            pass
        try:
            self.overlay_server.stop()
        except Exception:
            pass
        try:
            self.client.disconnect()
        except Exception:
            pass
        logger.info("[Backend] Stopped")

    # ------------------------------------------------ control remoto (Risan)
    def _init_remote_control(self):
        from services.remote_control import RemoteControl
        rc = RemoteControl()
        rc.register("modo-piloto", "Modo piloto (voy a conducir) ON/OFF", self.toggle_driving_mode)
        rc.register("director", "Director automático ON/OFF", self.toggle_director)
        rc.register("siguiente", "Siguiente piloto", self.focus_next_driver)
        rc.register("anterior", "Piloto anterior", self.focus_prev_driver)
        rc.register("mejor-piloto", "Mejor candidato", self.switch_to_next_best)
        rc.register("mejor-de-clase", "Mejor piloto de su clase", self.switch_to_best_in_class)
        for slug, cls, label in (("hypercar", "Hypercar", "Hypercar"), ("lmp2", "LMP2", "LMP2"),
                                 ("lmp3", "LMP3", "LMP3"), ("gt3", "GT3", "GT3"), ("gte", "GTE", "GTE"),
                                 ("innovative", "Innovative", "Innovative Car")):
            rc.register("mejor-" + slug, "Mejor piloto " + label,
                        lambda c=cls: self.switch_to_best_in_class(c))
        rc.register("camara-auto", "Cámara automática", self.set_camera_auto)
        for cam_id, slug in ((1, "capo"), (2, "parachoques"), (3, "persecucion"), (4, "lateral")):
            name = dict(CAMERA_PRESETS).get(cam_id, slug)
            rc.register("camara-" + slug, "Cámara " + name,
                        lambda c=cam_id: self.focus_camera(c, 1))
        rc.register("repetir-incidente", "Repetir último incidente", self.force_replay_last)
        rc.register("repeticion-15s", "Repetición 15 s", lambda: self.trigger_manual_replay(15.0))
        rc.register("repeticion-30s", "Repetición 30 s", lambda: self.trigger_manual_replay(30.0))
        rc.register("repetir-otra-vez", "Repetir la última repetición", self.repeat_last_replay)
        rc.register("volver-directo", "Volver al directo", self.abort_replay)
        rc.register("narrador", "Narrador ON/OFF", self.toggle_narrator)
        rc.register("mi-coche", "Modo mi coche ON/OFF", self.risan.toggle_my_car)
        rc.register("resumen", "Generar resumen de carrera", self.risan.generate_summary)
        rc.register("podio", "Podio ON/OFF", self.risan.toggle_podium)
        rc.register("chat-elige", "El chat elige ON/OFF", self.risan.toggle_chat_vote)
        rc.register("prediccion", "Lanzar predicción de Twitch", self.risan.start_prediction_now)
        rc.register("obs-directo", "OBS: escena del directo",
                    lambda: self.risan.obs.show_scene(self.risan.obs.config["scene_live"]))
        rc.register("obs-repeticion", "OBS: escena de repetición",
                    lambda: self.risan.obs.show_scene(self.risan.obs.config["scene_replay"]))
        self.remote_control = rc
        self.overlay_server.control_handler = rc.handle

    def toggle_narrator(self):
        status, _error = self.narrator_status()
        if status in ("starting", "stopping"):
            return
        # Activo o con error -> apagar (igual que el boton del panel); si no, encender.
        self.set_narrator_enabled(status not in ("active", "error"))

    def narrator_voice_controls(self):
        return self.embedded_narrator.voice_controls()

    def narrator_diagnostics_status(self):
        return self.embedded_narrator.diagnostics_status()

    def open_narrator_config(self):
        self._open_overlay_url("http://127.0.0.1:8765/")

    def open_narrator_logs(self):
        try:
            self.embedded_narrator.open_diagnostics_folder()
            self.last_status = "Carpeta de diagnosticos abierta"
        except OSError as exc:
            self.last_status = f"No se pudo abrir la carpeta: {exc}"

    def narrator_status(self):
        return self.embedded_narrator.snapshot()

    def set_narrator_enabled(self, enabled):
        if self._mock:
            return False
        accepted = self.embedded_narrator.request_enabled(
            getattr(self, "narrator_feed", self.overlay_server.narrator_provider), bool(enabled))
        if accepted:
            self.settings.set("narrator_requested", bool(enabled))
            self._schedule_settings_save()
        return accepted

    def _init_websocket(self):
        if not WEBSOCKET_AVAILABLE:
            return
        self._ws_client = LmuWebSocketClient()

        def ws_thread():
            import asyncio
            try:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)

                async def connect_and_listen():
                    connected = await self._ws_client.connect()
                    if connected:
                        logger.info("[WebSocket] Connected")
                        await self._ws_client.start_listening()

                loop.run_until_complete(connect_and_listen())
                loop.run_forever()
            except Exception as e:
                logger.warning(f"[WebSocket] Could not start: {e}")

        threading.Thread(target=ws_thread, daemon=True).start()

    # ------------------------------------------------------------ callbacks
    def _on_focus_changed(self, car):
        name = getattr(car, "driver_name", "")
        if name:
            self.focused_driver_name = name
            self.last_status = f"Coche enfocado: {name}"

    def _on_car_pinned(self, slot_id, driver_name, dorsal):
        self.last_status = f"[LOCK] Pinned: #{slot_id} ({dorsal}) - {driver_name}"

    def _on_car_unpinned(self):
        self.last_status = "Car unpinned"

    def _on_impact_detected(self, impact):
        status = None
        try:
            self.driver_autopilot.on_impact_detected(impact.magnitude, impact.slot_id)
        except Exception as e:
            logger.error(f"[Backend] On impact error: {e}")
        try:
            status = f"Impact mag={impact.magnitude:.2f} slot={impact.slot_id}"
        except Exception as e:
            status = f"Impact (slot={getattr(impact, 'slot_id', 0)})"
        if status:
            self.last_impact_text = status
            self.last_status = status

    def _on_native_contact(self, contact, continued, slot, generation, group):
        """Show native evidence without assigning severity or enabling replay."""
        from incidents.models import Incident
        from incidents.incident_fusion import add_incident, extend_contact
        if self.race_data.control_generation() != generation:
            return
        from incidents.participants import native_pair
        self.replay_manager.record_native_contact(contact, continued, slot, generation, group)
        with self._incidents_lock:
            if self.race_data.control_generation() != generation:
                return
            if continued and extend_contact(self._incidents, contact, generation, group):
                return
            add_incident(self._incidents, Incident(
                type=IncidentType.IMPACT, driver_id=slot if slot is not None else -1,
                driver_name=contact.player, game_time=contact.et,
                description=f"LMU: {contact.contact_with} (severity unverified)",
                active=False, replay_generation=generation, native_unverified=True,
                native_group=group, native_last_et=contact.et,
                participants=native_pair(contact, slot, group)))
            from incidents.incident_fusion import trim_incident_history
            trim_incident_history(self._incidents)

    def _on_native_evaluation(self, contact, generation, group, consequence):
        from incidents.incident_fusion import apply_contact_evaluation, trim_incident_history
        if self.race_data.control_generation() != generation:
            return
        with self._incidents_lock:
            apply_contact_evaluation(self._incidents, contact, generation, group, consequence)
            trim_incident_history(self._incidents)

    def _narrator_incident_snapshot(self):
        from copy import deepcopy
        with self._incidents_lock:
            return deepcopy(self._incidents)

    def _on_native_accident(self, incident):
        if self.race_data.control_generation() != incident.replay_generation:
            return
        from incidents.incident_fusion import add_incident
        with self._incidents_lock:
            if self.race_data.control_generation() != incident.replay_generation:
                return
            if any(not row.native_unverified and row.type == IncidentType.ACCIDENT
                   and row.replay_generation == incident.replay_generation
                   and row.driver_id == incident.driver_id
                   and row.driver_name.casefold() == incident.driver_name.casefold()
                   and abs(row.game_time-incident.game_time) <= 5
                   for row in self._incidents):
                return
            add_incident(self._incidents, incident)
            from incidents.incident_fusion import trim_incident_history
            trim_incident_history(self._incidents)
        self._queue_replay(incident)

    def _on_incident_detected(self, incident):
        try:
            if not getattr(self, '_mock', False):
                from incidents.replay_target import capture_incident_target
                capture_incident_target(self.race_data, incident)
            from incidents.incident_fusion import add_incident
            with self._incidents_lock:
                if not self._mock and (incident.replay_generation is None or
                        incident.replay_generation != self.race_data.control_generation()):
                    return
                add_incident(self._incidents, incident)
                from incidents.incident_fusion import trim_incident_history
                trim_incident_history(self._incidents)
            # Queue the replay first, then build the status text (best-effort) so
            # a formatting failure can never swallow the accident.
            inc_type = getattr(incident, "type", IncidentType.UNKNOWN)
            if inc_type == IncidentType.ACCIDENT:
                self._queue_replay(incident)
            driver = self.driver_name_for(incident)
            self.last_status = f"Incident: {inc_type.name} - {driver}"
        except Exception as e:
            logger.error(f"[Backend] Incident callback error: {e}")

    def _on_track_limit_detected(self, event):
        try:
            self.driver_autopilot.on_track_limit_detected(event)
        except Exception as e:
            logger.error(f"[Backend] On track limit error: {e}")
        self.last_status = (
            f"Track limit: #{getattr(event, 'slot_id', 0)} "
            f"{getattr(event, 'driver_name', '')} - "
            f"{getattr(event, 'violation_type', 'cut')}"
        )

    def _on_fuel_low_detected(self, event):
        try:
            self.driver_autopilot.on_fuel_low(event)
        except Exception as e:
            logger.error(f"[Backend] On fuel low error: {e}")
        self.last_status = (
            f"Fuel low: #{getattr(event, 'slot_id', 0)} "
            f"{getattr(event, 'driver_name', '')} - "
            f"{getattr(event, 'fuel_percent', 0.0):.1f}% "
            f"stop lap ~{getattr(event, 'predicted_stop_lap', 0)}"
        )

    def _queue_replay(self, incident):
        cfg = self.replay_manager.get_config()
        event = ReplayIncidentEvent.from_incident(incident, self.driver_name_for(incident))
        if not self.race_data.automatic_control_allowed():
            self.replay_manager._diag("rejected", event, reason="session_not_ready")
            return
        if not cfg.auto_replay_enabled:
            self.replay_manager.queue_incident(event)  # records automatic_disabled
            return
        severity = getattr(incident, "severity", Severity.LIGHT)
        if not accident_shown(cfg, severity):
            self.replay_manager._diag("rejected", event, reason="severity_disabled")
            return
        if event.driver_id < 0:
            self.replay_manager._diag("rejected", event, reason="invalid_slot")
            return
        self.replay_manager.queue_incident(event)

    # --------------------------------------------------------------- state
    @staticmethod
    def _merge_scoring_fallback(standings, snapshot, session_time):
        """Fill missing display values only; never mutate the REST cache."""
        import copy
        import math

        if snapshot is None or session_time <= 0:
            return standings
        game_time, drivers = snapshot
        if not math.isfinite(game_time) or abs(game_time - session_time) > 3.0:
            return standings
        result = []
        for standing in standings:
            sample = drivers.get(standing.slot_id)
            if sample is None:
                result.append(standing)
                continue
            name, laps, gap_leader, gap_next, last_lap, best_lap = sample[:6]
            if (not name or name.strip().casefold() != standing.driver_name.strip().casefold()
                    or laps != standing.laps_completed):
                result.append(standing)
                continue
            row = copy.copy(standing)
            for attr, value in (("time_behind_leader", gap_leader),
                                ("time_behind_next", gap_next),
                                ("last_lap_time", last_lap),
                                ("best_lap_time", best_lap)):
                if getattr(row, attr) <= 0 and math.isfinite(value) and value > 0:
                    if attr == "time_behind_leader" and (row.position == 1 or row.laps_behind_leader > 0):
                        continue
                    if attr == "time_behind_next" and (row.position == 1 or row.laps_behind_next > 0):
                        continue
                    setattr(row, attr, value)
            if len(sample) >= 11:
                fuel, capacity, battery, front, rear = sample[6:11]
                if (not row.fuel_available or row.fuel_fraction <= 0):
                    if (math.isfinite(fuel) and math.isfinite(capacity)
                            and 0 < fuel <= capacity and capacity > 0):
                        row.fuel_fraction = fuel / capacity
                        row.fuel_available = True
                if (not row.battery_available or row.battery_percent <= 0):
                    if math.isfinite(battery) and 0 < battery <= 100:
                        row.battery_percent = battery
                        row.battery_available = True
                for attr, value in (("tire_compound_name_front", front),
                                    ("tire_compound_name_rear", rear)):
                    if not getattr(row, attr) and isinstance(value, str):
                        value = value.strip()
                        if value.casefold() not in ("", "?", "-", "unknown", "n/a", "none"):
                            setattr(row, attr, value)
            result.append(row)
        return result

    def prepare_state(self):
        self._flush_settings()
        st = UiState()
        # Reuse the background REST session poll instead of blocking the UI.
        self._session_cache = self.race_data.get_latest_session_info()
        self._rest_ok = self.race_data.is_rest_session_fresh()

        st.rest_ok = self._rest_ok
        st.control_ready = self.race_data.automatic_control_allowed()
        if self._ws_client:
            try:
                st.ws_ok = bool(self._ws_client.is_connected)
            except Exception:
                st.ws_ok = False
        st.sm_ok = bool(self.telemetry.is_shared_memory_connected)
        st.accidents_enabled = bool(getattr(self.driver_autopilot, "_accident_autofocus_enabled", True))
        st.session = self._session_cache

        session_time = 0.0
        if st.session is not None:
            session_time = float(getattr(st.session, "current_event_time", 0.0) or 0.0)
        st.session_time = session_time
        self._synchronize_incident_session()
        self._prune_unavailable_incidents()
        self._tick_replay_manager(session_time)
        self._apply_pending_runtime()

        try:
            st.standings = list(self.race_data.get_latest_standings())
            if st.rest_ok:
                st.standings = self._merge_scoring_fallback(
                    st.standings, self.telemetry.get_standings_snapshot(), session_time)
        except Exception:
            st.standings = []
        try:
            st.candidates = list(self.driver_autopilot.get_top_candidates_with_score())
        except Exception:
            st.candidates = []
        try:
            st.focused = self.race_data.get_focused_car()
        except Exception:
            st.focused = None

        st.dap_active = bool(self.driver_autopilot.is_active)
        st.camera_manual = self._camera_manual
        st.cap_active = bool(self.camera_autopilot.is_active) and st.camera_manual is None
        st.ml_enabled = bool(self.driver_autopilot.is_learning_enabled())
        st.random_mode = bool(getattr(self.driver_autopilot, "_random_mode", False))
        st.lstm_enabled = bool(getattr(self.driver_autopilot, "_lstm_enabled", False))
        st.lstm_unavailable_reason = self.driver_autopilot.lstm_unavailable_reason()
        st.training_recording = self.training_recorder.enabled
        requested = self.runtime_preferences.requested
        st.training_requested = requested["training_recording_requested"]
        st.adaptive_requested = requested["adaptive_learning_requested"]
        st.dap_requested = requested["director_driver_requested"]
        st.cap_requested = requested["director_camera_requested"] and st.camera_manual is None
        st.training_samples = self.training_recorder.total_samples + self.timed_training_recorder.total_samples
        st.adaptive_stats = self.adaptive_worker.stats()
        st.editorial_stats = self.editorial_monitor.stats()
        st.editorial_stats['report_dropped'] = self.editorial_writer.dropped
        st.editorial_stats['report_error'] = self.editorial_writer.error
        if st.adaptive_stats.get("status") in ("unavailable", "stopped", "overloaded"):
            self.adaptive_enabled = False
            # Keep the requested review saved, but never evaluate a stopped worker.
        st.adaptive_enabled = self.adaptive_enabled
        st.hybrid_review_requested = self.hybrid_review_requested
        if st.adaptive_enabled:
            try:
                st.hybrid_review = self._hybrid_review_state(st)
            except Exception:
                st.hybrid_review = {"state": "blocked", "reasons": ["diagnostic_error"], "actuation_enabled": False}
        if (st.adaptive_enabled and st.rest_ok and st.dap_active and not st.random_mode
                and not self.pinned_car.is_pinned and not self.driver_autopilot._impact_detected
                and self.replay_manager.live_detection_allowed()
                and getattr(st.session, "game_phase", None) == 5
                and str(getattr(st.session, "yellow_flag_state", "") or "").strip().casefold() in ("", "none", "0")):
            try:
                from models.session_mode import classify_session
                recorder = self.timed_training_recorder if classify_session(st.session).timed else self.training_recorder
                recorder.compare_candidates(st.candidates, st.session)
            except Exception:
                # The shadow observer must never interfere with a broadcast.
                pass
        st.timed_lap_events = self.timed_lap_tracker.recent()
        try:
            st.mode = self.driver_autopilot.get_mode()
        except Exception:
            st.mode = None

        try:
            st.replay_active = self.replay_manager.is_replay_active()
        except Exception:
            st.replay_active = False
        st.replay_in_progress = bool(st.replay_active)
        st.replay_state_name = self.replay_manager.get_state_name()
        manual_status = self.replay_manager.manual_request_status()
        if manual_status.startswith('Replay pendiente:'):
            st.replay_state_name = manual_status
        st.replay_cooldown_remaining = self.replay_manager.get_cooldown_remaining()
        st.replay_cooldown_seconds = self.replay_manager.get_cooldown_seconds()
        try:
            st.replay_queue = self.replay_manager.get_queue()
        except Exception:
            st.replay_queue = []

        with self._incidents_lock:
            st.incidents = [row for row in self._incidents
                            if self._mock or row.replay_generation == self._incident_generation]
        st.pinned = self.pinned_car.get_pinned_info()
        st.focused_slot = st.focused.slot_id if st.focused is not None else -1
        st.focused_driver = st.focused.driver_name if st.focused is not None else ""
        st.last_status = self.last_status
        if manual_status.startswith('Replay pendiente:'):
            st.last_status = manual_status
        st.cameras = list(self.cameras)
        st.last_impact_text = self.last_impact_text

        try:
            st.autopilot_interval = float(getattr(self.driver_autopilot, "_interval", 10.0) or 10.0)
        except Exception:
            st.autopilot_interval = 10.0
        dap_car = getattr(self.driver_autopilot, "_current_focus_car", None)
        st.dap_current_slot = int(getattr(dap_car, "slot_id", 0) or 0)
        st.dap_current_name = getattr(dap_car, "driver_name", "") or ""
        try:
            st.preferred_cars = self.driver_autopilot.get_preferred_cars()
        except Exception:
            st.preferred_cars = []
        try:
            st.custom_weights = self.driver_autopilot.get_custom_weights()
        except Exception:
            st.custom_weights = {}
        try:
            st.enabled_classes = sorted(self.driver_autopilot.get_enabled_classes())
        except Exception:
            st.enabled_classes = []
        try:
            st.autopilot_stats = self._collect_autopilot_stats()
        except Exception:
            st.autopilot_stats = {}
        try:
            st.camera_interval = self.camera_autopilot.get_switch_interval()
            st.camera_min_cooldown = self.camera_autopilot.get_min_switch_cooldown()
        except Exception:
            pass
        st.cam_active_name = self.camera_autopilot.current_camera
        self.state = st
        try:
            self.risan.tick(st)
        except Exception as e:
            logger.debug(f"[Risan] tick: {e}")

    def _collect_autopilot_stats(self):
        dap = self.driver_autopilot
        stats = {
            "mode": getattr(dap, "get_mode_name", lambda: "Unknown")(),
            "effective_profile": dap.get_effective_profile(),
            "phase": "Unknown",
            "battles": 0,
            "intense": 0,
            "overtakes": 0,
            "class_adjustments": {},
        }
        try:
            bt = getattr(dap, "_battle_tracker", None)
            if bt is not None:
                active = bt.get_all_active_battles()
                stats["battles"] = len(active)
                stats["intense"] = len([b for b in active if getattr(b, "is_intense", False)])
        except Exception:
            pass
        try:
            pc = getattr(dap, "_phase_calculator", None)
            if pc is not None and getattr(pc, "current_phase", None) is not None:
                stats["phase"] = pc.current_phase.value
        except Exception:
            pass
        try:
            op = getattr(dap, "_overtake_predictor", None)
            if op is not None:
                # The candidate scoring path already updates the predictor.
                # Reading a counter must not mutate sporting trend history.
                stats["overtakes"] = op.get_last_prediction_count()
        except Exception:
            pass
        try:
            cf = getattr(dap, "_class_focus_tracker", None)
            if cf is not None and hasattr(cf, "get_all_adjustments"):
                stats["class_adjustments"] = cf.get_all_adjustments()
        except Exception:
            pass
        return stats

    def _synchronize_incident_session(self):
        if self._mock:
            return
        generation = self.race_data.control_generation()
        if generation is None or generation == self._incident_generation:
            return
        with self._incidents_lock:
            self._incidents[:] = [row for row in self._incidents
                                  if row.replay_generation == generation]
            self._incident_generation = generation
            self._incident_absent_since.clear()
        self.replay_manager.synchronize_session(generation)

    def _prune_unavailable_incidents(self):
        if self._mock or not self.replay_manager.live_detection_allowed():
            self._incident_absent_since.clear()
            return
        frame = self.race_data.get_narrator_snapshot()
        if frame is None:
            self._incident_absent_since.clear()
            return
        generation, age, _, rows = frame
        if generation != self._incident_generation or not rows:
            return
        if generation != self._incident_roster_generation:
            self._incident_absent_since.clear()
            self._incident_roster_generation = generation
        from incidents.replay_target import named_driver
        from incidents.diagnostics import shared_diagnostics
        now = time.monotonic() - age
        roster = {}
        for row in rows:
            roster.setdefault(row.slot_id, []).append(row)
        removed = []
        with self._incidents_lock:
            retained = []
            seen = set()
            for inc in self._incidents:
                name = named_driver(inc.driver_name)
                if inc.replay_generation != generation or not name or inc.driver_id < 0:
                    retained.append(inc)
                    continue
                key = (inc.driver_id, name)
                seen.add(key)
                matches = roster.get(inc.driver_id, [])
                present = any(named_driver(row.driver_name) == name and not row.disconnected
                              for row in matches)
                if present or len(matches) > 1 or any(not named_driver(row.driver_name) for row in matches):
                    self._incident_absent_since.pop(key, None)
                    retained.append(inc)
                    continue
                since = self._incident_absent_since.setdefault(key, now)
                if now - since < 3.0:
                    retained.append(inc)
                else:
                    removed.append(inc)
            self._incidents[:] = retained
            self._incident_absent_since = {k:v for k,v in self._incident_absent_since.items() if k in seen}
        for inc in removed:
            self.replay_manager.discard_unavailable_target(inc.driver_id, inc.driver_name, generation)
            shared_diagnostics().record('incident_removed', slot=inc.driver_id,
                event_time=inc.game_time, generation=generation, reason='driver_no_longer_present')

    def _tick_replay_manager(self, game_time):
        cfg = self.replay_manager.get_config()
        if not cfg.auto_replay_enabled or not self.race_data.automatic_control_allowed():
            self.replay_manager.clear_queue()
            if not self.replay_manager.is_replay_active() and not self.race_data.automatic_control_allowed():
                return
        now = time.monotonic()
        if self._last_tick <= 0.0:
            self._last_tick = now
            dt = 0.0
        else:
            dt = now - self._last_tick
            if dt <= 0.0:
                dt = 0.0
            elif dt > 3.0:
                dt = 3.0
            self._last_tick = now
        try:
            previous = self.replay_manager.manual_request_status()
            self.replay_manager.tick(dt, GameState(game_time=game_time))
            status = self.replay_manager.manual_request_status()
            if status and status != previous and not status.startswith('Replay pendiente:'):
                self.last_status = status
        except Exception as e:
            logger.error(f"[Backend] Replay tick error: {e}")

    def _overlay_broadcast_status(self, standings):
        """Use the same cached confirmations as the narrator, even with voice off."""
        if self._mock:
            return "demo"
        if self.replay_manager.narrator_replay_snapshot() is not None:
            return "replay"
        if (standings and self.race_data.automatic_control_allowed()
                and self.replay_manager.narrator_live_allowed()):
            return "live"
        return "waiting"

    def push_overlay_data(self):
        try:
            standings = self.race_data.get_latest_standings()
            if standings:
                self.overlay_server.update_standings([
                    {
                        "slot_id": s.slot_id,
                        "position": s.position,
                        "position_in_class": s.position_in_class,
                        "car_number": s.display_car_number,
                        "driver_name": s.driver_name,
                        "car_class": s.car_class,
                        "class_color": s.class_color,
                        "team_name": s.team_name,
                        "laps_completed": s.laps_completed,
                        "gap_leader": s.time_behind_leader_formatted,
                        "gap_next": s.time_behind_next_formatted,
                        "best_lap": s.best_lap_time_formatted,
                        "last_lap": s.last_lap_time_formatted,
                        "lap_delta": s.lap_delta_formatted,
                        "pit_state": s.pit_state,
                        "speed": s.speed_formatted,
                        "tire_front": s.tire_compound_name_front,
                        "status": s.status_formatted,
                    }
                    for s in standings
                ])
            session = self.race_data.get_latest_session_info()
            if session:
                self.overlay_server.update_session({
                    "broadcast_status": self._overlay_broadcast_status(standings),
                    "session_type": getattr(session, "session", "") or "",
                    "track_name": getattr(session, "track_name", "") or "",
                    "yellow_flag": getattr(session, "yellow_flag_state", "") or "",
                    "num_players": getattr(session, "number_of_players", 0) or 0,
                    "max_players": getattr(session, "max_players", 0) or 0,
                    "elapsed": getattr(session, "current_event_time", 0) or 0,
                    "remaining": getattr(session, "time_remaining_in_game_phase", 0) or 0,
                    "replay_active": bool(self.replay_manager.is_replay_active()),
                })
            else:
                # Clear a previous session even before replay tracking is available.
                self.overlay_server.update_session({"broadcast_status": "demo" if self._mock else "waiting"})
            focused = self.race_data.get_focused_car()
            if focused:
                self.overlay_server.update_focused_car({
                    "slot_id": focused.slot_id,
                    "driver_name": focused.driver_name,
                    "car_class": getattr(focused, "car_class_raw", "") or "",
                    "dorsal": getattr(focused, "dorsal", str(focused.slot_id)),
                    "position": focused.position,
                    "position_in_class": getattr(focused, "position_in_class", 0),
                    "laps_completed": focused.laps_completed,
                    "best_lap_time": focused.best_lap_time,
                    "last_lap_time": focused.last_lap_time,
                    "time_behind_leader": focused.time_behind_leader,
                    "time_behind_next": focused.time_behind_next,
                    "speed": focused.speed,
                    "pitting": bool(getattr(focused, "pitting", False)),
                })
            else:
                self.overlay_server.update_focused_car({})
            with self._incidents_lock:
                incidents = [i for i in self._incidents
                             if self._mock or i.replay_generation == self._incident_generation]
            # An empty session history must also replace the last published
            # overlay, not leave previous-session incidents visible.
            self.overlay_server.update_events([
                    {
                        "type": getattr(i, "type", None).name if getattr(i, "type", None) is not None else "Incident",
                        "severity": getattr(i, "severity", None).name if getattr(i, "severity", None) is not None else "",
                        "driver_name": self.driver_name_for(i),
                        "slot_id": getattr(i, "driver_id", 0),
                        "description": getattr(i, "description", ""),
                        "magnitude": getattr(i, "magnitude", 0.0),
                    }
                    for i in incidents if not getattr(i, "native_unverified", False)
            ])
            self.overlay_server.update_extras(self.risan.extras())
        except Exception as e:
            logger.warning(f"[Backend] Overlay push error: {e}")

    # -------------------------------------------------------------- actions
    def _director_enabled(self):
        # Use operator intent, including while workers restart after a replay.
        requested = self.runtime_preferences.requested
        return (requested["director_driver_requested"] and requested["director_camera_requested"]
                and self._camera_manual is None)

    def focus_driver(self, slot_id):
        if slot_id is None or slot_id < 0:
            return
        try:
            if not self.client.focus_driver(slot_id):
                self.last_status = "No se pudo enfocar el coche"
                return False
            with self._lock:
                if self._camera_manual is None and not self._director_enabled():
                    self.camera_autopilot.pause()
                    self._camera_manual = self._confirmed_camera = self.camera_autopilot.current_camera
            car = self.race_data.get_car_by_slot(slot_id)
            # Manual focus is a learning signal: keep the timers/counters of the
            # autopilot in sync with what is actually on screen.
            self.driver_autopilot.notify_manual_focus_change(slot_id, car)
            if car and car.driver_name:
                self.last_status = f"Focused: {car.driver_name}"
            return True
        except Exception as e:
            logger.error(f"[Backend] Focus error: {e}")

    def focus_prev_driver(self):
        self._step_focus(-1)

    def focus_next_driver(self):
        self._step_focus(1)

    def _step_focus(self, direction):
        try:
            standings = self.race_data.get_latest_standings()
            if not standings:
                return
            focused = self.client.last_focused_slot_id
            idx = next((i for i, s in enumerate(standings) if s.slot_id == focused), 0)
            idx = (idx + direction) % len(standings)
            self.focus_driver(standings[idx].slot_id)
        except Exception as e:
            logger.debug(f"[Backend] Step focus error: {e}")

    def toggle_director(self):
        """One normal-use control; a partial state starts the missing pilot."""
        if getattr(self, "driving_mode", False):
            self.last_status = "Modo piloto activo: desactívalo para volver a usar el director"
            return
        if self.replay_manager.is_replay_active():
            self.last_status = "Repetición en curso: vuelve al directo antes de cambiar el director"
            return
        requested = self.runtime_preferences.requested
        manual = getattr(self, "_camera_manual", None) is not None
        target = manual or not (requested["director_driver_requested"] and requested["director_camera_requested"])
        if manual:
            self.set_camera_auto()
        self._request_pilot("director_driver_requested", self.driver_autopilot, target)
        self._request_pilot("director_camera_requested", self.camera_autopilot, target)
        self._apply_pending_runtime()
        if self.driver_autopilot.is_active and self.camera_autopilot.is_active:
            self.last_status = "Director automático: activo"
        elif not self.driver_autopilot.is_active and not self.camera_autopilot.is_active:
            self.last_status = "Director automático: detenido"
        else:
            self.last_status = "Director parcialmente activo; revisa los controles individuales"

    def _request_pilot(self, key, pilot, enabled):
        self._remember_runtime(key, enabled)
        if not enabled and pilot.is_active:
            self._safe(pilot.stop, "Director")

    def _toggle_pilot(self, key, pilot):
        if getattr(self, "driving_mode", False):
            self.last_status = "Modo piloto activo: desactívalo para volver a usar el director"
            return
        if self.replay_manager.is_replay_active():
            return
        self._request_pilot(key, pilot, not self.runtime_preferences.requested[key])
        self._apply_pending_runtime()

    def toggle_dap(self):
        self._toggle_pilot("director_driver_requested", self.driver_autopilot)

    def toggle_cap(self):
        if getattr(self, "_camera_manual", None) is not None:
            if self.replay_manager.is_replay_active():
                return
            self.set_camera_auto()
            self._request_pilot("director_camera_requested", self.camera_autopilot, True)
            self._apply_pending_runtime()
            return
        self._toggle_pilot("director_camera_requested", self.camera_autopilot)

    def set_mode(self, idx):
        modes = [
            AutopilotMode.BALANCED,
            AutopilotMode.LEADER_ONLY,
            AutopilotMode.MAX_ACTION,
            AutopilotMode.WHOLE_GRID,
            AutopilotMode.CUSTOM,
            AutopilotMode.AUTO_SESSION,
        ]
        if 0 <= idx < len(modes):
            try:
                snap = self._snapshot_autopilot()
                self.driver_autopilot.set_mode(modes[idx])
                self._restore_autopilot(snap)
                self.last_status = f"Mode: {modes[idx].value}"
                self._save_autopilot_settings()
            except Exception as e:
                logger.error(f"[Backend] Set mode error: {e}")

    def toggle_ml(self):
        try:
            enabled = self.driver_autopilot.is_learning_enabled()
            if enabled:
                self.driver_autopilot.disable_learning()
                self.camera_autopilot.disable_learning()
                self.last_status = "ML Learning: OFF"
            else:
                self.driver_autopilot.enable_learning()
                self.camera_autopilot.enable_learning()
                self.last_status = "ML Learning: ON"
            self.settings.set("autopilot_learning", self.driver_autopilot.is_learning_enabled())
            self._schedule_settings_save()
        except Exception as e:
            logger.error(f"[Backend] ML toggle error: {e}")

    def toggle_random(self):
        try:
            enabled = self.driver_autopilot.toggle_random_mode()
            self.settings.set("autopilot_random_focus", bool(enabled))
            self._schedule_settings_save()
            self.last_status = f"Random focus: {'ON' if enabled else 'OFF'}"
        except Exception as e:
            logger.error(f"[Backend] Random toggle error: {e}")

    def toggle_lstm(self):
        try:
            if not hasattr(self.driver_autopilot, "enable_lstm"):
                self.last_status = "LSTM no disponible"
                return
            if not self.driver_autopilot._lstm_enabled:
                reason = self.driver_autopilot.lstm_unavailable_reason()
                if reason:
                    self.last_status = reason
                    return
                # Runtime activation: builds predictor/integrator/collector and
                # loads the checkpoint if present (previously only ''_lstm_enabled''
                # was flipped while components stayed None => dead toggle).
                enabled = self.driver_autopilot.enable_lstm()
                if not enabled:
                    self.last_status = "LSTM: no se pudo cargar el modelo"
                    return
            else:
                self.driver_autopilot.disable_lstm()
                enabled = False
            self.settings.set("autopilot_lstm", bool(enabled))
            self._schedule_settings_save()
            self.last_status = f"LSTM: {'ON' if enabled else 'OFF'}"
        except Exception as e:
            logger.error(f"[Backend] LSTM toggle error: {e}")

    def set_camera(self, name):
        self._select_manual_camera(name, lambda: self.camera_autopilot.set_camera(name))

    def _select_manual_camera(self, name, apply):
        # A director preview is one command, not a change of operating mode.
        # Outside automatic direction the existing manual hold still applies.
        token = object()
        pilot = self.camera_autopilot
        with self._lock:
            preview = self._director_enabled()
            if not preview:
                pilot.pause()
                self._camera_manual = name
            self._camera_request = token
            self.last_status = f"Camera: {name}"

        def worker():
            with pilot.command_lock:
                if self._camera_request is not token:
                    return
                try:
                    ok = apply()
                except Exception as exc:
                    logger.error(f"[Backend] Camera error: {exc}")
                    ok = False
                with self._lock:
                    if self._camera_request is not token:
                        return
                    self._camera_request = None
                    if not preview:
                        if ok:
                            self._confirmed_camera = name
                        else:
                            self._camera_manual = self._confirmed_camera
                            if self._camera_manual is None:
                                pilot.resume()
                    if not ok:
                        self.last_status = f"Camera: {name} (sin LMU o fallo)"

        threading.Thread(target=worker, daemon=True).start()

    def set_driver_interval(self, seconds):
        try:
            self.driver_autopilot._interval = max(2.0, min(60.0, float(seconds)))
            self.last_status = f"Intervalo piloto: {self.driver_autopilot._interval:.0f}s"
            self._save_autopilot_settings()
        except Exception as e:
            logger.error(f"[Backend] Driver interval error: {e}")

    def set_camera_interval(self, seconds):
        try:
            self.camera_autopilot.set_switch_interval(float(seconds))
            self.last_status = f"Intervalo camara: {seconds:.0f}s"
            self._save_autopilot_settings()
        except Exception as e:
            logger.error(f"[Backend] Camera interval error: {e}")

    def set_camera_min_cooldown(self, seconds):
        try:
            self.camera_autopilot.set_min_switch_cooldown(float(seconds))
            self.last_status = f"Cooldown camara: {seconds:.0f}s"
            self._save_autopilot_settings()
        except Exception as e:
            logger.error(f"[Backend] Camera cooldown error: {e}")

    def set_custom_weight(self, key, value):
        try:
            self.driver_autopilot.set_custom_weight(key, float(value))
            self.last_status = f"Weight {key}: {float(value):.1f}"
            self._save_autopilot_settings()
        except Exception as e:
            logger.error(f"[Backend] Custom weight error: {e}")

    def set_class_filter(self, car_class, enabled):
        try:
            enabled_classes = self.driver_autopilot.get_enabled_classes()
            if bool(enabled):
                enabled_classes.add(car_class)
            else:
                enabled_classes.discard(car_class)
            self.driver_autopilot.set_enabled_classes(enabled_classes)
            self._save_autopilot_settings()
        except Exception as e:
            logger.error(f"[Backend] Class filter error: {e}")

    def toggle_preferred(self, slot_id):
        try:
            new_state = self.driver_autopilot.toggle_preferred_car(int(slot_id))
            self.last_status = f"Preferido {slot_id}: {'ON' if new_state else 'OFF'}"
            self._save_autopilot_settings()
            return new_state
        except Exception as e:
            logger.error(f"[Backend] Toggle preferred error: {e}")
            return False

    def clear_preferred(self):
        try:
            self.driver_autopilot.clear_preferred_cars()
            self.last_status = "Favoritos limpiados"
            self._save_autopilot_settings()
        except Exception as e:
            logger.error(f"[Backend] Clear preferred error: {e}")

    def toggle_anchor(self):
        car = self.pinned_car.get_pinned_info()
        if car:
            self.pinned_car.unpin()
            self.last_status = "Ancla liberada"
            return False
        focused = self.race_data.get_focused_car() if hasattr(self.race_data, "get_focused_car") else None
        if focused:
            self.pinned_car.pin(
                focused.slot_id, focused.driver_name, getattr(focused, "car_number", str(focused.slot_id))
            )
            self.last_status = f"Anclado: {focused.driver_name}"
            return True
        self.last_status = "Sin coche enfocado para anclar"
        return False

    def toggle_anchor_slot(self, slot_id):
        try:
            slot_id = int(slot_id)
            car = self.race_data.get_car_by_slot(slot_id) if slot_id >= 0 else None
            if car is None:
                self.last_status = f"Coche {slot_id} no encontrado"
                return False
            pin = self.pinned_car.get_pinned_info()
            if pin and pin[0] == slot_id:
                self.pinned_car.unpin()
                self.last_status = "Ancla liberada"
                return False
            self.pinned_car.pin(
                car.slot_id, car.driver_name, getattr(car, "display_car_number", str(car.slot_id))
            )
            self.last_status = f"Anclado: {car.driver_name}"
            return True
        except Exception as e:
            logger.error(f"[Backend] Toggle anchor error: {e}")
            return False

    def set_camera_auto(self):
        with self._lock:
            self._camera_request = None
            self._camera_manual = self._confirmed_camera = None
            self.camera_autopilot.resume()
            self.last_status = "Camera: Auto"

    def focus_camera(self, camera_id, track_side_group=1):
        camera_id, group = int(camera_id), int(track_side_group)
        name = dict(CAMERA_PRESETS).get(camera_id, str(camera_id))
        def apply():
            if not self.camera_system.apply_preset(camera_id, group):
                return False
            self.camera_autopilot.note_manual_camera(name)
            return True

        self._select_manual_camera(name, apply)

    def open_overlays(self):
        self._open_overlay_url(
            getattr(self.client, "overlay_display_url",
                    "http://localhost:6397/overlays/overlays.html"))

    def _open_overlay_url(self, url):
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as e:
            logger.error(f"[Backend] Open overlay URL error: {e}")

    def feedback(self, value):
        label = "positivo" if value > 0 else "negativo"
        self.last_status = f"Feedback {label} registrado"
        try:
            self.driver_autopilot.add_manual_feedback(value)
            self.camera_autopilot.add_manual_feedback(value)
        except Exception as e:
            logger.error(f"[Backend] Feedback error: {e}")

    def switch_to_next_best(self):
        try:
            candidates = self.driver_autopilot.get_top_candidates_with_score()
            if not candidates:
                return
            current = getattr(self.driver_autopilot, "_last_focus_slot", None)
            next_candidates = [c for c in candidates if c.slot_id != current]
            if next_candidates:
                best = next_candidates[0]
                if self._director_enabled():
                    self.focus_driver(best.slot_id)
                    return
                self.driver_autopilot._pinned_car.pin(
                    best.slot_id, best.driver_name, str(best.slot_id)
                )
                if self.focus_driver(best.slot_id):
                    self.last_status = f"Cambiado a {best.driver_name} (feedback negativo)"

                def unpin():
                    time.sleep(3)
                    try:
                        self.driver_autopilot._pinned_car.unpin()
                    except Exception:
                        pass

                threading.Thread(target=unpin, daemon=True).start()
        except Exception as e:
            logger.error(f"[Backend] Switch candidate error: {e}")

    def switch_to_best_in_class(self, car_class=None):
        """Risan Apps: el mejor candidato de una clase. Sin clase, la del coche en pantalla."""
        from models.class_mapper import ClassMapper
        try:
            norm = lambda value: {"LMP2_ELMS": "LMP2"}.get(*(ClassMapper.normalize(str(value or "")),) * 2)
            current = getattr(self.driver_autopilot, "_last_focus_slot", None)
            focused = getattr(self.state, "focused", None)
            cls_of = lambda o: getattr(o, "car_class_raw", None) or getattr(o, "car_class", "")
            target = norm(car_class) if car_class else norm(cls_of(focused))
            shown = {"IC": "Innovative Car"}.get(target, target)
            if not target or target == "Unknown":
                self.last_status = "No se sabe la clase del coche en pantalla"
                return
            candidates = self.driver_autopilot.get_top_candidates_with_score() or []
            best = next(((c.slot_id, c.driver_name) for c in candidates
                         if norm(c.car_class) == target and c.slot_id != current), None)
            if best is None:
                # Sin candidatos de esa clase: el mejor colocado de la clase en pista.
                cars = sorted((c for c in (self.state.standings or [])
                               if norm(cls_of(c)) == target
                               and c.slot_id != current and getattr(c, "is_on_track", True)),
                              key=lambda c: c.position)
                best = (cars[0].slot_id, cars[0].driver_name) if cars else None
            if best is None:
                self.last_status = f"No hay otro piloto de {shown} en pista"
                return
            slot, name = best
            if self._director_enabled():
                self.focus_driver(slot)
            else:
                self.driver_autopilot._pinned_car.pin(slot, name, str(slot))
                self.focus_driver(slot)

                def unpin():
                    time.sleep(3)
                    try:
                        self.driver_autopilot._pinned_car.unpin()
                    except Exception:
                        pass
                threading.Thread(target=unpin, daemon=True).start()
            self.last_status = f"Mejor de {shown}: {name}"
        except Exception as e:
            logger.error(f"[Backend] Best in class error: {e}")

    # ------------------------------------------------ modo piloto (Risan Apps)
    def toggle_driving_mode(self):
        if self.driving_mode:
            self._leave_driving_mode()
        else:
            self._enter_driving_mode()

    def _enter_driving_mode(self, save=True):
        """Voy a conducir: el programa deja de mandar nada a LMU."""
        from services.lmu_client import LmuClient
        requested = self.runtime_preferences.requested
        cfg = self.replay_manager.get_config()
        if save:
            self.settings.set("driving_mode_saved", dict(
                driver=bool(requested.get("director_driver_requested")),
                camera=bool(requested.get("director_camera_requested")),
                auto_replay=bool(cfg.auto_replay_enabled),
                chat_vote=bool(self.risan.vote.enabled)))
        # Si habia una repeticion en marcha, se vuelve al directo (se permite salir).
        if self.replay_manager.is_replay_active():
            self._safe(self.replay_manager.abort_replay, "Replay")
        cfg.auto_replay_enabled = False
        self._safe(self.replay_manager.clear_queue, "Replay")
        self._request_pilot("director_driver_requested", self.driver_autopilot, False)
        self._request_pilot("director_camera_requested", self.camera_autopilot, False)
        self._camera_manual = self._confirmed_camera = None
        self.risan.vote.enabled = False
        self._set_broadcast_paused(True)
        LmuClient.commands_blocked = True
        self.driving_mode = True
        self.settings.set("driving_mode", True)
        if save:
            self._save_settings_now()
        self.last_status = "MODO PILOTO: el programa no toca LMU. Pulsa otra vez al volver."

    def _leave_driving_mode(self):
        from services.lmu_client import LmuClient
        LmuClient.commands_blocked = False
        self._set_broadcast_paused(False)
        self.driving_mode = False
        saved = self.settings.get("driving_mode_saved") or {}
        cfg = self.replay_manager.get_config()
        if isinstance(saved.get("auto_replay"), bool):
            cfg.auto_replay_enabled = saved["auto_replay"]
        if saved.get("chat_vote") is True:
            self.risan.vote.enabled = True
        if saved.get("driver", True):
            self._request_pilot("director_driver_requested", self.driver_autopilot, True)
        if saved.get("camera", True):
            self._request_pilot("director_camera_requested", self.camera_autopilot, True)
        self._apply_pending_runtime()
        self.settings.set("driving_mode", False)
        self._save_settings_now()
        self.last_status = "Modo piloto desactivado: el director vuelve a mandar"

    def _set_broadcast_paused(self, paused):
        """Modo piloto: overlays ocultos y narrador callado y oculto."""
        from narrador_lmu import narrador
        narrador.PAUSED = bool(paused)
        self._safe(lambda: self.overlay_server.set_hidden(paused), "OverlayServer")

    def _save_settings_now(self):
        try:
            self.settings.save()
        except Exception:
            self._schedule_settings_save()

    def reset_learning(self):
        try:
            self.driver_autopilot.reset_learning()
            self.camera_autopilot.reset_learning()
            self.last_status = "Aprendizaje ML reiniciado"
        except Exception as e:
            logger.error(f"[Backend] Reset learning error: {e}")

    # --------------------------------------------------------------- replay
    def set_auto_replay(self, enabled):
        cfg = self.replay_manager.get_config()
        cfg.auto_replay_enabled = bool(enabled)
        if not enabled:
            self.replay_manager.clear_queue()
        self.last_status = f"Auto replay: {'ON' if enabled else 'OFF'}"
        self._save_replay_settings()

    def set_accident_autofocus(self, enabled):
        try:
            if hasattr(self.driver_autopilot, 'set_accident_autofocus'):
                self.driver_autopilot.set_accident_autofocus(bool(enabled))
            else:
                self.driver_autopilot._accident_autofocus_enabled = bool(enabled)
            self.settings.set("autopilot_accident_autofocus", bool(enabled))
            self._schedule_settings_save()
            self.last_status = f"Accident autofocus: {'ON' if enabled else 'OFF'}"
        except Exception as e:
            logger.error(f"[Backend] Set accident autofocus error: {e}")
            self.last_status = "Accident autofocus: ERROR"

    def set_replay_severity(self, light, medium, strong, very_strong):
        cfg = self.replay_manager.get_config()
        cfg.show_accident_light = bool(light)
        cfg.show_accident_medium = bool(medium)
        cfg.show_accident_strong = bool(strong)
        cfg.show_accident_very_strong = bool(very_strong)
        self._save_replay_settings()

    def set_replay_delay(self, delay):
        cfg = self.replay_manager.get_config()
        cfg.delay_seconds = max(0.0, min(10.0, float(delay)))
        self._save_replay_settings()
        self.last_status = f"Replay delay: {delay:.0f}s"

    def set_replay_duration(self, duration):
        cfg = self.replay_manager.get_config()
        cfg.duration_seconds = max(3.0, min(30.0, float(duration)))
        self._save_replay_settings()
        self.last_status = f"Replay duration: {duration:.0f}s"

    def set_replay_cooldown(self, cooldown):
        cfg = self.replay_manager.get_config()
        cfg.cooldown_seconds = max(2.0, min(30.0, float(cooldown)))
        self._save_replay_settings()

    def set_replay_offset(self, offset):
        cfg = self.replay_manager.get_config()
        cfg.offset_seconds = max(0.0, min(60.0, float(offset)))
        self._save_replay_settings()

    def set_replay_max_queue(self, size):
        cfg = self.replay_manager.get_config()
        cfg.max_queue_size = max(1, min(20, int(size)))
        self._save_replay_settings()

    def set_replay_max_depth(self, minutes):
        cfg = self.replay_manager.get_config()
        cfg.max_replay_depth = max(1.0, min(180.0, float(minutes))) * 60.0
        self._save_replay_settings()

    def trigger_manual_replay(self, seconds_back, driver_id=-1):
        self.replay_manager.trigger_manual_replay(float(seconds_back), driver_id=int(driver_id))
        self.last_status = f"Manual replay: {seconds_back:.0f}s atras (driver {driver_id})"

    def repeat_last_replay(self):
        if self.replay_manager.repeat_last_manual_replay():
            self.last_status = "Repitiendo ultimo replay"
        else:
            self.last_status = self.replay_manager.manual_request_status() or "Replay no disponible"

    def abort_replay(self):
        self.replay_manager.abort_replay()
        self.last_status = "Replay abortado"

    def replay_incident(self, incident):
        if incident is None:
            return
        if not self._mock and (incident.replay_generation is None or
                              incident.replay_generation != self.race_data.control_generation()):
            self.last_status = "Replay no disponible: sesion anterior"
            return
        if getattr(incident, "native_unverified", False):
            from incidents.incident_fusion import native_review_candidate
            if not native_review_candidate(incident):
                self.last_status = "Contacto sin consecuencias relevantes; no reproducir"
                return
            from incidents.replay_target import native_manual_replay_reason
            cfg = self.replay_manager.get_config()
            reason = native_manual_replay_reason(
                incident, self.race_data.get_narrator_snapshot(),
                cfg.max_replay_depth, cfg.offset_seconds)
            from incidents.diagnostics import shared_diagnostics
            shared_diagnostics().record("native_manual_review_requested",
                slot=incident.driver_id, event_time=incident.game_time,
                generation=incident.replay_generation, reason=reason,
                clock_verified=False)
            if reason:
                self.last_status = "Replay contacto no disponible: " + reason
                return
        slot = getattr(incident, "driver_id", -1)
        ts = float(getattr(incident, "game_time", 0.0) or 0.0)
        accepted = self.replay_manager.trigger_incident_replay(
            int(slot), ts, driver_name=getattr(incident, 'driver_name', ''),
            target_generation=getattr(incident, 'replay_generation', None),
            participants=() if getattr(incident, 'native_unverified', False)
            else getattr(incident, 'participants', ()))
        self.last_status = (self.replay_manager.manual_request_status() or
                            ("Replay solicitado: " + self.driver_name_for(incident)
                             if accepted else "Replay no disponible; comprueba el estado"))

    def force_replay_last(self):
        from incidents.incident_fusion import editorial_candidate
        with self._incidents_lock:
            incident = next((row for row in reversed(self._incidents)
                             if editorial_candidate(row)), None)
        if incident is not None:
            self.replay_incident(incident)
        else:
            self.last_status = "No hay incidentes relevantes para reproducir"

    def clear_incidents(self):
        with self._incidents_lock:
            self._incidents.clear()
        self.last_status = "Incidents cleared"

    def clear_replay_queue(self):
        self.replay_manager.clear_queue()
        self.last_status = "Cola de repeticiones vaciada"

    def driver_name_for(self, incident):
        slot = getattr(incident, "driver_id", -1)
        own = getattr(incident, "driver_name", "")
        if own:
            return own
        if getattr(self, '_mock', False):
            car = self.race_data.get_car_by_slot(slot)
            if car and car.driver_name:
                return car.driver_name
        return f"Slot {slot}"

    # ---------------------------------------------------------------- links
    def open_control_panel(self):
        self._open_overlay_url(
            getattr(self.client, "overlay_control_url",
                    "http://localhost:6397/overlays/controlpanel.html"))
        self.last_status = "Opened LMU Control Panel"

    def open_overlay_display(self):
        self._open_overlay_url(
            getattr(self.client, "overlay_display_url",
                    "http://localhost:6397/overlays/overlays.html"))
        self.last_status = "Opened LMU Overlay Display"


def lmu_reachable() -> bool:
    """Quick probe: is the LMU REST API up?"""
    api_url = os.getenv("LMU_API_URL", "http://localhost:6397")
    try:
        import requests
        resp = requests.get(f"{api_url.rstrip('/')}/rest/watch/sessioninfo", timeout=1.0)
        return resp.status_code == 200
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser(prog="lmu-broadcasting-imgui")
    parser.add_argument(
        "--mock", action="store_true",
        help="Run with demo data (no LMU needed)",
    )
    parser.add_argument('--native-contacts', action='store_true',
                        help='Enable experimental REST contact monitoring and evidence collection')
    parser.add_argument('--telemetry-ms', type=int, choices=(25, 50, 100, 250), default=50,
                        help='SHM polling interval in milliseconds (default: 50)')
    parser.add_argument('--camera-diagnostics', action='store_true',
                        help='Enable optional periodic REST camera observation')
    parser.add_argument('--control-lan', action='store_true',
                        help='Permite el control remoto (Stream Deck) desde otro PC de la red local')
    args = parser.parse_args()

    from incidents.diagnostics import shared_diagnostics
    session_log = shared_diagnostics()
    session_log.record("program_started", schema="pythonlmu.session.v1", mock=args.mock,
                       native_contacts=args.native_contacts, telemetry_ms=args.telemetry_ms,
                       camera_diagnostics=args.camera_diagnostics)
    use_mock = args.mock
    if not use_mock:
        # Never substitute fictitious standings for a real broadcast.
        if not lmu_reachable():
            logger.warning("[Backend] LMU not yet reachable; starting in live mode, waiting for data")
    else:
        logger.info("[Backend] Explicit DEMO mode (--mock)")

    backend = BroadcastBackend(mock=use_mock, native_contacts=args.native_contacts,
                               telemetry_ms=args.telemetry_ms, camera_diagnostics=args.camera_diagnostics)
    if args.control_lan or backend.settings.get("allow_lan") is True:
        # Escucha en la red local (OBS, Stream Deck o movil en otro equipo de casa).
        backend.overlay_server._host = "0.0.0.0"
        os.environ["LMU_NARRATOR_HOST"] = "0.0.0.0"  # texto del narrador para el OBS de otro PC
        logger.info("[RemoteControl] Control remoto abierto a la red local")
    try:
        backend.start()
        from ui.imgui_dashboard import ImGuiDashboard
        dashboard = ImGuiDashboard(backend)
        dashboard.run()
    except Exception:
        logger.exception("[ImGui] Dashboard startup/runtime failed")
        raise
    finally:
        try:
            backend.stop()
        finally:
            session_log.record("program_stopped")


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
