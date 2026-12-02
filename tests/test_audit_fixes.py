"""Regression tests for audit fixes (C1-C5)."""
import os
import sys
import time
from unittest.mock import MagicMock

import pytest

from services.settings_service import SettingsService


def _asset_file(relpath):
    return os.path.normpath(os.path.join(os.path.dirname(__file__), '..', relpath))


def _tda():
    if os.path.dirname(__file__) not in sys.path:
        sys.path.insert(0, os.path.dirname(__file__))
    import test_driver_autopilot as tda
    return tda


def test_settings_url_defaults_point_to_real_ports(tmp_path):
    svc = SettingsService(config_path=os.path.join(str(tmp_path), "missing.json"))
    svc.load()
    assert svc.lmu_api_url == "http://localhost:6397"
    assert svc.lmu_ws_url == "ws://localhost:6398"
    assert svc.get("overlay_server_host") == "127.0.0.1"
    assert svc.overlay_server_port == 8081


def test_driver_reset_learning_uses_actual_engine_method():
    tda = _tda()
    from autopilot.driver_autopilot import DriverAutopilot

    ap = DriverAutopilot(
        tda.MockLmuClient(), tda.MockRaceDataService(), tda.MockPinnedCarService(),
        interval=10, use_enhanced=False, learning_enabled=False,
    )
    ap._learning_engine = MagicMock()
    ap.reset_learning()
    ap._learning_engine.reset_learning.assert_called_once()
    assert ap._decision_history == []


def test_camera_reset_learning_uses_actual_engine_method():
    tda = _tda()
    from autopilot.driver_autopilot import DriverAutopilot
    from autopilot.camera_autopilot import CameraAutopilot

    dap = DriverAutopilot(
        tda.MockLmuClient(), tda.MockRaceDataService(), tda.MockPinnedCarService(),
        interval=10, use_enhanced=False, learning_enabled=False,
    )
    cap = CameraAutopilot(
        tda.MockLmuClient(), tda.MockRaceDataService(), dap,
        switch_interval=10, learning_enabled=False,
    )
    cap._learning_engine = MagicMock()
    cap.reset_learning()
    cap._learning_engine.reset_learning.assert_called_once()
    assert cap._decision_history == []


def test_overlay_server_defaults_to_localhost():
    from services.overlay_server_service import OverlayServerService

    svc = OverlayServerService()
    assert svc._host == "127.0.0.1"
    assert svc._port == 8081


def test_standings_overlay_escapes_player_data():
    with open(_asset_file(os.path.join("src", "overlays_web", "standings.html")), encoding="utf-8") as f:
        html = f.read()
    assert "esc(s.driver_name)" in html
    assert "esc(s.team_name)" in html
    assert "esc(s.car_class)" in html
    assert "${s.driver_name}" not in html


def test_web_overlays_share_escaping_helper():
    with open(_asset_file(os.path.join("src", "overlays_web", "app.js")), encoding="utf-8") as f:
        js = f.read()
    assert "function esc(str)" in js
    assert "&lt;" in js


def test_setup_entry_points_resolve():
    with open(_asset_file("setup.py"), encoding="utf-8") as f:
        setup = f.read()
    assert "src.main_imgui:main" in setup
    assert "src.main:main" not in setup
    assert "professional_theme:main" not in setup
    assert "imgui_bundle>=1.92.4" in setup


@pytest.mark.ml
def test_auto_training_runs_in_background(tmp_path):
    from core.learning_engine import LearningEngine

    engine = LearningEngine(
        max_memory=5000,
        model_dir=os.path.join(str(tmp_path), "models"),
    )
    engine._training_threshold = 50

    for i in range(100):
        engine.record_decision(
            decision_type="camera",
            features={"battle": float(i % 10), "position": float(i)},
            decision="TV1",
            feedback=0.6,
            interval_seconds=10 if i % 2 == 0 else 15,
        )

    deadline = time.time() + 60
    while engine.is_training() and time.time() < deadline:
        time.sleep(0.2)
    assert engine._camera_model is not None
    assert engine._interval_model is not None

    second = engine._schedule_training()
    assert second or engine.is_training()