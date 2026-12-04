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
    backend._mock = False
    backend.adaptive_enabled = False
    backend.training_recorder = Mock(enabled=False)
    backend.timed_training_recorder = Mock()
    backend.adaptive_worker = Mock()
    backend.adaptive_worker.start.return_value = True
    backend.set_adaptive_learning(True)
    backend.adaptive_worker.start.assert_not_called()
    backend.training_recorder.enabled = True
    backend.set_adaptive_learning(True)
    assert backend.adaptive_enabled
    backend.set_training_recording(False)
    assert not backend.adaptive_enabled
    backend.adaptive_worker.stop.assert_called_once()
