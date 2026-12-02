"""Tests for shared autopilot settings application (normal + autonomous mode).

Verifies the persisted settings (mode, intervals, classes, weights, preferred
cars, driver cooldown and the new camera roles/probabilities keys) reach both
driver and camera autopilots through services.autopilot_settings_applier.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services.settings_service import SettingsService
from services.autopilot_settings_applier import apply_autopilot_settings
from autopilot.autopilot_settings import AutopilotMode


def _tda():
    if os.path.dirname(__file__) not in sys.path:
        sys.path.insert(0, os.path.dirname(__file__))
    import test_driver_autopilot as tda
    return tda


def test_default_settings_include_new_keys():
    svc = SettingsService(config_path=os.path.join(str(__import__('tempfile').mkdtemp()), "missing.json"))
    svc.load()
    assert svc.get("autopilot_driver_cooldown_seconds") == 40
    assert svc.get("autopilot_driver_cooldown_intensity_threshold") == 0.8
    assert svc.get("autopilot_driver_enable_cooldown") is True
    assert svc.get("autopilot_driver_hard_exclude") is True
    assert svc.get("autopilot_camera_list") == ["CIRCUITO", "Piloto", "SWINGMAN", "PITSTOP"]
    assert svc.get("autopilot_camera_roles")["swingman"] == "SWINGMAN"
    assert svc.get("autopilot_camera_probabilities")["incident_swingman"] == 70.0


def _driver_autopilot():
    tda = _tda()
    from autopilot.driver_autopilot import DriverAutopilot
    return DriverAutopilot(
        tda.MockLmuClient(), tda.MockRaceDataService(), tda.MockPinnedCarService(),
        interval=10, use_enhanced=False, learning_enabled=False,
    )


def _camera_autopilot():
    from unittest.mock import MagicMock
    from autopilot.camera_autopilot import CameraAutopilot
    return CameraAutopilot(
        MagicMock(), MagicMock(), None,
        switch_interval=10, learning_enabled=False,
    )


def test_applier_applies_driver_settings():
    dap = _driver_autopilot()
    s = SettingsService(config_path="nope.json")
    s.set("autopilot_mode", "LeaderOnly")
    s.set("autopilot_driver_interval", 7)
    s.set("autopilot_enabled_classes", ["Hypercar"])
    s.set("autopilot_weights", {"battle": 2.5})
    s.set("autopilot_preferred_cars", [4])
    s.set("autopilot_driver_cooldown_seconds", 55)
    s.set("autopilot_driver_cooldown_intensity_threshold", 0.9)
    s.set("autopilot_driver_enable_cooldown", False)
    s.set("autopilot_driver_hard_exclude", False)

    assert apply_autopilot_settings(dap, _camera_autopilot(), s) is True

    assert dap.get_mode() == AutopilotMode.LEADER_ONLY
    assert dap._interval == 7
    assert dap.get_enabled_classes() == {"Hypercar"}
    assert dap.get_custom_weights()["battle"] == pytest.approx(2.5)
    assert dap.get_preferred_cars() == [4]

    cfg = dap.get_cooldown_config()
    assert cfg["cooldown_seconds"] == 55
    assert cfg["intensity_threshold"] == 0.9
    assert cfg["enabled"] is False
    assert cfg["hard_exclude"] is False


def test_applier_applies_camera_settings():
    cap = _camera_autopilot()
    s = SettingsService(config_path="nope.json")
    s.set("autopilot_camera_interval", 20)
    s.set("autopilot_camera_cooldown", 12)
    s.set("autopilot_camera_list", ["TV1", "Piloto"])
    s.set("autopilot_camera_roles", {"swingman": "Drone"})
    s.set("autopilot_camera_probabilities", {"incident_swingman": 0.0})

    assert apply_autopilot_settings(_driver_autopilot(), cap, s) is True

    assert cap.get_switch_interval() == 20
    assert cap.get_min_switch_cooldown() == 12
    assert cap.get_cameras() == ["TV1", "Piloto"]
    assert cap.get_camera_roles()["circuito"] == "CIRCUITO"
    assert cap.get_camera_roles()["swingman"] == "Drone"
    assert cap.get_probabilities()["incident_swingman"] == 0.0


def test_env_overrides_win_over_settings():
    dap = _driver_autopilot()
    s = SettingsService(config_path="nope.json")
    s.set("autopilot_driver_interval", 30)
    apply_autopilot_settings(
        dap, _camera_autopilot(), s,
        overrides={"autopilot_driver_interval": "5"},
    )
    assert dap._interval == 5


def test_select_camera_honors_roles_and_probabilities():
    cap = _camera_autopilot()
    cap.set_camera_roles({"circuito": "TV1"})
    cap.set_probabilities({"incident_swingman": 0.0})
    # incident with swingman probability 0 -> always the (remapped) circuito.
    assert cap._select_camera("incident") == "TV1"
    # FCY hard-switches to circuito regardless of probabilities.
    cap._is_full_course_yellow = True
    assert cap._select_camera("default") == "TV1"


def test_defaults_preserve_legacy_camera_behaviour():
    cap = _camera_autopilot()
    # Without configuration the roles/probabilities match the legacy values.
    assert cap._select_camera("fcy") == "CIRCUITO"
    assert cap.get_camera_roles()["swingman"] == "SWINGMAN"
    assert cap.get_probabilities()["battle_swingman_close"] == 25.0
    assert cap.get_probabilities()["default_swingman"] == 10.0