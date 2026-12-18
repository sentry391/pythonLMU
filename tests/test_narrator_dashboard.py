"""The narrator tab must not render retired floating status controls."""

from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from ui import imgui_dashboard


@pytest.mark.parametrize("status, action", [
    ("active", "Desactivar narrador"),
    ("inactive", "Activar narrador"),
    ("error", "Restablecer narrador"),
    ("starting", None),
    ("stopping", None),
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
    if action:
        assert call(action) in gui.button.call_args_list
    else:
        gui.text_disabled.assert_any_call("Transicion en curso")
    assert call("OBS: http://127.0.0.1:8765/overlay") in gui.text.call_args_list
    assert call("Abrir registros del narrador") in gui.button.call_args_list
    config = call("Abrir configuración del narrador")
    if status == "active":
        assert config in gui.button.call_args_list
        backend.open_narrator_config.assert_called_once()
    else:
        assert config not in gui.button.call_args_list
        backend.open_narrator_config.assert_not_called()
    backend.set_narrator_enabled.assert_not_called()
    dashboard._panel_narrator_voice.assert_called_once()


@pytest.mark.parametrize("width", [320, 860])
def test_narrator_panel_imgui_frame(monkeypatch, tmp_path, width):
    """Submit a real ImGui frame without opening a native window or browser."""
    gui = imgui_dashboard.imgui
    monkeypatch.chdir(tmp_path)
    backend = Mock()
    backend.narrator_status.return_value = ("active", "")
    backend.narrator_diagnostics_status.return_value = {
        "error": "", "active": True, "saved": 1_800_000_000, "count": 400
    }
    dashboard = imgui_dashboard.ImGuiDashboard.__new__(imgui_dashboard.ImGuiDashboard)
    dashboard.b = backend
    dashboard._refresh = Mock()
    button = gui.button
    bounds = {}

    def measure(label, *args):
        pressed = button(label, *args)
        bounds[label] = (gui.get_item_rect_min().x, gui.get_item_rect_max().x)
        return pressed

    monkeypatch.setattr(gui, "button", measure)
    previous = gui.get_current_context()
    context = gui.create_context()
    try:
        gui.set_current_context(context)
        io = gui.get_io()
        io.display_size = (width, 540)
        io.delta_time = 1 / 60
        io.backend_flags |= gui.BackendFlags_.renderer_has_textures
        dashboard._setup_style()
        gui.new_frame()
        gui.set_next_window_pos((0, 0))
        gui.set_next_window_size((width, 540))
        gui.begin("Overlay")
        try:
            dashboard._panel_overlay()
        finally:
            gui.end()
        gui.render()
        assert gui.get_draw_data().total_vtx_count > 0
        for label in ("Desactivar narrador", "Abrir configuración del narrador",
                      "Abrir registros del narrador"):
            left, right = bounds[label]
            assert 0 <= left < right <= width, (label, left, right)
        backend.open_narrator_config.assert_not_called()
    finally:
        gui.destroy_context(context)
        if previous is not None:
            gui.set_current_context(previous)
