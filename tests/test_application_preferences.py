import json
from services.settings_service import SettingsService


def test_migration_preserves_original_and_future_versions(tmp_path):
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"manual_replay_seconds": 23, "autopilot_preferred_cars": [7],
                               "custom": {"value": 2}}), encoding="utf-8")
    original = old.read_bytes()
    root = tmp_path / "profile"
    live = SettingsService.for_application(legacy_path=old, profile_root=root)
    assert live.get("custom") == {"value": 2}
    assert live.get("autopilot_preferred_cars") == []
    assert live.visual_preferences()["manual_replay_seconds"] == 23
    assert old.read_bytes() == original
    live.set("manual_replay_seconds", 31)
    assert live.save()
    again = SettingsService.for_application(legacy_path=old, profile_root=root)
    assert again.visual_preferences()["manual_replay_seconds"] == 31


def test_demo_is_separate(tmp_path):
    root = tmp_path / "profile"
    live = SettingsService.for_application(legacy_path=tmp_path / "missing", profile_root=root)
    live.set("training_recording_requested", True)
    assert live.save()
    demo = SettingsService.for_application(mock=True, profile_root=root)
    assert demo.get("training_recording_requested") is False
    demo.set("manual_replay_seconds", 51)
    assert demo.save()
    assert SettingsService.for_application(profile_root=root).get("manual_replay_seconds") == 10.0
    assert SettingsService.for_application(mock=True, profile_root=root).get("manual_replay_seconds") == 51


def test_visual_validation():
    settings = SettingsService()
    settings.set("manual_replay_seconds", float("nan"))
    settings.set("incident_severity_filter", [1, False, True, True])
    settings.set("incident_status_filter", True)
    settings.set("standings_category", [])
    assert settings.visual_preferences() == dict(manual_replay_seconds=10.0,
        incident_severity_filter=[True]*4, incident_status_filter=0, standings_category="All Classes",
        simple_mode=False)
    settings.set("manual_replay_seconds", 90)
    assert settings.visual_preferences()["manual_replay_seconds"] == 60


def test_narrator_and_hybrid_review_preferences_roundtrip(tmp_path):
    root = tmp_path / "profile"
    live = SettingsService.for_application(profile_root=root, legacy_path=tmp_path / "missing")
    assert live.get("narrator_requested") is True
    assert live.get("hybrid_review_requested") is False
    live.set("narrator_requested", False)
    live.set("hybrid_review_requested", True)
    assert live.save()
    restored = SettingsService.for_application(profile_root=root)
    assert restored.get("narrator_requested") is False
    assert restored.get("hybrid_review_requested") is True
    demo = SettingsService.for_application(mock=True, profile_root=root)
    assert demo.get("hybrid_review_requested") is False
    assert demo.get("narrator_requested") is True
