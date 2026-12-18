"""The narrator tab must not render retired floating status controls."""

from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from ui import imgui_dashboard


@pytest.mark.parametrize("status, action", [
    ("active", "Desactivar narrador"),
    ("inactive", "Activar narrador"),
    ("error", "Restablecer narrador"),
])
def test_overlay_tab_keeps_only_narrator_controls(monkeypatch, status, action):
    gui = Mock()
    gui.button.side_effect = lambda label, *args: label == "Abrir configuración del narrador"
    gui.collapsing_header.return_value = True
    monkeypatch.setattr(imgui_dashboard, "imgui", gui)
    backend = Mock()
    backend.narrator_status.return_value = (status, "")
    backend.narrator_diagnostics_status.return_value = {
        "error": "", "active": False, "saved": None, "count": 0
    }
    dashboard = SimpleNamespace(b=backend, _refresh=Mock(), _panel_narrator_voice=Mock())
    dashboard._panel_narrator = lambda: imgui_dashboard.ImGuiDashboard._panel_narrator(dashboard)
    imgui_dashboard.ImGuiDashboard._panel_overlay(dashboard)

    dashboard._refresh.assert_called_once()
    gui.slider_float.assert_not_called()
    assert gui.text_colored.call_args_list == [call((0.35, 0.80, 1.0, 1.0), "NarradorLMU")]
    assert call(action) in gui.button.call_args_list
    assert call("OBS: http://127.0.0.1:8765/overlay") in gui.text.call_args_list
    assert call("Abrir registros del narrador") in gui.button.call_args_list
    backend.open_narrator_config.assert_called_once()
    backend.set_narrator_enabled.assert_not_called()
    dashboard._panel_narrator_voice.assert_called_once()
