from services.runtime_preferences import RuntimePreferences
from services.settings_service import SettingsService


def test_runtime_preferences_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    settings = SettingsService(str(path))
    prefs = RuntimePreferences(settings)
    assert not prefs.pending
    prefs.request("training_recording_requested", True)
    prefs.request("adaptive_learning_requested", True)
    prefs.request("director_driver_requested", True)
    assert prefs.take("adaptive_learning_requested")
    assert not prefs.take("adaptive_learning_requested")
    settings.save()
    restored = SettingsService(str(path))
    restored.load()
    again = RuntimePreferences(restored)
    assert again.pending == {"training_recording_requested", "adaptive_learning_requested",
                             "director_driver_requested"}
    assert not again.requested["director_camera_requested"]


def test_explicit_off_cancels_pending(tmp_path):
    settings = SettingsService(str(tmp_path / "settings.json"))
    prefs = RuntimePreferences(settings)
    prefs.request("director_camera_requested", True)
    prefs.request("director_camera_requested", False)
    assert not prefs.take("director_camera_requested")
    assert settings.get("director_camera_requested") is False


def test_demo_and_invalid_booleans_do_not_restore():
    settings = SettingsService()
    settings.set("training_recording_requested", True)
    settings.set("adaptive_learning_requested", "false")
    assert RuntimePreferences(settings).pending == {"training_recording_requested"}
    demo = RuntimePreferences(settings, mock=True)
    assert not demo.pending
    demo.request("training_recording_requested", False)
    assert settings.get("training_recording_requested") is True
