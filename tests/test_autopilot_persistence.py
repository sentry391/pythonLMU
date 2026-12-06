"""Tests for UI config persistence via SettingsService and BroadcastBackend."""
import os
import json

from services.settings_service import SettingsService


def test_default_settings_contain_autopilot_config():
    defaults = SettingsService.DEFAULT_SETTINGS
    assert "autopilot_mode" in defaults
    assert "autopilot_driver_interval" in defaults
    assert "autopilot_camera_interval" in defaults
    assert "autopilot_camera_cooldown" in defaults
    assert isinstance(defaults["autopilot_enabled_classes"], list)
    weights = defaults["autopilot_weights"]
    for key in ("battle", "overtake", "position", "pace", "storyline",
                "cluster_bonus", "trending", "proximity", "prediction",
                "closing_laps", "urgency", "fuel", "consistency", "volatility"):
        assert key in weights
    assert isinstance(defaults["autopilot_preferred_cars"], list)


def test_settings_roundtrip_autopilot_config(tmp_path):
    path = os.path.join(str(tmp_path), "settings.json")
    svc = SettingsService(config_path=path)
    svc.load()
    svc.set("autopilot_mode", "Custom")
    svc.set("autopilot_driver_interval", 23.0)
    svc.set("autopilot_camera_interval", 17.0)
    svc.set("autopilot_camera_cooldown", 12.0)
    svc.set("autopilot_enabled_classes", ["Hypercar", "LMP3"])
    svc.set("autopilot_weights", {"battle": 6.5, "fuel": 3.0})
    svc.set("autopilot_preferred_cars", [3, 31])
    svc.save()

    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    assert raw["autopilot_mode"] == "Custom"
    assert raw["autopilot_driver_interval"] == 23.0
    assert raw["autopilot_weights"]["battle"] == 6.5

    reloaded = SettingsService(config_path=path)
    reloaded.load()
    assert reloaded.get("autopilot_mode") == "Custom"
    assert reloaded.get("autopilot_driver_interval") == 23.0
    assert reloaded.get("autopilot_camera_interval") == 17.0
    assert reloaded.get("autopilot_camera_cooldown") == 12.0
    assert reloaded.get("autopilot_enabled_classes") == ["Hypercar", "LMP3"]
    assert reloaded.get("autopilot_weights")["battle"] == 6.5
    assert reloaded.get("autopilot_preferred_cars") == [3, 31]


def test_backend_autopilot_persistence_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'profile'))
    from main_imgui import BroadcastBackend

    path = os.path.join(str(tmp_path), "settings.json")
    backend = BroadcastBackend(mock=True)
    try:
        backend.settings._config_path = path
        backend.settings.load()

        backend.set_mode(4)
        backend.set_driver_interval(23.0)
        backend.set_camera_interval(17.0)
        backend.set_camera_min_cooldown(12.0)
        backend.set_custom_weight("battle", 6.5)
        backend.set_class_filter("GT3", False)
        backend.toggle_preferred(31)
        backend.toggle_preferred(3)

        # The GUI deliberately delays disk writes while controls are changing.
        assert backend._settings_save_due is not None
        assert not os.path.exists(path)
        backend._flush_settings(force=True)
        assert backend._settings_save_due is None

        reloaded = SettingsService(config_path=path)
        reloaded.load()
        assert reloaded.get("autopilot_mode") == "Custom"
        assert reloaded.get("autopilot_driver_interval") == 23.0
        assert reloaded.get("autopilot_camera_interval") == 17.0
        assert reloaded.get("autopilot_camera_cooldown") == 12.0
        assert reloaded.get("autopilot_weights")["battle"] == 6.5
        assert "GT3" not in reloaded.get("autopilot_enabled_classes")
        assert reloaded.get("autopilot_preferred_cars") == []
        assert sorted(backend.driver_autopilot.get_preferred_cars()) == [3, 31]
        # Simulate the session-local selections being cleared on restart.
        backend.driver_autopilot.clear_preferred_cars()

        backend.settings._config_path = path
        backend.settings.load()
        backend._load_autopilot_settings()

        assert backend.driver_autopilot.get_mode_name() == "Custom"
        assert backend.driver_autopilot._interval == 23.0
        assert backend.driver_autopilot.get_custom_weights()["battle"] == 6.5
        assert "GT3" not in backend.driver_autopilot.get_enabled_classes()
        assert not backend.driver_autopilot.get_preferred_cars()
        assert backend.camera_autopilot.get_switch_interval() == 17.0
        assert backend.camera_autopilot.get_min_switch_cooldown() == 12.0

        snap = backend._snapshot_autopilot()
        backend.driver_autopilot.set_mode(type(backend.driver_autopilot._mode).BALANCED)
        backend._restore_autopilot(snap)
        assert backend.driver_autopilot.get_custom_weights()["battle"] == 6.5
    finally:
        backend.stop()

def test_deferred_settings_flush_respects_deadline():
    from main_imgui import BroadcastBackend
    from unittest.mock import Mock, patch

    backend = BroadcastBackend.__new__(BroadcastBackend)
    backend.settings = Mock()
    with patch("main_imgui.time.monotonic", return_value=100.0):
        backend._schedule_settings_save()
        backend._flush_settings()
    backend.settings.save.assert_not_called()
    with patch("main_imgui.time.monotonic", return_value=100.6):
        backend._flush_settings()
        backend._flush_settings()
    backend.settings.save.assert_called_once_with()


def test_shutdown_flushes_pending_settings(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'profile'))
    from main_imgui import BroadcastBackend
    backend = BroadcastBackend(mock=True)
    path = tmp_path / "shutdown.json"
    try:
        backend.settings._config_path = str(path)
        backend.set_driver_interval(24.0)
    finally:
        backend.stop()
    assert json.loads(path.read_text(encoding="utf-8"))["autopilot_driver_interval"] == 24.0
