"""Ejecuta los paneles del panel ImGui con un imgui simulado, para cazar errores de Python."""
import sys, types, tempfile, threading, time
from types import SimpleNamespace as C
from unittest.mock import MagicMock
SRC = sys.argv[1]; sys.path.insert(0, SRC)
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
MODE = {"press": False}
class Enum:
    def __getattr__(self, n): return 1
calls = {}
class Vec(tuple):
    @property
    def x(self): return self[0]
    @property
    def y(self): return self[1]
class Imgui(types.ModuleType):
    def __getattr__(self, name):
        if name.endswith("_") and name[0].isupper(): return Enum()
        if name[0].isupper(): return Enum()
        def fn(*a, **k):
            calls[name] = calls.get(name, 0) + 1
            if name in ("button", "small_button", "menu_item_simple"): return MODE["press"]
            if name == "menu_item": return (MODE["press"], False)
            if name in ("checkbox",): return (MODE["press"], (not a[1]) if MODE["press"] else a[1])
            if name in ("input_text",): return (MODE["press"], a[1] + ("x" if MODE["press"] else ""))
            if name in ("input_int",): return (MODE["press"], a[1])
            if name.startswith("slider"): return (False, a[1])
            if name in ("selectable",): return (MODE["press"], False)
            if name in ("begin_combo", "collapsing_header", "begin_menu", "begin_tab_bar", "begin_table", "begin_child"): return True
            if name == "begin_tab_item": return (True, None)
            if name in ("begin", "begin_popup_modal"): return (True, None)
            if name in ("get_content_region_avail",): return Vec((800.0, 600.0))
            if name == "get_style": return C(item_spacing=Vec((8.0, 6.0)), frame_padding=Vec((8.0, 5.0)), item_inner_spacing=Vec((6.0, 5.0)), window_padding=Vec((12.0, 10.0)))
            if name == "calc_text_size": return Vec((7.0 * len(str(a[0]) if a else 0), 14.0))
            if name in ("get_frame_height", "get_text_line_height", "get_frame_height_with_spacing", "get_cursor_pos_x", "get_cursor_pos_y"): return 20.0
            if name == "get_clipboard_text": return ""
            if name in ("get_cursor_screen_pos", "get_window_pos", "get_window_size", "get_item_rect_min", "get_item_rect_max"): return Vec((0.0, 0.0))
            if name == "get_main_viewport": return C(work_pos=Vec((0, 0)), work_size=Vec((1280, 800)), pos=Vec((0,0)), size=Vec((1280,800)))
            if name in ("get_window_width",): return 1280.0
            if name in ("get_font",): return object()
            if name in ("is_item_deactivated_after_edit", "is_item_active", "is_item_hovered", "is_mouse_double_clicked"): return False
            if name == "get_color_u32": return 0
            return None
        return fn
im = Imgui("imgui"); hello = MagicMock()
bundle = types.ModuleType("imgui_bundle"); bundle.imgui = im; bundle.hello_imgui = hello
sys.modules["imgui_bundle"] = bundle
for m in ("requests",):
    try: __import__(m)
    except ImportError: sys.modules[m] = types.ModuleType(m)
import services.risan_features as rf
from services.championship import Championship
from services.remote_control import RemoteControl
from pathlib import Path
rf.SUMMARY_DIR = Path(tempfile.mkdtemp())
class Settings(dict):
    def set(self, k, v): self[k] = v
    def visual_preferences(self): return dict(manual_replay_seconds=10.0, incident_severity_filter=[True]*4, incident_status_filter=0, standings_category="All Classes", simple_mode=False)
car = C(slot_id=50, driver_name="A. Fuoco", car_class="Hypercar", position=1, position_in_class=1, display_car_number="50", car_number="50",
        is_player=True, pitting=False, laps_completed=3, best_lap_time=207, last_lap_time=208, time_behind_leader=0, laps_behind_leader=0,
        lap_distance=100, car_position=None, ve_available=True, ve_fraction=.5, pit_stop_count=0, team_name="T")
session = C(track_name="Spa", session="RACE", game_phase=8, race_completion_percent=100, remaining_time_formatted="FINISH",
            current_event_time=100, yellow_flag_state="", is_countdown=False, raining=0.0, ambient_temp=20, track_temp=30,
            average_path_wetness=0, lap_distance=7004, start_event_time=0, server_name="")
state = MagicMock()
state.configure_mock(session=session, standings=[car], focused=car, replay_active=False, replay_in_progress=False, dap_requested=True, cap_requested=False,
    camera_manual="Capó", cam_active_name="Capó", last_status="ok", session_time=100.0, candidates=[], focused_slot=50, rest_ok=True, ws_ok=True, sm_ok=True)
backend = MagicMock()
backend.settings = Settings(); backend.state = state; backend._mock = False
backend._incidents_lock = threading.Lock(); backend._incidents = []
backend.narrator_status.return_value = ("active", None)
backend.overlay_server.port = 8081
backend.replay_manager.is_replay_active.return_value = False
backend.pinned_car.get_pinned_info.return_value = None
vc = MagicMock(); vc.snapshot.return_value = dict(preferences=dict(mode="text", voice="", rate=0, volume=80, language="es"), voices=[], state="idle", error="")
backend.narrator_voice_controls.return_value = vc
backend.risan = rf.RisanFeatures(backend, championship=Championship(Path(tempfile.mkdtemp()) / "c.json"))
backend.remote_control = RemoteControl("CLAVEPRUEBA")
from ui import imgui_dashboard as D
D.ImGuiDashboard._refresh = lambda self: None
dash = D.ImGuiDashboard(backend)
panels = ["_panel_menus", "_panel_status_bar", "_panel_live", "_panel_risan", "_panel_stream_deck", "_draw_simple_mode",
          "_panel_narrator", "_panel_cameras", "_draw_credits"]
errors = []
for press in (False, True):
    MODE["press"] = press
    for p in panels:
        try:
            getattr(dash, p)()
        except Exception as e:
            import traceback; errors.append((p, press, traceback.format_exc(limit=3)))
for e in errors: print("ERROR", e[0], "pulsando" if e[1] else "", "\n", e[2])
backend.risan.tick(C(session=session, standings=[car], session_time=100, focused=car, replay_active=False))
print("llamadas imgui:", sum(calls.values()), "| acciones backend:", sorted({c[0] for c in backend.method_calls if not c[0].startswith(("settings","state","narrator_status","overlay_server","replay_manager","pinned_car","narrator_voice"))})[:25])
print("risan:", backend.risan.championship_status, "|", backend.risan.summary_status, "| podio:", backend.risan.show_podium)
assert not errors
assert calls.get("open_popup") and D.RISAN_CREDITS_SHORT, "creditos"
print("OK interfaz")
