"""Normal-use director control does not alter saved manual settings."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest


def pilot(active):
    p = SimpleNamespace(is_active=active)
    p.start = Mock(side_effect=lambda: setattr(p, "is_active", True))
    p.stop = Mock(side_effect=lambda: setattr(p, "is_active", False))
    return p


@pytest.mark.parametrize("dap,cap,target", [(False, False, True), (True, False, True),
                                           (False, True, True), (True, True, False)])
def test_combined_director_control(dap, cap, target):
    from main_imgui import BroadcastBackend
    backend = SimpleNamespace(driver_autopilot=pilot(dap), camera_autopilot=pilot(cap),
                              replay_manager=Mock(), last_status="")
    backend.replay_manager.is_replay_active.return_value = False
    backend._safe = lambda fn, name: fn()
    BroadcastBackend.toggle_director(backend)
    assert backend.driver_autopilot.is_active is target
    assert backend.camera_autopilot.is_active is target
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
