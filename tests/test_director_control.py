"""Normal-use director control does not alter saved manual settings."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest


def pilot(active):
    p = SimpleNamespace(is_active=active)
    p.start = Mock(side_effect=lambda: setattr(p, "is_active", True))
    p.stop = Mock(side_effect=lambda: setattr(p, "is_active", False))
    return p


def make_backend(dap=False, cap=False):
    from main_imgui import BroadcastBackend
    from services.settings_service import SettingsService
    from services.runtime_preferences import RuntimePreferences
    backend = BroadcastBackend.__new__(BroadcastBackend)
    backend._mock = False
    backend.settings = SettingsService()
    backend.settings.set("director_driver_requested", dap)
    backend.settings.set("director_camera_requested", cap)
    backend.runtime_preferences = RuntimePreferences(backend.settings)
    backend.driver_autopilot = pilot(dap)
    backend.camera_autopilot = pilot(cap)
    backend.replay_manager = Mock()
    backend.replay_manager.is_replay_active.return_value = False
    backend.replay_manager.narrator_live_allowed.return_value = True
    backend.race_data = Mock()
    backend.race_data.automatic_control_allowed.return_value = True
    backend.race_data.get_latest_session_info.return_value = SimpleNamespace(session="RACE1")
    backend.training_recorder = Mock(enabled=False)
    backend._safe = lambda fn, name: fn()
    backend.last_status = ""
    return backend


@pytest.mark.parametrize("dap,cap,target", [(False, False, True), (True, False, True),
                                           (False, True, True), (True, True, False)])
def test_combined_director_control(dap, cap, target):
    from main_imgui import BroadcastBackend
    backend = make_backend(dap, cap)
    backend.toggle_director()
    assert backend.driver_autopilot.is_active is target
    assert backend.camera_autopilot.is_active is target
    assert backend.settings.get("director_driver_requested") is target
    assert backend.settings.get("director_camera_requested") is target
    for p, original in ((backend.driver_autopilot, dap), (backend.camera_autopilot, cap)):
        assert p.start.call_count == int(target and not original)
        assert p.stop.call_count == int(not target and original)


def test_combined_control_does_not_interrupt_replay():
    from main_imgui import BroadcastBackend
    backend = SimpleNamespace(driver_autopilot=pilot(False), camera_autopilot=pilot(False),
                              replay_manager=Mock(), last_status="")
    backend.replay_manager.is_replay_active.return_value = True
    BroadcastBackend.toggle_director(backend)
    backend.driver_autopilot.start.assert_not_called()
    backend.camera_autopilot.start.assert_not_called()


def test_saved_director_waits_for_confirmed_live_and_starts_once():
    backend = make_backend()
    backend.runtime_preferences.request("director_driver_requested", True)
    backend.runtime_preferences.request("director_camera_requested", True)
    backend.race_data.automatic_control_allowed.return_value = False
    backend._apply_pending_runtime()
    backend.race_data.automatic_control_allowed.return_value = True
    backend.replay_manager.narrator_live_allowed.return_value = False
    backend._apply_pending_runtime()
    backend.driver_autopilot.start.assert_not_called()
    backend.camera_autopilot.start.assert_not_called()
    backend.replay_manager.narrator_live_allowed.return_value = True
    backend._apply_pending_runtime()
    backend._apply_pending_runtime()
    backend.driver_autopilot.start.assert_called_once()
    backend.camera_autopilot.start.assert_called_once()


def test_cancel_saved_director_before_session_ready():
    backend = make_backend()
    backend.race_data.automatic_control_allowed.return_value = False
    backend.toggle_director()
    backend.toggle_director()
    backend.race_data.automatic_control_allowed.return_value = True
    backend._apply_pending_runtime()
    backend.driver_autopilot.start.assert_not_called()
    backend.camera_autopilot.start.assert_not_called()
    assert backend.settings.get("director_driver_requested") is False
    assert backend.settings.get("director_camera_requested") is False
