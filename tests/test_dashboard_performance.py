from types import SimpleNamespace
from unittest.mock import Mock
from autopilot.overtake_predictor import OvertakePredictor
from main_imgui import BroadcastBackend
from ui.imgui_dashboard import configure_dashboard_fps
from imgui_bundle import hello_imgui


def test_dashboard_render_limit_uses_supported_binding():
    params = hello_imgui.RunnerParams()
    cap = configure_dashboard_fps(params)
    assert params.fps_idling.enable_idling
    assert params.fps_idling.fps_idle == 10
    assert cap == hasattr(params.fps_idling, "fps_max")
    if cap:
        assert params.fps_idling.fps_max == 30


def test_dashboard_supports_older_binding_without_max_fps():
    params = SimpleNamespace(fps_idling=SimpleNamespace(enable_idling=False, fps_idle=0))
    assert not configure_dashboard_fps(params)
    assert params.fps_idling.enable_idling
    assert params.fps_idling.fps_idle == 10


def test_dashboard_stats_reuses_overtake_prediction_count():
    predictor = OvertakePredictor()
    predictor._previous_predictions = [object(), object()]
    predictor.get_all_predictions = Mock(side_effect=AssertionError("UI must not run predictions"))
    dap = SimpleNamespace(get_mode_name=lambda: "Balanced", get_effective_profile=lambda: "Balanced",
                          _overtake_predictor=predictor)
    backend = SimpleNamespace(driver_autopilot=dap)
    assert BroadcastBackend._collect_autopilot_stats(backend)["overtakes"] == 2
    predictor.get_all_predictions.assert_not_called()
    assert len(predictor._previous_predictions) == 2


def test_empty_incident_history_clears_overlay():
    import threading
    backend = SimpleNamespace(race_data=Mock(), overlay_server=Mock(),
                              _incidents_lock=threading.Lock(), _incidents=[],
                              _incident_generation=2, _mock=False)
    backend.race_data.get_latest_standings.return_value = []
    backend.race_data.get_latest_session_info.return_value = None
    backend.race_data.get_focused_car.return_value = None
    BroadcastBackend.push_overlay_data(backend)
    backend.overlay_server.update_events.assert_called_once_with([])
