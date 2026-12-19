"""Dashboard controls exercised without LMU or a GUI window."""
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

from autopilot.camera_autopilot import CameraAutopilot
from core.camera_system import CameraSystem
from models.session_info import SessionInfo
from services.runtime_preferences import RuntimePreferences


def backend():
    from main_imgui import BroadcastBackend
    b = BroadcastBackend.__new__(BroadcastBackend)
    b._lock = threading.Lock()
    b._camera_manual = b._confirmed_camera = b._camera_request = None
    b._mock = True
    b.client = Mock()
    b.client.change_camera.return_value = True
    b.race_data = Mock()
    b.driver_autopilot = Mock(is_active=True)
    b.replay_manager = Mock()
    b.replay_manager.is_replay_active.return_value = False
    b.camera_system = CameraSystem(b.client)
    b.camera_autopilot = CameraAutopilot(b.client, b.race_data, learning_enabled=False)
    b.camera_autopilot._active = True
    b.runtime_preferences = RuntimePreferences(Mock(), mock=True)
    for key in ("director_driver_requested", "director_camera_requested"):
        b.runtime_preferences.request(key, True)
    return b


def immediate(*, target, daemon):
    return SimpleNamespace(start=target)


def test_preset_holds_until_auto_even_when_worker_has_decided_to_switch():
    b = backend()
    pilot = b.camera_autopilot
    with patch("main_imgui.threading.Thread", immediate):
        b.focus_camera(3, 2)
    assert b._camera_manual == "Persecución"
    assert pilot.is_paused() and not pilot._automatic_camera_allowed()
    assert not pilot._switch_camera("CIRCUITO")
    b.client.change_camera.assert_called_once_with(3, slot_id=2, cycle=False)
    assert b.runtime_preferences.requested["director_camera_requested"]
    b.driver_autopilot.stop.assert_not_called()
    b.set_camera_auto()
    assert b._camera_manual is None and not pilot.is_paused()
    assert pilot._switch_camera("CIRCUITO")


def test_named_camera_released_by_reactivating_director():
    b = backend()
    with patch("main_imgui.threading.Thread", immediate):
        b.set_camera("PILOTO")
    b.client.change_camera.assert_called_once_with("PILOTO", cycle=False)
    assert b.camera_autopilot.is_paused()
    b.toggle_director()
    assert b._camera_manual is None and not b.camera_autopilot.is_paused()
    assert b.camera_autopilot.is_active
    b.driver_autopilot.stop.assert_not_called()


def test_manual_driver_focus_holds_camera_after_success_only():
    b = backend()
    b.client.focus_driver.return_value = False
    b.focus_driver(0)
    assert b._camera_manual is None
    b.driver_autopilot.notify_manual_focus_change.assert_not_called()
    b.client.focus_driver.return_value = True
    b.focus_driver(0)
    assert b.camera_autopilot.is_paused()
    b.driver_autopilot.notify_manual_focus_change.assert_called_once_with(
        0, b.race_data.get_car_by_slot.return_value)
    b.toggle_cap()
    assert not b.camera_autopilot.is_paused()


def test_failed_preset_restores_previous_mode():
    b = backend()
    b.client.change_camera.side_effect = [False, True, RuntimeError("offline")]
    with patch("main_imgui.threading.Thread", immediate):
        b.focus_camera(1)
        assert not b.camera_autopilot.is_paused() and b._camera_manual is None
        b.focus_camera(2)
        b.focus_camera(3)
    assert b._camera_manual == "Parachoques" and b.camera_autopilot.is_paused()


def test_delayed_requests_cannot_override_newer_preset_or_auto():
    b = backend()
    queued = []
    def enqueue(*, target, daemon):
        return SimpleNamespace(start=lambda: queued.append(target))
    with patch("main_imgui.threading.Thread", enqueue):
        b.focus_camera(1)
        b.focus_camera(2)
        queued[1]()
        queued[0]()
        b.focus_camera(3)
        b.set_camera_auto()
        queued[2]()
    b.client.change_camera.assert_called_once_with(2, slot_id=1, cycle=False)
    assert not b.camera_autopilot.is_paused() and b._camera_manual is None


def test_preset_waits_for_inflight_automatic_switch_and_wins():
    b = backend()
    started, release, completed = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def change(camera, **kwargs):
        calls.append(camera)
        if camera == "CIRCUITO":
            started.set()
            release.wait(5)
        else:
            completed.set()
        return True

    b.client.change_camera.side_effect = change
    worker = threading.Thread(target=b.camera_autopilot._switch_camera, args=("CIRCUITO",))
    worker.start()
    try:
        assert started.wait(3)
        b.focus_camera(3)
        assert b.camera_autopilot.is_paused()
        assert calls == ["CIRCUITO"]
    finally:
        release.set()
        worker.join(5)
    assert completed.wait(3)
    assert calls == ["CIRCUITO", 3]


def test_live_panel_finish_phase_and_percentage():
    from ui import imgui_dashboard as ui
    dashboard = ui.ImGuiDashboard.__new__(ui.ImGuiDashboard)
    state = SimpleNamespace(standings=[], focused=None)
    dashboard.b = SimpleNamespace(state=state)
    dashboard._refresh = Mock()
    for phase, fraction, expected in [(8, .91, "CHECKERED"), (11, 0, "CHECKERED"),
                                      (5, 1, "CHECKERED"), (5, .99, "LIVE")]:
        state.session = SessionInfo(game_phase=phase, race_completion={"timeCompletion": fraction})
        with patch.object(ui, "imgui") as gui:
            gui.button.return_value = False
            dashboard._panel_live()
            assert gui.text_colored.call_args.args[1] == expected
