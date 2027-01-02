"""The narrator tab must not render retired floating status controls."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from services.settings_service import SettingsService
from ui import imgui_dashboard


def obs_gui():
    gui = Mock()
    gui.get_style.return_value = SimpleNamespace(
        frame_padding=SimpleNamespace(x=6), item_spacing=SimpleNamespace(x=8))
    gui.calc_text_size.side_effect = lambda text: SimpleNamespace(x=len(text) * 7)
    gui.get_content_region_avail.return_value = SimpleNamespace(x=300)
    return gui


@pytest.mark.parametrize("outcome", ["copied", "unavailable", "mismatch"])
def test_obs_copy_feedback(monkeypatch, outcome):
    gui = obs_gui()
    gui.button.side_effect = [True, False, False]
    url = "http://127.0.0.1:8765/overlay"
    gui.get_clipboard_text.return_value = url if outcome == "copied" else ""
    if outcome == "unavailable":
        gui.set_clipboard_text.side_effect = RuntimeError("Clipboard unavailable")
    clock = Mock()
    clock.monotonic.side_effect = [10.0, 10.0, 11.0, 13.0]
    monkeypatch.setattr(imgui_dashboard, "imgui", gui)
    monkeypatch.setattr(imgui_dashboard, "time", clock)
    panel = imgui_dashboard.ImGuiDashboard.__new__(imgui_dashboard.ImGuiDashboard)
    for _ in range(3):
        panel._narrator_obs_source()
    gui.set_clipboard_text.assert_called_once_with(url)
    assert gui.get_clipboard_text.call_count == (0 if outcome == "unavailable" else 1)
    result = "URL copiada" if outcome == "copied" else "Error al copiar"
    labels = [c.args[0].split("###")[0] for c in gui.button.call_args_list]
    assert labels == ["Copiar URL de OBS", result, "Copiar URL de OBS"]


@pytest.mark.parametrize("status, action", [
    ("active", "Desactivar narrador"),
    ("inactive", "Activar narrador"),
    ("error", "Restablecer narrador"),
    ("starting", None),
    ("stopping", None),
])
def test_overlay_tab_keeps_only_narrator_controls(monkeypatch, status, action):
    gui = obs_gui()
    gui.button.side_effect = lambda label, *args: label == "Abrir configuración del narrador"
    gui.collapsing_header.return_value = True
    monkeypatch.setattr(imgui_dashboard, "imgui", gui)
    backend = Mock()
    backend.narrator_status.return_value = (status, "")
    backend.narrator_diagnostics_status.return_value = {
        "error": "", "active": False, "saved": None, "count": 0
    }
    dashboard = imgui_dashboard.ImGuiDashboard.__new__(imgui_dashboard.ImGuiDashboard)
    dashboard.b = backend
    dashboard._refresh = Mock()
    dashboard._panel_narrator_voice = Mock()
    dashboard._panel_overlay()

    dashboard._refresh.assert_called_once()
    gui.slider_float.assert_not_called()
    # Colores de la version Risan Apps
    assert gui.text_colored.call_args_list == [call(imgui_dashboard._rgba("accent_hi"), "NarradorLMU")]
    if action:
        assert call(action) in gui.button.call_args_list
    else:
        gui.text_disabled.assert_any_call("Transicion en curso")
    assert call("OBS: http://127.0.0.1:8765/overlay") in gui.text_wrapped.call_args_list
    gui.set_clipboard_text.assert_not_called()
    gui.get_clipboard_text.assert_not_called()
    assert call("Abrir carpeta de registros") in gui.button.call_args_list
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
@pytest.mark.parametrize("mode", ["text", "both"])
def test_narrator_panel_imgui_frame(monkeypatch, tmp_path, width, mode):
    """Submit a real ImGui frame without opening a native window or browser."""
    gui = imgui_dashboard.imgui
    monkeypatch.chdir(tmp_path)
    backend = Mock()
    backend.narrator_status.return_value = ("active", "")
    backend.narrator_diagnostics_status.return_value = {
        "error": "", "active": True, "saved": 1_800_000_000, "count": 640,
        "filename": "PythonLMU_20270102_115807_15616.jsonl"
    }
    dashboard = imgui_dashboard.ImGuiDashboard.__new__(imgui_dashboard.ImGuiDashboard)
    dashboard.b = backend
    dashboard._refresh = Mock()
    voice = "Microsoft Helena Desktop - Español (España) Premium"
    backend.narrator_voice_controls.return_value.snapshot.return_value = {
        "preferences": {"mode": mode, "voice": voice, "volume": 80, "rate": 0},
        "state": "idle", "voices": [], "error": "", "catalog_ready": True,
        "catalog": [("es_ES-davefx-medium", "DaveFX", 63, True),
                    ("es_ES-sharvard-medium", "SHARVARD (2 voces)", 77, False)]
    }
    dashboard._piper_selection = {"es_ES-sharvard-medium"}
    button = gui.button
    header = gui.collapsing_header
    combo = gui.begin_combo
    wrapped = gui.text_wrapped
    bounds = {}
    previews = {}
    rows = {}

    def expand(label):
        gui.set_next_item_open(True)
        return header(label)

    def measure_combo(label, preview):
        previews[label] = preview
        opened = combo(label, preview)
        bounds[label] = (gui.get_item_rect_min().x, gui.get_item_rect_max().x)
        return opened

    def measure_wrapped(message):
        wrapped(message)
        rows[message] = gui.get_item_rect_min().y
        bounds[message] = (gui.get_item_rect_min().x, gui.get_item_rect_max().x)

    def measure(label, *args):
        pressed = button(label, *args)
        rows[label] = gui.get_item_rect_min().y
        bounds[label] = (gui.get_item_rect_min().x, gui.get_item_rect_max().x)
        return pressed

    monkeypatch.setattr(gui, "button", measure)
    monkeypatch.setattr(gui, "collapsing_header", expand)
    monkeypatch.setattr(gui, "begin_combo", measure_combo)
    monkeypatch.setattr(gui, "text_wrapped", measure_wrapped)
    previous = gui.get_current_context()
    context = gui.create_context()
    try:
        gui.set_current_context(context)
        io = gui.get_io()
        io.display_size = (width, 760)
        io.delta_time = 1 / 60
        io.backend_flags |= gui.BackendFlags_.renderer_has_textures
        dashboard._setup_style()
        gui.new_frame()
        gui.set_next_window_pos((0, 0))
        gui.set_next_window_size((width, 760))
        gui.begin("Overlay")
        try:
            dashboard._panel_overlay()
        finally:
            gui.end()
        gui.render()
        assert gui.get_draw_data().total_vtx_count > 0
        assert {"Desactivar narrador", "Abrir configuración del narrador",
                "Abrir carpeta de registros", "Detectar voces instaladas",
                "Modo##narrator_output", "Salida##narrator_audio", "Voz##narrator_voice"} <= bounds.keys()
        assert ("Escuchar voz de prueba" in bounds) == (mode == "text")
        assert ("Descargar selección" in bounds) == (mode == "text")
        backend.narrator_voice_controls.return_value.download.assert_not_called()
        address = "OBS: http://127.0.0.1:8765/overlay"
        copy = "Copiar URL de OBS###copy_narrator_obs"
        if width == 320:
            assert rows[copy] > rows[address]
            assert voice in bounds
            assert previews["Voz##narrator_voice"] == "Cambiar voz"
        else:
            assert abs(rows[copy] - rows[address]) <= gui.get_style().frame_padding.y + 1
            assert bounds[copy][0] > bounds[address][1]
            assert voice not in bounds
            assert previews["Voz##narrator_voice"] == voice
        for label, (left, right) in bounds.items():
            assert 0 <= left < right <= width, (label, left, right)
        backend.open_narrator_config.assert_not_called()
    finally:
        gui.destroy_context(context)
        if previous is not None:
            gui.set_current_context(previous)


def test_retired_overlay_values_stay_in_old_profiles_only(tmp_path):
    defaults = Path(__file__).resolve().parents[1] / "config" / "settings.json"
    assert "overlay_settings" not in json.loads(defaults.read_text(encoding="utf-8-sig"))
    old = {"opacity": 0.55, "pos_x": 361, "pos_y": 107}
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"overlay_settings": old}), encoding="utf-8")
    settings = SettingsService.for_application(profile_root=tmp_path)
    settings.set("narrator_requested", False)
    settings.save()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["overlay_settings"] == old
    assert saved["narrator_requested"] is False


def test_piper_catalog_download_requires_click_and_skips_installed(monkeypatch):
    gui = Mock()
    monkeypatch.setattr(imgui_dashboard, "imgui", gui)
    gui.collapsing_header.return_value = True
    gui.checkbox.return_value = (True, True)
    gui.button.side_effect = [False, True]
    panel = imgui_dashboard.ImGuiDashboard.__new__(imgui_dashboard.ImGuiDashboard)
    controls = Mock()
    snapshot = dict(catalog_ready=True, catalog=[
        ("es_ES-davefx-medium", "DaveFX", 63, True),
        ("es_ES-sharvard-medium", "SHARVARD (2 voces)", 77, False),
        ("es_ES-carlfm-x_low", "CarlFM", 28, False)])
    panel._piper_catalog(controls, snapshot)
    controls.download.assert_not_called()
    assert gui.checkbox.call_count == 2
    assert any("105 MB" in c.args[0] for c in gui.text_wrapped.call_args_list)
    panel._piper_catalog(controls, snapshot)
    controls.download.assert_called_once_with(["es_ES-sharvard-medium", "es_ES-carlfm-x_low"])


def test_obs_audio_url_separate_from_overlay(monkeypatch):
    gui, controls = Mock(), Mock()
    monkeypatch.setattr(imgui_dashboard, "imgui", gui)
    panel = imgui_dashboard.ImGuiDashboard.__new__(imgui_dashboard.ImGuiDashboard)
    gui.begin_combo.return_value = True
    gui.selectable.side_effect = [(False,), (True,)]
    gui.button.return_value = False
    panel._narrator_audio_source(controls, {"preferences": {"output": "local"}})
    controls.configure.assert_called_once_with(output="obs")
    gui.begin_combo.return_value = False
    gui.button.return_value = True
    gui.get_clipboard_text.return_value = "http://127.0.0.1:8765/audio"
    panel._narrator_audio_source(controls, {"preferences": {"output": "obs"}, "obs_connected": True})
    gui.set_clipboard_text.assert_called_once_with("http://127.0.0.1:8765/audio")
    gui.text_wrapped.assert_any_call("URL copiada")

    controls.configure.reset_mock()
    gui.begin_combo.return_value = True
    gui.selectable.side_effect = [(True,), (False,)]
    gui.button.reset_mock()
    panel._narrator_audio_source(controls, {"preferences": {"output": "obs"}})
    controls.configure.assert_called_once_with(output="local")
    gui.button.assert_not_called()
    assert any(imgui_dashboard.RISAN_APP_NAME in c.args[0] for c in gui.text_wrapped.call_args_list)

@pytest.mark.parametrize("lan, host", [(False, "127.0.0.1"), (True, "192.168.1.50")])
def test_weather_clipboard_matches_narrator_sources(monkeypatch, lan, host):
    gui = obs_gui()
    gui.button.side_effect = lambda label, *args: label == "Copiar URL de meteorología"
    monkeypatch.setattr(imgui_dashboard, "imgui", gui)
    panel = imgui_dashboard.ImGuiDashboard.__new__(imgui_dashboard.ImGuiDashboard)
    panel.b = Mock()
    panel.b.risan.lan_active = lan
    panel.b.narrator_status.return_value = ("active", "")
    panel.b.narrator_diagnostics_status.return_value = {"error": "", "active": False}
    panel._lan_ip = Mock(return_value="192.168.1.50")
    panel._panel_narrator_voice = Mock()
    panel._panel_narrator()
    gui.set_clipboard_text.assert_called_once_with(f"http://{host}:8765/weather")
    for path in ("audio", "overlay"):
        assert panel._narrator_source_url(path) == f"http://{host}:8765/{path}"
