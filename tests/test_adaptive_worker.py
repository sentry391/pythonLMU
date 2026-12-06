from unittest.mock import Mock
from autopilot.adaptive_worker import AdaptiveWorker


def test_submit_does_not_wait_for_lifecycle():
    worker = AdaptiveWorker()
    with worker._lock:
        assert worker.submit("predict", "race", "session", (), [], 1) is False


def test_disabled_worker_is_safe_and_does_not_start():
    worker = AdaptiveWorker()
    assert worker.submit("predict", "race", "session", (), [], 1) is False
    assert worker.stats()["status"] == "disabled"
    worker.stop()
    worker.stop()


def test_spawn_failure_is_reported_and_resources_released(monkeypatch):
    worker = AdaptiveWorker()
    context = Mock()
    process = context.Process.return_value
    process.start.side_effect = OSError("spawn failed")
    monkeypatch.setattr(worker, "_context", context)
    assert worker.start() is False
    assert worker.stats()["status"] == "unavailable"
    assert "spawn failed" in worker.stats()["reason"]
    assert worker._process is None
    process.close.assert_called_once()
    worker.stop()


def test_backend_adaptive_opt_in_requires_recording():
    from main_imgui import BroadcastBackend
    backend = BroadcastBackend.__new__(BroadcastBackend)
    from services.settings_service import SettingsService
    from services.runtime_preferences import RuntimePreferences
    from types import SimpleNamespace
    backend._mock = False
    backend.settings = SettingsService()
    backend.runtime_preferences = RuntimePreferences(backend.settings)
    backend.race_data = Mock()
    backend.race_data.automatic_control_allowed.return_value = True
    backend.race_data.get_latest_session_info.return_value = SimpleNamespace(session="PRACTICE1")
    backend.replay_manager = Mock()
    backend.replay_manager.narrator_live_allowed.return_value = True
    backend.driver_autopilot = Mock(is_active=False)
    backend.camera_autopilot = Mock(is_active=False)
    backend.adaptive_enabled = False
    backend.training_recorder = Mock(enabled=False)
    backend.training_recorder.set_enabled.side_effect = lambda value: setattr(backend.training_recorder, "enabled", value)
    backend.timed_training_recorder = Mock()
    backend.adaptive_worker = Mock()
    backend.adaptive_worker.start.return_value = True
    backend.set_adaptive_learning(True)
    backend.adaptive_worker.start.assert_not_called()
    backend.set_training_recording(True)
    backend.set_adaptive_learning(True)
    assert backend.adaptive_enabled
    assert backend.settings.get("adaptive_learning_requested") is True
    backend._set_adaptive_runtime(False)
    assert backend.settings.get("adaptive_learning_requested") is True
    backend._apply_pending_runtime()
    backend.adaptive_worker.start.assert_called_once()
    backend.set_training_recording(False)
    assert not backend.adaptive_enabled
    assert backend.settings.get("training_recording_requested") is False
    assert backend.settings.get("adaptive_learning_requested") is False
    assert backend.adaptive_worker.stop.call_count == 2


def test_cpu_window_reports_one_core_and_idle():
    from autopilot.adaptive_worker import CpuWindow
    window = CpuWindow(10.0, 3.0)
    assert window.sample(10.0, 3.0) is None
    assert window.sample(12.0, 4.0) == 50.0
    assert window.sample(14.0, 4.0) == 0.0
    assert window.sample(15.0, 5.5) == 150.0
