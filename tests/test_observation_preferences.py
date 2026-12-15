from types import SimpleNamespace
from unittest.mock import Mock

from main_imgui import BroadcastBackend
from services.settings_service import SettingsService


def backend(tmp_path, mock=False):
    return SimpleNamespace(
        _mock=mock, adaptive_enabled=True, hybrid_review_requested=False,
        settings=SettingsService(str(tmp_path / "settings.json")),
        adaptive_worker=Mock(), embedded_narrator=Mock(),
        overlay_server=SimpleNamespace(narrator_provider=lambda: {}),
        _schedule_settings_save=Mock())


def test_hybrid_review_persists_intent_without_starting_worker(tmp_path):
    b = backend(tmp_path)
    BroadcastBackend.set_hybrid_review(b, True)
    assert b.hybrid_review_requested is True
    assert b.settings.get("hybrid_review_requested") is True
    b.adaptive_worker.start.assert_not_called()
    BroadcastBackend._set_adaptive_runtime(b, False)
    assert not b.adaptive_enabled
    assert b.hybrid_review_requested is True
    assert b.settings.get("hybrid_review_requested") is True
    BroadcastBackend.set_hybrid_review(b, False)
    assert b.settings.get("hybrid_review_requested") is False


def test_narrator_persists_only_accepted_ui_request(tmp_path):
    b = backend(tmp_path)
    b.embedded_narrator.request_enabled.return_value = False
    assert not BroadcastBackend.set_narrator_enabled(b, False)
    assert b.settings.get("narrator_requested") is True
    b.embedded_narrator.request_enabled.return_value = True
    assert BroadcastBackend.set_narrator_enabled(b, False)
    assert b.settings.get("narrator_requested") is False
    assert BroadcastBackend.set_narrator_enabled(b, True)
    assert b.settings.get("narrator_requested") is True


def test_demo_cannot_enable_or_save_observation_requests(tmp_path):
    b = backend(tmp_path, mock=True)
    BroadcastBackend.set_hybrid_review(b, True)
    assert not b.hybrid_review_requested
    assert b.settings.get("hybrid_review_requested") is False
    assert not BroadcastBackend.set_narrator_enabled(b, False)
    assert b.settings.get("narrator_requested") is True
    b.embedded_narrator.request_enabled.assert_not_called()
