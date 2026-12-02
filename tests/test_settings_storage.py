import json
from services.settings_service import SettingsService


def test_partial_nested_config_preserves_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"class_filters": {"gt3": False}, "custom": 123}), encoding="utf-8")
    settings = SettingsService(str(path))
    settings.load()
    assert settings.get_class_filters()["gt3"] is False
    assert settings.get_class_filters()["hypercar"] is True
    assert settings.get("custom") == 123


def test_failed_serialization_preserves_previous_file(tmp_path):
    path = tmp_path / "settings.json"
    settings = SettingsService(str(path))
    settings.save()
    original = path.read_bytes()
    settings.set("invalid", object())
    settings.save()
    assert path.read_bytes() == original
    assert not list(tmp_path.glob(".settings-*.tmp"))


def test_save_and_reload(tmp_path):
    path = tmp_path / "nested" / "settings.json"
    settings = SettingsService(str(path))
    settings.set("custom", "test")
    settings.save()
    loaded = SettingsService(str(path))
    loaded.load()
    assert loaded.get("custom") == "test"


def test_invalid_root_preserves_settings(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("[]", encoding="utf-8")
    settings = SettingsService(str(path))
    settings.load()
    assert settings.get("autopilot_interval") == 10
