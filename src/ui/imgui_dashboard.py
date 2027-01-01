"""ImGui dashboard for LMU Broadcasting control.

Visual-Studio-like docking layout built with HelloImGui dockable windows.
"""

import os
import time
import functools

from loguru import logger
from imgui_bundle import imgui, hello_imgui
from core.camera_system import CAMERA_PRESETS
from incidents.models import Severity, IncidentType
from models.class_mapper import ClassMapper
from ui.manifest_welcome import ManifestWelcome, load_manifest


CATEGORY_TABS = ["All Classes", "Hypercar", "LMP2", "LMP3", "LMGT3", "GTE"]
CATEGORY_CLASSES = {
    "Hypercar": ["Hypercar"],
    "LMP2": ["LMP2", "LMP2_ELMS"],
    "LMP3": ["LMP3"],
    "LMGT3": ["GT3"],
    "GTE": ["GTE"],
}

STANDINGS_COLS = [
    ("Pos", 38), ("Cls", 60), ("#", 32), ("T", 22), ("A", 22),
    ("Driver", 130), ("Car", 130), ("Best", 80), ("Last", 80),
    ("Gap", 68), ("Int", 68), ("Laps", 38), ("Pts", 34), ("Spd", 48),
    ("Tyre", 72), ("VE", 48),
]

TYPE_LABELS = {
    IncidentType.ACCIDENT: "ACC", IncidentType.DNF: "DNF",
    IncidentType.DSQ: "DSQ", IncidentType.PENALTY: "PEN",
    IncidentType.PIT_STOP: "PIT", IncidentType.FLAG: "FLAG",
    IncidentType.MECHANICAL: "MECH", IncidentType.OFF_TRACK: "OFF",
    IncidentType.IMPACT: "IMP", IncidentType.SPIN: "SPIN",
    IncidentType.WHEEL_LOCK: "LOCK", IncidentType.LOSS_CONTROL: "LOSS",
    IncidentType.SLOW_CAR: "SLOW", IncidentType.YELLOW_FLAG: "FCY",
    IncidentType.MULTI_CAR: "MULTI", IncidentType.DAMAGE: "DAMG",
    IncidentType.STOPPED: "STOP", IncidentType.UNKNOWN: "?",
}

SEVERITY_LABELS = ["LIGHT", "MODERATE", "SEVERE", "CRITICAL"]
SEVERITY_COLORS = [
    (0.58, 0.62, 0.70, 1.0), (0.98, 0.72, 0.12, 1.0),
    (0.94, 0.34, 0.22, 1.0), (0.80, 0.30, 0.90, 1.0),
]

WEIGHT_UI_LABELS = [
    ("battle", "Battle"), ("overtake", "Overtake"), ("position", "Position"),
    ("pace", "Pace"), ("storyline", "Storyline"), ("cluster_bonus", "Cluster"),
    ("trending", "Trending"), ("proximity", "Proximity"),
    ("prediction", "Prediction"), ("closing_laps", "Closing Laps"),
    ("urgency", "Urgency"), ("fuel", "Fuel"),
    ("consistency", "Consistency"), ("volatility", "Volatility"),
]

KNOWN_CLASSES = ["Hypercar", "LMP2", "LMP3", "GT3", "GTE"]


def configure_dashboard_fps(runner_params):
    """Limit rendering independently of telemetry and director worker clocks."""
    idling = runner_params.fps_idling
    idling.enable_idling = True
    idling.fps_idle = 10.0
    # fps_max was added in newer HelloImGui versions. Older supported
    # bindings still benefit from idling without a hard active-frame cap.
    if hasattr(idling, "fps_max"):
        idling.fps_max = 30.0
        return True
    return False


class ImGuiDashboard:
    """Dear ImGui control dashboard for the broadcasting system."""

    MODES = [
        "Balanced", "Leader Only", "Max Action", "Whole Grid", "Custom", "Auto Session",
    ]

    _obs_copy_until = 0.0
    _obs_copy_label = ""

    def __init__(self, backend):
        self.b = backend
        self._last_refresh = 0.0
        self._overlay_frames = 0
        visual = self.b.settings.visual_preferences()
        self._manual_seconds = visual["manual_replay_seconds"]
        self._manual_driver_id = -1
        self._rp = None
        self._smoke_frames = 0
        self._category = visual["standings_category"]
        self._restore_category = True
        self._tyre_slot = 0
        self._sev_mask = visual["incident_severity_filter"]
        self._incident_filter = visual["incident_status_filter"]
        self._show_technical_contacts = False
        self._fav_clear_pressed = False
        self._manifest = ManifestWelcome(load_manifest())
        if not self._manifest.content:
            logger.warning('[ImGui] manifest.md unavailable; welcome skipped')

    # ------------------------------------------------------------------ run
    def run(self):
        rp = hello_imgui.RunnerParams()
        capped = configure_dashboard_fps(rp)
        logger.info('[ImGui] Render cap: {} (idle 10 FPS)', '30 FPS' if capped else 'binding lacks fps_max')
        rp.app_window_params.window_title = "LMU Broadcasting"
        rp.app_window_params.window_geometry.size = (1280, 840)
        rp.app_window_params.restore_previous_geometry = True

        rp.imgui_window_params.menu_app_title = "LMU Broadcasting"
        rp.imgui_window_params.show_status_bar = True
        rp.imgui_window_params.show_status_fps = True
        rp.imgui_window_params.show_menu_bar = True
        rp.imgui_window_params.show_menu_view = True
        rp.imgui_window_params.default_imgui_window_type = (
            hello_imgui.DefaultImGuiWindowType.provide_full_screen_dock_space
        )
        rp.imgui_window_params.enable_viewports = True

        rp.callbacks.setup_imgui_style = self._setup_style
        rp.callbacks.load_additional_fonts = self._load_fonts
        rp.callbacks.show_menus = self._panel_menus
        rp.callbacks.show_status = self._panel_status_bar
        rp.callbacks.post_render_dockable_windows = self._after_dockable_windows

        rp.docking_params = self._layout_params()
        rp.ini_folder_type = hello_imgui.IniFolderType.app_user_config_folder
        rp.ini_filename = ("LMU_Broadcasting/lmu_demo.ini" if self.b._mock
                           else "LMU_Broadcasting/lmu_broadcasting.ini")

        self._rp = rp
        hello_imgui.run(rp)
        self._rp = None
        logger.info("[ImGui] Dashboard closed")

    # ------------------------------------------------------------- refresh
    def _refresh(self):
        now = time.monotonic()
        if now - self._last_refresh >= 0.5:
            self._last_refresh = now
            self.b.prepare_state()
            self._overlay_frames += 1
        if self._overlay_frames >= 2:
            self._overlay_frames = 0
            try:
                self.b.push_overlay_data()
            except Exception as e:
                logger.warning(f"[ImGui] Overlay push error: {e}")

    # --------------------------------------------------------------- layout
    def _layout_params(self):
        params = hello_imgui.DockingParams()
        params.layout_name = "LMU_Broadcasting"

        def split(initial, new, direction, ratio):
            s = hello_imgui.DockingSplit()
            s.initial_dock = initial
            s.new_dock = new
            s.direction = direction
            s.ratio = ratio
            return s

        params.docking_splits = [
            split("MainDockSpace", "BottomSpace", imgui.Dir.down, 0.34),
            split("BottomSpace", "BottomLeftSpace", imgui.Dir.left, 0.5),
            split("MainDockSpace", "LeftSpace", imgui.Dir.left, 0.28),
            split("LeftSpace", "LeftBottomSpace", imgui.Dir.down, 0.55),
            split("LeftBottomSpace", "LeftLogSpace", imgui.Dir.down, 0.42),
            split("MainDockSpace", "RightSpace", imgui.Dir.right, 0.26),
            split("RightSpace", "RightMidSpace", imgui.Dir.down, 0.56),
            split("RightMidSpace", "RightOverlaySpace", imgui.Dir.down, 0.55),
            split("RightOverlaySpace", "RightBottomSpace", imgui.Dir.down, 0.5),
        ]

        def win(label, space, fn, flags=0):
            w = hello_imgui.DockableWindow()
            w.label = label
            w.dock_space_name = space
            w.gui_function = fn
            w.imgui_window_flags = flags
            return w

        params.dockable_windows = [
            win("En vivo", "MainDockSpace", lambda: self._panel_live()),
            win("Autopilotos", "RightSpace", lambda: self._panel_autopilots()),
            win("Camaras", "RightMidSpace", lambda: self._panel_cameras()),
            win("Overlay", "RightOverlaySpace", lambda: self._panel_overlay()),
            win("Feedback", "RightBottomSpace", lambda: self._panel_feedback()),
            win("Replay", "BottomLeftSpace", lambda: self._panel_replay()),
            win("Incidentes", "BottomSpace", lambda: self._panel_incidents()),
            win("Candidatos", "LeftSpace", lambda: self._panel_candidates()),
            win("Clasificacion", "LeftBottomSpace", lambda: self._panel_standings()),
            win("Registro", "LeftLogSpace", lambda: self._panel_log()),
        ]
        return params

    def _load_fonts(self):
        candidates = [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\SegoeUI.ttf",
            r"C:\Windows\Fonts\arial.ttf",
        ]
        for path in candidates:
            if os.path.exists(path):
                try:
                    font = hello_imgui.load_font_ttf(path, 16.5)
                    imgui.get_io().font_default = font
                    logger.info(f"[ImGui] Font loaded: {path}")
                    return
                except Exception as e:
                    logger.warning(f"[ImGui] Font load error: {e}")

    def _setup_style(self):
        style = imgui.get_style()

        style.window_rounding = 0.0
        style.child_rounding = 0.0
        style.frame_rounding = 0.0
        style.popup_rounding = 0.0
        style.grab_rounding = 0.0
        style.tab_rounding = 0.0
        style.window_border_size = 1.0
        style.frame_border_size = 1.0
        style.tab_border_size = 0.0
        style.item_spacing = (8, 6)
        style.item_inner_spacing = (6, 4)
        style.window_padding = (10, 8)
        style.frame_padding = (6, 4)

        def col(name, hex_rgb):
            r = int(hex_rgb[0:2], 16) / 255.0
            g = int(hex_rgb[2:4], 16) / 255.0
            b = int(hex_rgb[4:6], 16) / 255.0
            style.set_color_(name, (r, g, b, 1.0))

        col(imgui.Col_.window_bg, "1E1E1E")
        col(imgui.Col_.child_bg, "252526")
        col(imgui.Col_.popup_bg, "252526")
        col(imgui.Col_.border, "3F3F46")
        col(imgui.Col_.border_shadow, "1E1E1E")
        col(imgui.Col_.frame_bg, "333337")
        col(imgui.Col_.frame_bg_hovered, "3A3A3E")
        col(imgui.Col_.frame_bg_active, "3A3A3E")
        col(imgui.Col_.button, "37373E")
        col(imgui.Col_.button_hovered, "3E3E46")
        col(imgui.Col_.button_active, "494950")
        col(imgui.Col_.title_bg, "2D2D30")
        col(imgui.Col_.title_bg_active, "2D2D30")
        col(imgui.Col_.title_bg_collapsed, "2D2D30")
        col(imgui.Col_.menu_bar_bg, "2D2D30")
        col(imgui.Col_.header, "2D2D30")
        col(imgui.Col_.header_hovered, "3E3E42")
        col(imgui.Col_.header_active, "094771")
        col(imgui.Col_.separator, "3F3F46")
        col(imgui.Col_.separator_hovered, "007ACC")
        col(imgui.Col_.separator_active, "007ACC")
        col(imgui.Col_.tab, "2D2D30")
        col(imgui.Col_.tab_hovered, "38383E")
        col(imgui.Col_.tab_selected, "1E1E1E")
        col(imgui.Col_.tab_selected_overline, "007ACC")
        col(imgui.Col_.tab_dimmed, "2D2D30")
        col(imgui.Col_.tab_dimmed_selected, "222222")
        col(imgui.Col_.tab_dimmed_selected_overline, "007ACC")
        col(imgui.Col_.docking_preview, "276A8F")
        col(imgui.Col_.docking_empty_bg, "1E1E1E")
        col(imgui.Col_.text, "D4D4D4")
        col(imgui.Col_.text_disabled, "6A6A6A")
        col(imgui.Col_.text_selected_bg, "094771")
        col(imgui.Col_.check_mark, "007ACC")
        col(imgui.Col_.slider_grab, "3E3E42")
        col(imgui.Col_.slider_grab_active, "4A6E88")
        col(imgui.Col_.scrollbar_bg, "1E1E1E")
        col(imgui.Col_.scrollbar_grab, "424242")
        col(imgui.Col_.scrollbar_grab_hovered, "4E4E4E")
        col(imgui.Col_.scrollbar_grab_active, "4E4E4E")
        col(imgui.Col_.table_header_bg, "252526")
        col(imgui.Col_.table_border_light, "333337")
        col(imgui.Col_.table_border_strong, "44444A")
        col(imgui.Col_.table_row_bg, "1E1E1E")
        col(imgui.Col_.table_row_bg_alt, "252526")
        col(imgui.Col_.modal_window_dim_bg, "000000")

    # ---------------------------------------------------------------- menus
    def _panel_menus(self):
        if imgui.begin_menu("Archivo"):
            if imgui.menu_item("Abrir panel de control LMU", "", False)[0]:
                self.b.open_control_panel()
            if imgui.menu_item("Abrir Overlay Display", "", False)[0]:
                self.b.open_overlay_display()
            imgui.separator()
            if imgui.menu_item("Salir", "", False)[0] and self._rp is not None:
                self._rp.app_shall_exit = True
            imgui.end_menu()

        if imgui.begin_menu("Ayuda"):
            if imgui.menu_item("Manifiesto del proyecto", "", False, bool(self._manifest.content))[0]:
                self._manifest.open()
            if imgui.menu_item("Acerca de LMU Broadcasting", "", False)[0]:
                self.b.last_status = "LMU Broadcasting - GUI ImGui"
            imgui.end_menu()

    # ----------------------------------------------------------- status bar
    def _panel_status_bar(self):
        self._refresh()
        st = self.b.state
        self._pill(st.rest_ok, "REST")
        imgui.same_line()
        self._pill(st.ws_ok, "WS")
        imgui.same_line()
        self._pill(st.sm_ok, "SHM")
        imgui.same_line()
        imgui.separator_text("   ")
        if st.replay_active or st.replay_in_progress:
            imgui.text_colored((0.98, 0.55, 0.14, 1.0), "| REPETICION")
        else:
            imgui.text_colored((0.30, 0.95, 0.50, 1.0), "| DIRECTO")
        imgui.same_line()
        imgui.text_disabled("|   ")
        imgui.same_line()
        imgui.text_disabled(f"Cam: {st.cam_active_name}")
        imgui.same_line()
        imgui.text_disabled("|   ")
        imgui.same_line()
        if st.focused and st.focused.driver_name:
            imgui.text_colored((1.0, 0.85, 0.3, 1.0), st.focused.driver_name)
            imgui.same_line()
            imgui.text_disabled("#")
            imgui.same_line()
            imgui.text(str(st.focused.slot_id))
        imgui.same_line()
        imgui.text_disabled("|   ")
        imgui.same_line()
        imgui.text((st.last_status or "")[:100])

    def _pill(self, ok, label):
        color = (0.25, 0.91, 0.50, 1.0) if ok else (0.92, 0.30, 0.24, 1.0)
        imgui.text_colored(color, f"[{label}]")

    # --------------------------------------------------------------- panels
    def _panel_live(self):
        self._refresh()
        st = self.b.state
        session = st.session
        if not session:
            imgui.text_disabled("Sin datos de sesion - conectando a LMU REST...")
            return

        title = f"{session.track_name or session.server_name or 'LMU'}  |  {session.session or 'session'}"
        imgui.text_colored((0.35, 0.80, 1.0, 1.0), title)
        imgui.text_disabled(f"T+{self._fmt_time(session.current_event_time)}  |  {session.remaining_time_formatted}")

        flag_color = (0.30, 0.95, 0.50, 1.0)
        flag_text = "LIVE"
        if session.game_phase in (8, 11) or session.race_completion_percent >= 100:
            flag_text = "CHECKERED"
            flag_color = (1.0, 1.0, 1.0, 1.0)
        elif session.yellow_flag_state:
            flag_text = f"YELLOW: {session.yellow_flag_state}"
            flag_color = (0.98, 0.82, 0.12, 1.0)
        elif session.is_countdown:
            flag_text = "COUNTDOWN"
            flag_color = (0.6, 0.6, 0.6, 1.0)
        imgui.text_colored(flag_color, flag_text)

        imgui.separator()
        from services.narrator_bridge import weather_fields
        from narrador_lmu.weather_news import readings
        weather = readings(weather_fields(session))
        fields = [weather["rain"]] if "rain" in weather else []
        for key, label, unit in (("air", "Amb.", "°C"), ("track", "Asfalto", "°C"),
                                 ("wetness", "Humedad en pista", "%"), ("wind", "Viento", " km/h")):
            if key in weather:
                fields.append(f"{label} {weather[key]:.0f}{unit}")
        imgui.text_wrapped("  |  ".join(fields) or "Meteorología sin datos")

        on_track = pitting = total = 0
        for s in st.standings:
            total += 1
            if getattr(s, "pitting", False):
                pitting += 1
            elif getattr(s, "is_on_track", False):
                on_track += 1
        imgui.text_disabled(f"En pista: {on_track}  |  Boxes: {pitting}  |  Total: {total}")

        imgui.separator()
        focused = st.focused
        if focused:
            imgui.text_colored((1.0, 0.85, 0.3, 1.0), focused.driver_name)
            imgui.same_line()
            number = (getattr(focused, "display_car_number", None)
                      or getattr(focused, "dorsal", None)
                      or getattr(focused, "car_number", "") or "")
            imgui.text_disabled(f"#{number}")
            imgui.same_line()
            car_class = getattr(focused, "car_class", None)
            if car_class is not None and hasattr(car_class, "value"):
                car_class = car_class.value
            if not car_class:
                car_class = getattr(focused, "car_class_raw", "") or ""
            imgui.text_colored(self._hex_color(ClassMapper.get_color(car_class)), car_class)
            if getattr(focused, "pitting", False):
                imgui.same_line()
                imgui.text_colored((0.98, 0.72, 0.12, 1.0), "[PIT]")
            imgui.separator()
            imgui.text_disabled(
                f"P {focused.position}  |  Vuelta {getattr(focused, 'laps_completed', 0)}  |  "
                f"{getattr(focused, 'battle_indicator', '')}"
            )
        else:
            imgui.text_disabled("No hay coche enfocado")

        imgui.separator()
        if imgui.button("<- Prev"):
            self.b.focus_prev_driver()
        imgui.same_line()
        if imgui.button("Next ->"):
            self.b.focus_next_driver()

    def _panel_candidates(self):
        self._refresh()
        st = self.b.state
        if not st.candidates:
            imgui.text_disabled("Sin candidatos aun")
            return
        for i, c in enumerate(st.candidates[:5]):
            selected = c.slot_id == st.focused_slot
            label = f"{i + 1}. {c.driver_name}  P{c.position}  [{c.car_class}]  {c.score:.1f}"
            clicked, _ = imgui.selectable(label, selected)
            if clicked:
                self.b.focus_driver(c.slot_id)

    def _panel_standings(self):
        self._refresh()
        st = self.b.state
        preferred_set = set(st.preferred_cars or [])
        pinned_slot = st.pinned[0] if st.pinned else 0

        if imgui.begin_tab_bar("##catbar"):
            for tab in CATEGORY_TABS:
                flags = imgui.TabItemFlags_.set_selected if self._restore_category and tab == self._category else 0
                if imgui.begin_tab_item(tab, flags=flags)[0]:
                    if not self._restore_category and self._category != tab:
                        self._category = tab
                        self.b.set_visual_preference("standings_category", tab)
                    imgui.end_tab_item()
            imgui.end_tab_bar()
            self._restore_category = False

        standings = list(st.standings)
        cat_filter = CATEGORY_CLASSES.get(self._category)
        if cat_filter:
            standings = [s for s in standings if s.car_class in cat_filter]

        session_name = str(getattr(st.session, "session", "") or "").lower()
        from models.session_mode import classify_session
        timed_session = classify_session(session_name).timed
        timed_gaps = {}
        if timed_session:
            groups = {}
            for row in standings:
                groups.setdefault(row.car_class, []).append(row)
            for group in groups.values():
                valid = sorted((row for row in group if row.best_lap_time > 0),
                               key=lambda row: row.best_lap_time)
                if valid:
                    best = valid[0].best_lap_time
                    previous = best
                    for index, row in enumerate(valid):
                        timed_gaps[row.slot_id] = (
                            "Leader" if index == 0 else f"+{row.best_lap_time - best:.3f}",
                            "—" if index == 0 else f"+{row.best_lap_time - previous:.3f}",
                        )
                        previous = row.best_lap_time

        col_count = len(STANDINGS_COLS)
        flags = (
            imgui.TableFlags_.row_bg | imgui.TableFlags_.resizable
            | imgui.TableFlags_.sortable | imgui.TableFlags_.scroll_x
            | imgui.TableFlags_.hideable | imgui.TableFlags_.borders_outer_v
        )
        if not imgui.begin_table("##standings_v3", col_count, flags):
            return
        for label, w in STANDINGS_COLS:
            imgui.table_setup_column(label, imgui.TableColumnFlags_.width_fixed, w)
        imgui.table_setup_scroll_freeze(0, 1)
        imgui.table_headers_row()

        specs = imgui.table_get_sort_specs()
        sorted_by = []
        if specs is not None and getattr(specs, "specs_count", 0) > 0:
            for i in range(specs.specs_count):
                spec = specs.get_specs(i)
                sorted_by.append((spec.column_index, spec.sort_direction))

        if sorted_by:
            def _cmp(a, b):
                for col_idx, direction in sorted_by:
                    va = self._col_sort_val(a, col_idx)
                    vb = self._col_sort_val(b, col_idx)
                    if va == vb:
                        continue
                    is_num = isinstance(va, (int, float)) and isinstance(vb, (int, float))
                    if is_num:
                        cmp = -1 if va < vb else 1
                    else:
                        cmp = -1 if str(va).lower() < str(vb).lower() else 1
                    asc = (direction == imgui.SortDirection_.ascending)
                    return cmp if asc else -cmp
                return 0
            standings = sorted(standings, key=functools.cmp_to_key(_cmp))

        focused_slot = st.focused_slot
        for s in standings:
            imgui.table_next_row()
            battle = not timed_session and s.battle_indicator == "BATTLE"
            if s.slot_id == focused_slot:
                imgui.table_set_bg_color(imgui.TableBgTarget_.row_bg0, imgui.get_color_u32((0.10, 0.16, 0.32, 1.0)))
            elif battle:
                imgui.table_set_bg_color(imgui.TableBgTarget_.row_bg0, imgui.get_color_u32((0.36, 0.20, 0.10, 1.0)))

            imgui.table_set_column_index(0)
            imgui.text(str(s.position))

            imgui.table_set_column_index(1)
            imgui.text_colored(self._hex_color(s.class_color), s.car_class)

            imgui.table_set_column_index(2)
            imgui.text(s.display_car_number)

            imgui.table_set_column_index(3)
            is_pref = s.slot_id in preferred_set
            imgui.push_id(f"t{s.slot_id}")
            if is_pref:
                imgui.push_style_color(imgui.Col_.button, imgui.get_color_u32((0.95, 0.75, 0.10, 1.0)))
                imgui.push_style_color(imgui.Col_.button_hovered, imgui.get_color_u32((1.0, 0.85, 0.20, 1.0)))
                imgui.push_style_color(imgui.Col_.button_active, imgui.get_color_u32((1.0, 0.95, 0.30, 1.0)))
            if imgui.small_button("*" if is_pref else "##t"):
                self.b.toggle_preferred(s.slot_id)
            if is_pref:
                imgui.pop_style_color(3)
            imgui.pop_id()

            imgui.table_set_column_index(4)
            is_anc = pinned_slot == s.slot_id
            imgui.push_id(f"a{s.slot_id}")
            if is_anc:
                imgui.push_style_color(imgui.Col_.button, imgui.get_color_u32((0.18, 0.58, 0.78, 1.0)))
                imgui.push_style_color(imgui.Col_.button_hovered, imgui.get_color_u32((0.22, 0.68, 0.88, 1.0)))
                imgui.push_style_color(imgui.Col_.button_active, imgui.get_color_u32((0.26, 0.78, 0.98, 1.0)))
            if imgui.small_button("A" if is_anc else "##a"):
                self.b.toggle_anchor_slot(s.slot_id)
            if is_anc:
                imgui.pop_style_color(3)
            imgui.pop_id()

            imgui.table_set_column_index(5)
            name = f"{s.driver_name}"
            if s.pitting:
                name = f"{name} [PIT]"
            clicked, _ = imgui.selectable(name, s.slot_id == focused_slot, imgui.SelectableFlags_.allow_double_click)
            if clicked or (imgui.is_item_hovered() and imgui.is_mouse_double_clicked(0)):
                self.b.focus_driver(s.slot_id)

            imgui.table_set_column_index(6)
            imgui.text(getattr(s, "vehicle_name", "") or "")

            imgui.table_set_column_index(7)
            imgui.text(s.best_lap_time_formatted)

            imgui.table_set_column_index(8)
            imgui.text(s.last_lap_time_formatted)

            imgui.table_set_column_index(9)
            imgui.text(timed_gaps.get(s.slot_id, ("—", "—"))[0] if timed_session else s.time_behind_leader_formatted)

            imgui.table_set_column_index(10)
            gap_color = (0.98, 0.40, 0.20, 1.0) if battle else (0.55, 0.60, 0.68, 1.0)
            imgui.text_colored(gap_color, timed_gaps.get(s.slot_id, ("—", "—"))[1] if timed_session else s.time_behind_next_formatted)

            imgui.table_set_column_index(11)
            imgui.text(str(s.laps_completed))

            imgui.table_set_column_index(12)
            imgui.text(str(getattr(s, "pit_stop_count", 0)))

            imgui.table_set_column_index(13)
            imgui.text(f"{s.speed:.0f}")

            imgui.table_set_column_index(14)
            t_f = getattr(s, "tire_compound_name_front", "") or ""
            t_r = getattr(s, "tire_compound_name_rear", "") or ""
            tyre_label = (f"F:{t_f or '—'} R:{t_r or '—'}" if t_f or t_r
                          else getattr(s, "actual_tyre_compound", "") or "—")
            imgui.push_id(f"y{s.slot_id}")
            if imgui.small_button(tyre_label):
                self._tyre_slot = s.slot_id if self._tyre_slot != s.slot_id else 0
            imgui.pop_id()

            imgui.table_set_column_index(15)
            if getattr(s, "ve_available", False):
                imgui.text(f"{s.ve_fraction * 100:.0f}%")
            else:
                imgui.text_disabled("—")

        imgui.end_table()

        if self._tyre_slot != 0:
            ty_s = None
            for ss in st.standings:
                if ss.slot_id == self._tyre_slot:
                    ty_s = ss
                    break
            if ty_s:
                if imgui.begin_child("##tyre_detail", (0, 60), True):
                    imgui.text(f"Neumaticos: #{ty_s.display_car_number} {ty_s.driver_name}")
                    imgui.text(f"Front: {ty_s.tire_compound_name_front or '?'}  |  Rear: {ty_s.tire_compound_name_rear or '?'}")
                    if hasattr(ty_s, "tire_temp_front"):
                        imgui.text(f"Temp F: {ty_s.tire_temp_front:.1f}C  |  R: {ty_s.tire_temp_rear:.1f}C")
                    imgui.end_child()

    def _panel_autopilots(self):
        self._refresh()
        st = self.b.state

        both_active = st.dap_requested and st.cap_requested
        current_mode = st.autopilot_stats.get("mode", "AutoSession")
        replay = st.replay_active
        if replay:
            imgui.text_wrapped("Repetición en curso. El director se recupera al volver al directo.")
            imgui.begin_disabled()
        if self._state_button("Detener director automático" if both_active else "Activar director automático", both_active):
            self.b.toggle_director()
        if replay:
            imgui.end_disabled()
        if not st.control_ready:
            imgui.text_wrapped("Esperando datos válidos de LMU. Si estás en el menú, pulsa OBSERVAR.")
        imgui.text_disabled("Pilotos: " + ("Activo" if st.dap_active else "Detenido") +
                            " | Cámaras: " + ("Activo" if st.cap_active else "Detenido"))
        imgui.text_wrapped(f"En foco: #{st.dap_current_slot} {st.dap_current_name}" if st.dap_current_name else "En foco: -")
        if current_mode == "AutoSession":
            imgui.text_wrapped("Estrategia: " + st.autopilot_stats.get("effective_profile", "Esperando datos"))
        else:
            imgui.text_wrapped("Modo manual: " + current_mode)
            if imgui.button("Usar Auto Session"):
                self.b.set_mode(self.MODES.index("Auto Session"))
        imgui.separator()
        if imgui.collapsing_header("Configuración avanzada"):
            self._director_advanced(st, current_mode)
        if imgui.collapsing_header("Recopilación y aprendizaje experimental"):
            self._director_learning(st)
        if imgui.collapsing_header("Diagnóstico editorial"):
            self._director_editorial(st)

        from models.session_mode import classify_session
        if classify_session(st.session).timed:
            imgui.separator()
            imgui.text("Mejoras confirmadas")
            for event in reversed(st.timed_lap_events[-5:]):
                labels = []
                if event.first_time:
                    labels.append("Primer tiempo")
                elif event.personal_best:
                    labels.append("Mejora personal")
                if event.class_best:
                    labels.append("Mejor categoría")
                if event.mode == "qualifying" and event.previous_rank is not None and event.current_rank < event.previous_rank:
                    labels.append(f"P{event.previous_rank} -> P{event.current_rank}")
                mins, secs = divmod(event.lap_time, 60)
                imgui.text(f"{event.car_class} | {event.driver_name} | {int(mins)}:{secs:06.3f}")
                imgui.text_disabled(" / ".join(labels))

    def _director_advanced(self, st, current_mode):
        if st.replay_active:
            imgui.begin_disabled()
        if self._state_button("Driver Autopilot: ON" if st.dap_requested else "Driver Autopilot: OFF", st.dap_requested):
            self.b.toggle_dap()
        if self._state_button("Camera Autopilot: ON" if st.cap_requested else "Camera Autopilot: OFF", st.cap_requested):
            self.b.toggle_cap()
        if st.replay_active:
            imgui.end_disabled()
        imgui.text("Modo de realización")
        current_idx = 0
        for i, m in enumerate(self.MODES):
            if m.replace(" ", "") == current_mode.replace(" ", ""):
                current_idx = i
                break
        if imgui.begin_combo("##mode", self.MODES[current_idx]):
            for i, mode_name in enumerate(self.MODES):
                if imgui.selectable(f"{mode_name}##mode{i}", current_idx == i)[0]:
                    self.b.set_mode(i)
            imgui.end_combo()
        if current_mode == "AutoSession":
            imgui.text_wrapped("Perfil activo: " + st.autopilot_stats.get("effective_profile", "Esperando datos"))
            imgui.text_wrapped("Se adapta a la sesión. La selección de pilotos no utiliza ML/LSTM en este modo.")

        imgui.separator()
        changed, v = imgui.slider_float("Intervalo piloto (s)", st.autopilot_interval, 2.0, 60.0, "%.1f")
        if changed:
            self.b.set_driver_interval(v)
        changed, v = imgui.slider_float("Intervalo camara (s)", st.camera_interval, 2.0, 30.0, "%.1f")
        if changed:
            self.b.set_camera_interval(v)
        changed, v = imgui.slider_float("Cooldown camara (s)", st.camera_min_cooldown, 5.0, 30.0, "%.1f")
        if changed:
            self.b.set_camera_min_cooldown(v)

        if current_mode == "Custom" and imgui.collapsing_header("Pesos personalizados", imgui.TreeNodeFlags_.default_open):
            custom_w = st.custom_weights or {}
            for key, label in WEIGHT_UI_LABELS:
                val = custom_w.get(key, 0.0)
                changed, v = imgui.slider_float(f"{label}##w_{key}", val, 0.0, 10.0, "%.1f")
                if changed:
                    self.b.set_custom_weight(key, v)

        if imgui.collapsing_header("Clases habilitadas"):
            enabled = set(st.enabled_classes or [])
            for cls in KNOWN_CLASSES:
                on = cls in enabled
                changed, new_on = imgui.checkbox(cls, on)
                if changed:
                    self.b.set_class_filter(cls, new_on)

        if imgui.collapsing_header("Favoritos", imgui.TreeNodeFlags_.default_open):
            pref = st.preferred_cars or []
            if not pref:
                imgui.text_disabled("Ninguno seleccionado (doble clic en # T)")
            else:
                for slot in pref:
                    label = f"Slot {slot}"
                    for cand in st.candidates:
                        if cand.slot_id == slot:
                            label = f"#{cand.driver_name}"
                            break
                    imgui.push_id(f"fav{slot}")
                    imgui.text(f"  {label}")
                    imgui.same_line()
                    if imgui.small_button("X"):
                        self.b.toggle_preferred(slot)
                    imgui.pop_id()
            if imgui.small_button("Limpiar favoritos"):
                self.b.clear_preferred()

        imgui.separator()
        stats = st.autopilot_stats or {}
        imgui.text_disabled(f"Fase: {stats.get('phase', '?')}")
        imgui.text_disabled(f"Batallas: {stats.get('battles', 0)}  |  Intensas: {stats.get('intense', 0)}")
        imgui.text_disabled(f"Adelantamientos: {stats.get('overtakes', 0)}")

        adj = stats.get("class_adjustments", {})
        if adj:
            if imgui.collapsing_header("Ajustes por clase"):
                for cls, val in adj.items():
                    if isinstance(val, dict):
                        v = val.get("adjustment", val.get("score", 0))
                    else:
                        v = val
                    imgui.text_disabled(f"  {cls}: {v:.2f}")

        imgui.separator()
        if current_mode == "AutoSession":
            imgui.text_wrapped("ML, LSTM y enfoque aleatorio: ajustes conservados para modos manuales. Auto Session no los usa para decidir.")
            imgui.begin_disabled()
        changed, val = imgui.checkbox("ML Learning", st.ml_enabled)
        if changed:
            self.b.toggle_ml()
        changed, val = imgui.checkbox("Random focus", st.random_mode)
        if changed:
            self.b.toggle_random()
        reason = getattr(st, "lstm_unavailable_reason", "")
        if reason and not st.lstm_enabled:
            imgui.begin_disabled()
            imgui.checkbox("LSTM", False)
            imgui.end_disabled()
            imgui.text_disabled(reason)
        else:
            changed, val = imgui.checkbox("LSTM", st.lstm_enabled)
            if changed:
                self.b.toggle_lstm()
        if current_mode == "AutoSession":
            imgui.end_disabled()

    def _director_learning(self, st):
        imgui.text("Aprendizaje en observación: no controla las cámaras.")
        changed, val = imgui.checkbox("Recopilar datos de sesión", st.training_requested)
        if changed:
            self.b.set_training_recording(val)
        imgui.text_disabled(f"Muestras de esta ejecución: {st.training_samples}")
        imgui.text_disabled("Practice / Qualifying / Race; no DEMO ni repeticiones")
        if st.training_requested and not st.training_recording:
            imgui.text_disabled("Recopilación solicitada; esperando datos en directo.")
        if not st.training_requested:
            imgui.begin_disabled()
        changed, val = imgui.checkbox("Aprendizaje adaptativo (observación)", st.adaptive_requested)
        if not st.training_requested:
            imgui.end_disabled()
        elif changed:
            self.b.set_adaptive_learning(val)
        adaptive = st.adaptive_stats
        status = adaptive.get("status", "disabled")
        labels = {"disabled": "Desactivado", "starting": "Iniciando", "observing": "Observando",
                  "unavailable": "No disponible", "stopped": "Detenido",
                  "overloaded": "Detenido por protección de CPU"}
        imgui.text_disabled(f"Adaptativo: {labels.get(status, status)}")
        if adaptive.get("reason"):
            imgui.text_wrapped(str(adaptive["reason"]))
        if adaptive.get("report_error"):
            imgui.text_wrapped("Informe no guardado: " + str(adaptive["report_error"]))
        imgui.text_disabled("Informes locales: reports/adaptive/")
        if status == "observing":
            imgui.text_disabled(f"Modo: {adaptive.get('mode') or '-'} | Etiquetas: {adaptive.get('matured', 0)} | Actualizaciones: {adaptive.get('updates', 0)}")
            imgui.text_disabled(f"Eventos perdidos en cola: {adaptive.get('queue_dropped', 0)}")
            cpu = adaptive.get("cpu_percent_one_core")
            imgui.text_disabled("CPU del proceso adaptativo: " +
                                (f"{cpu:.1f}% de un núcleo lógico" if cpu is not None else "midiendo"))
            imgui.text_disabled(f"Predicciones pendientes: {adaptive.get('pending', 0)} | Descartadas: {adaptive.get('discarded', 0)}")
            if adaptive.get("mode"):
                imgui.text_disabled(f"Calentamiento: {min(adaptive.get('matured', 0), adaptive.get('warmup', 100))}/{adaptive.get('warmup', 100)}")
            head_names = {"position_change": "Cambio de posición (normalizado)",
                          "pitted": "Entrada a boxes", "personal_best": "Mejor tiempo personal",
                          "first_time": "Primer tiempo", "class_best": "Mejor tiempo de clase",
                          "grid_gain": "Mejora en parrilla"}
            for head, metrics in adaptive.get("heads", {}).items():
                n = metrics.get("evaluated", 0)
                positives = metrics.get("positive")
                count = f"n={n}" + (f", positivos={positives}" if positives is not None else "")
                imgui.text_disabled(f"{head_names.get(head, head)} ({count})")
                mse, baseline = metrics.get("mse"), metrics.get("baseline_mse")
                if mse is not None and baseline is not None:
                    imgui.text_disabled(f"  ECM modelo: {mse:.4f} | referencia: {baseline:.4f}")
                skill = metrics.get("skill")
                if skill is not None:
                    imgui.text_disabled(f"  Reducción de error: {skill:+.1%} (orientativa)")
                elif metrics.get("sufficient_examples"):
                    imgui.text_disabled("  Referencia sin error apreciable; comparación relativa no disponible")
                else:
                    imgui.text_disabled("  Muestras insuficientes para comparar")
            ranking = adaptive.get("shadow_ranking", {})
            imgui.text_disabled("Comparación de ranking (sin cambios de cámara)")
            imgui.text_disabled(f"Comparadas: {ranking.get('compared', 0)} | Alternativas: {ranking.get('changed', 0)}")
            imgui.text_disabled(f"Pares resueltos: {ranking.get('paired', 0)} | Mejores: {ranking.get('better', 0)} | Peores: {ranking.get('worse', 0)} | Iguales: {ranking.get('tied', 0)}")
        if st.adaptive_enabled:
            changed, val = imgui.checkbox("Evaluar autorización híbrida (sin control)", st.hybrid_review_requested)
            if changed:
                self.b.set_hybrid_review(val)
            review = st.hybrid_review
            imgui.text_disabled("Híbrido: " + ("Candidato a revisión supervisada" if review.get("state") == "review_ready" else "Bloqueado"))
            descriptions = {"session": "Sin sesión coincidente", "stale": "Estado desactualizado",
                            "cpu": "CPU no verificada o >=60% de un núcleo", "queue": "Pérdida de eventos",
                            "prediction": "Evidencia predictiva insuficiente", "ranking": "Alternativas resueltas insuficientes o sin ventaja",
                            "manual_review_disabled": "Evaluación no solicitada", "not_live": "Fuera de directo elegible",
                            "incident": "Incidente activo", "pinned": "Piloto fijado",
                            "competing_model": "Otro modo ML/LSTM activo", "protected_shot": "Plano protegido o no verificado",
                            "minimum_focus": "Duración de enfoque insuficiente o no verificada", "diagnostic_error": "Error de diagnóstico"}
            for reason in review.get("reasons", ()):
                imgui.text_disabled("  " + descriptions.get(reason, reason))
        imgui.text_disabled("Experimental: no controla las cámaras")

    def _director_editorial(self, st):
        editorial = st.editorial_stats
        seconds = editorial.get("observed_seconds", 0)
        imgui.text_disabled(f"Tiempo observado: {seconds:.0f} s")
        mean = editorial.get("mean_completed_focus_seconds")
        imgui.text_disabled(f"Cambios de piloto: {editorial.get('focus_changes', 0)} | Cortos (<5 s): {editorial.get('short_focus_changes', 0)}")
        imgui.text_disabled("Plano de piloto medio: " + (f"{mean:.1f} s" if mean is not None else "-"))
        imgui.text_disabled(f"Cambios de estado de cámara: {editorial.get('camera_state_changes', 0)}")
        for category, available in sorted(editorial.get("class_available_seconds", {}).items()):
            focused = editorial.get("class_seconds", {}).get(category, 0)
            imgui.text_disabled(f"{category}: {focused:.0f} s en foco / {available:.0f} s disponible")
        for key, title in (("close_battle", "Luchas cercanas"), ("approaching_battle", "Luchas aproximándose")):
            total = editorial.get(key + "_seconds", 0)
            covered = editorial.get(key + "_focused_seconds", 0)
            imgui.text_disabled(f"{title}: {covered:.0f}/{total:.0f} s en foco" if total else f"{title}: sin muestras")
        imgui.text_disabled("Informes locales: reports/editorial/")
        imgui.text_disabled(f"Informes descartados en cola: {editorial.get('report_dropped', 0)}")
        if editorial.get("report_error"):
            imgui.text_wrapped("Informe editorial no guardado: " + editorial["report_error"])
        imgui.text_wrapped("Estadísticas calculadas a partir de la telemetría y las órdenes del realizador automático. No se analiza el vídeo.")

    def _panel_cameras(self):
        self._refresh()
        st = self.b.state
        changed, val = imgui.checkbox("Auto", st.camera_manual is None)
        if changed and val:
            self.b.set_camera_auto()
        imgui.separator()
        imgui.text("Presets")
        for cam_id, name in CAMERA_PRESETS:
            if imgui.button(name, (-1, 0)):
                self.b.focus_camera(cam_id, 1)
        imgui.separator()
        imgui.text("Status")
        if st.camera_manual is not None:
            imgui.text_wrapped(f"Manual: {st.camera_manual}. Pulsa Auto para liberar la cámara.")
        else:
            imgui.text(f"Camera: {st.cam_active_name}")
        imgui.separator()
        imgui.text("Broadcast Overlay")
        if imgui.button("Panel de Control"):
            self.b.open_control_panel()
        imgui.same_line()
        if imgui.button("Vista Overlays"):
            self.b.open_overlays()

    def _panel_overlay(self):
        self._refresh()
        self._panel_narrator()

    def _panel_narrator(self):
        imgui.text_colored((0.35, 0.80, 1.0, 1.0), "NarradorLMU")
        status, error = self.b.narrator_status()
        labels = {"active": "Activo", "inactive": "Desactivado",
                  "starting": "Iniciando...", "stopping": "Deteniendo...",
                  "error": "Error"}
        imgui.text("Estado: " + labels.get(status, status))
        if status in ("starting", "stopping"):
            imgui.text_disabled("Transicion en curso")
        elif status == "active":
            if imgui.button("Desactivar narrador"):
                self.b.set_narrator_enabled(False)
        elif status == "error":
            if imgui.button("Restablecer narrador"):
                self.b.set_narrator_enabled(False)
        else:
            if imgui.button("Activar narrador"):
                self.b.set_narrator_enabled(True)
        if error:
            imgui.text_wrapped(error)
        if status == "active":
            imgui.text("Config: http://127.0.0.1:8765/")
            if imgui.button("Abrir configuración del narrador"):
                self.b.open_narrator_config()
        self._narrator_obs_source()
        if imgui.button("Copiar URL de meteorología"):
            url = "http://127.0.0.1:8765/weather"
            try:
                imgui.set_clipboard_text(url)
                copied = imgui.get_clipboard_text() == url
            except Exception:
                copied = False
            self._weather_feedback = "URL copiada · OBS 720 × 100" if copied else url
            self._weather_until = time.monotonic() + 3
        if time.monotonic() < getattr(self, "_weather_until", 0):
            imgui.text_wrapped(self._weather_feedback)
        diagnostics = self.b.narrator_diagnostics_status()
        if diagnostics['error']:
            imgui.text_wrapped("Error de escritura: " + diagnostics['error'])
        elif not diagnostics['active']:
            imgui.text_disabled("Registros: narrador inactivo")
        elif diagnostics['saved'] is None:
            imgui.text_disabled("Registros: esperando primera escritura")
        else:
            from datetime import datetime
            saved = datetime.fromtimestamp(diagnostics['saved']).strftime('%H:%M:%S')
            imgui.text(f"Registros guardados: {diagnostics['count']}/400")
            imgui.text("Última escritura: " + saved)
        if imgui.button("Abrir registros del narrador"):
            self.b.open_narrator_logs()

        if imgui.collapsing_header("Configuración de voz (experimental)"):
            self._panel_narrator_voice()

    def _narrator_obs_source(self):
        # The source URL is useful for setup even when the narrator is off.
        url = "http://127.0.0.1:8765/overlay"
        address = "OBS: " + url
        action = "Copiar URL de OBS"
        style = imgui.get_style()
        width = imgui.calc_text_size(action).x + 2 * style.frame_padding.x
        inline = (imgui.calc_text_size(address).x + style.item_spacing.x + width
                  <= imgui.get_content_region_avail().x)
        if inline:
            imgui.align_text_to_frame_padding()
        imgui.text_wrapped(address)
        if inline:
            imgui.same_line()
        label = self._obs_copy_label if time.monotonic() < self._obs_copy_until else action
        if imgui.button(label + "###copy_narrator_obs", (width, 0)):
            try:
                imgui.set_clipboard_text(url)
                copied = imgui.get_clipboard_text() == url
            except Exception:
                # Clipboard access can fail when another application holds it.
                copied = False
            self._obs_copy_label = "URL copiada" if copied else "Error al copiar"
            self._obs_copy_until = time.monotonic() + 2.5

    def _piper_catalog(self, controls, snapshot):
        if not snapshot.get("catalog") or not imgui.collapsing_header("Descargar voces de Piper"):
            return
        if not snapshot["catalog_ready"]:
            controls.scan_catalog()
            return
        imgui.text_wrapped("Español de España. SHARVARD incluye voz masculina y femenina.")
        selected = getattr(self, "_piper_selection", set())
        self._piper_selection = selected
        total = 0
        models = []
        for model, label, mb, installed in snapshot["catalog"]:
            if installed:
                selected.discard(model)
                imgui.text_wrapped(f"{label} · Instalado")
                continue
            changed, checked = imgui.checkbox(f"{label} (~{mb} MB)", model in selected)
            if changed:
                if checked:
                    selected.add(model)
                else:
                    selected.discard(model)
            if model in selected:
                total += mb
                models.append(model)
        if models:
            imgui.text_wrapped(f"Modelos seleccionados: ~{total} MB. Se instalará Piper si falta.")
            if imgui.button("Descargar selección"):
                controls.download(models)

    def _narrator_audio_source(self, controls, snapshot):
        outputs = {"local": "Audio de aplicación", "obs": "Navegador OBS"}
        output = snapshot["preferences"].get("output", "local")
        if imgui.begin_combo("Salida##narrator_audio", outputs[output]):
            for key, label in outputs.items():
                if imgui.selectable(label, output == key)[0] and controls.configure(output=key):
                    output = key
            imgui.end_combo()
        if output == "local":
            imgui.text_wrapped("En OBS, añade Captura de audio de aplicación y elige «LMU Broadcasting».")
            return
        url = "http://127.0.0.1:8765/audio"
        imgui.text_wrapped(url)
        if imgui.button("Copiar URL de audio"):
            try:
                imgui.set_clipboard_text(url)
                copied = imgui.get_clipboard_text() == url
            except Exception:
                copied = False
            self._audio_copy_status = "URL copiada" if copied else "Copia la URL manualmente"
            self._audio_copy_until = time.monotonic() + 2.5
        if time.monotonic() < getattr(self, "_audio_copy_until", 0):
            imgui.text_wrapped(self._audio_copy_status)
        if snapshot.get("obs_connected"):
            imgui.text_wrapped("Fuente de audio conectada. La voz solo se envía al navegador.")
        else:
            imgui.text_wrapped("Sin conexión. Activa el narrador y añade una fuente de navegador "
                               "en OBS con «Controlar audio vía OBS».")

    def _panel_narrator_voice(self):
        controls = self.b.narrator_voice_controls()
        snapshot = controls.snapshot()
        prefs = snapshot["preferences"]
        busy = snapshot["state"] != "idle"
        modes = {"text": "Solo texto", "voice": "Solo voz", "both": "Texto y voz"}
        if not busy:
            if imgui.begin_combo("Modo##narrator_output", modes[prefs["mode"]]):
                for mode, label in modes.items():
                    if imgui.selectable(label, prefs["mode"] == mode)[0]:
                        controls.configure(mode=mode)
                imgui.end_combo()
            self._narrator_audio_source(controls, snapshot)
            if prefs["voice"].startswith("Piper: "):
                imgui.text_wrapped("Piper neuronal local. En directo, Windows sirve de respaldo.")
            else:
                imgui.text_disabled("Voz de Windows")
            if imgui.button("Detectar voces instaladas"):
                controls.discover()
            options = [("", "Windows en español (automático)"),
                       ("Piper: auto", "Piper en español (automático)")]
            options += [(v["name"], v.get("label") or f'{v["name"]} ({v["culture"]})')
                        for v in snapshot["voices"]]
            selected = next((label for name, label in options if name == prefs["voice"]),
                            prefs["voice"])
            # Keep long Windows voice names readable even in a narrow dock.
            style = imgui.get_style()
            available = imgui.get_content_region_avail().x
            label_width = imgui.calc_text_size("Voz").x + style.item_inner_spacing.x
            width = max(1.0, min(available - label_width, 440.0))
            preview_space = width - imgui.get_frame_height() - 2 * style.frame_padding.x
            if imgui.calc_text_size(selected).x > preview_space:
                imgui.text_wrapped(selected)
                selected = "Cambiar voz"
            imgui.set_next_item_width(width)
            if imgui.begin_combo("Voz##narrator_voice", selected):
                for name, label in options:
                    if imgui.selectable(label, prefs["voice"] == name)[0]:
                        controls.configure(voice=name)
                imgui.end_combo()
            # Discrete controls avoid rewriting the preferences every frame.
            imgui.text(f'Volumen: {prefs["volume"]}%')
            if imgui.small_button("-5##voice_volume"):
                controls.configure(volume=prefs["volume"]-5)
            imgui.same_line()
            if imgui.small_button("+5##voice_volume"):
                controls.configure(volume=prefs["volume"]+5)
            imgui.text(f'Velocidad: {prefs["rate"]:+d}')
            if imgui.small_button("-1##voice_rate"):
                controls.configure(rate=prefs["rate"]-1)
            imgui.same_line()
            if imgui.small_button("+1##voice_rate"):
                controls.configure(rate=prefs["rate"]+1)
            if prefs["mode"] == "text":
                if imgui.button("Escuchar voz de prueba"):
                    controls.preview()
                self._piper_catalog(controls, snapshot)
            else:
                imgui.text_wrapped("Para probar o descargar voces, selecciona «Solo texto».")
        elif snapshot["state"] == "downloading":
            imgui.text_wrapped(snapshot.get("message") or "Preparando la descarga...")
            if imgui.button("Cancelar descarga"):
                controls.cancel()
        elif snapshot["state"] == "discovering":
            imgui.text_disabled("Buscando voces...")
        else:
            imgui.text_disabled("Reproduciendo prueba...")
            if imgui.button("Detener prueba"):
                controls.cancel()
        if not busy and snapshot.get("message"):
            imgui.text_wrapped(snapshot["message"])
        if snapshot["error"]:
            imgui.text_wrapped(snapshot["error"])


    def _panel_feedback(self):
        self._refresh()
        st = self.b.state
        if st.focused:
            imgui.text(f"Focused: {st.focused.driver_name} (#{st.focused.slot_id})")
        elif st.focused_driver:
            imgui.text(f"Focused: {st.focused_driver}")
        else:
            imgui.text_disabled("No hay foco activo")

        if self._state_button("GOOD", True):
            self.b.feedback(1.0)
        imgui.same_line()
        if self._state_button("BAD", False):
            self.b.feedback(-1.0)
        imgui.same_line()
        if imgui.button("Next best"):
            self.b.switch_to_next_best()
        if imgui.button("Reset ML"):
            self.b.reset_learning()

    def _panel_replay(self):
        self._refresh()
        st = self.b.state
        cfg = self.b.replay_manager.get_config()

        changed, val = imgui.checkbox("Auto Replay", cfg.auto_replay_enabled)
        if changed:
            self.b.set_auto_replay(val)

        changed, val = imgui.checkbox("Autofocus accidentes", st.accidents_enabled)
        if changed:
            self.b.set_accident_autofocus(val)

        l_ = cfg.show_accident_light
        m_ = cfg.show_accident_medium
        s_ = cfg.show_accident_strong
        vs_ = cfg.show_accident_very_strong
        imgui.text("Accidents:")
        imgui.same_line()
        changed1, l_ = imgui.checkbox("LEVE", l_)
        imgui.same_line()
        changed2, m_ = imgui.checkbox("MEDIO", m_)
        imgui.same_line()
        changed3, s_ = imgui.checkbox("FUERTE", s_)
        imgui.same_line()
        changed4, vs_ = imgui.checkbox("MUY FUERTE", vs_)
        if changed1 or changed2 or changed3 or changed4:
            self.b.set_replay_severity(l_, m_, s_, vs_)

        imgui.separator()
        imgui.text(f"State: {st.replay_state_name}")
        remaining = max(st.replay_cooldown_remaining, 0.0)
        total = max(st.replay_cooldown_seconds, 0.01)
        frac = (remaining / total) if total > 0.0 else 0.0
        imgui.text(f"Cooldown: {remaining:.1f} / {total:.1f}")
        imgui.progress_bar(frac, (0, 0))

        if imgui.collapsing_header("Settings", imgui.TreeNodeFlags_.default_open):
            changed, v = imgui.slider_float("Cooldown (s)", cfg.cooldown_seconds, 2.0, 30.0, "%.1f")
            if changed:
                self.b.set_replay_cooldown(v)
            changed, v = imgui.slider_float("Delay (s)", cfg.delay_seconds, 0.0, 10.0, "%.1f")
            if changed:
                self.b.set_replay_delay(v)
            changed, v = imgui.checkbox("Adaptive automatic replay timing", cfg.adaptive_timing)
            if changed:
                self.b.set_replay_adaptive_timing(v)
            if cfg.adaptive_timing:
                imgui.text("Fixed duration/offset below apply to manual replays")
            changed, v = imgui.slider_float("Duration (s)", cfg.duration_seconds, 3.0, 30.0, "%.1f")
            if changed:
                self.b.set_replay_duration(v)
            changed, v = imgui.slider_float("Offset (s)", cfg.offset_seconds, 0.0, 60.0, "%.1f")
            if changed:
                self.b.set_replay_offset(v)
            changed, v = imgui.slider_int("Max Queue", cfg.max_queue_size, 1, 20)
            if changed:
                self.b.set_replay_max_queue(v)
            depth_min = cfg.max_replay_depth / 60.0
            changed, v = imgui.slider_float("Max Replay Depth (min)", depth_min, 1.0, 180.0, "%.0f")
            if changed:
                self.b.set_replay_max_depth(v)

        if imgui.collapsing_header("Replay Queue", imgui.TreeNodeFlags_.default_open):
            imgui.text(f"{len(st.replay_queue)} event(s) queued")
            imgui.same_line()
            if imgui.button("Vaciar cola"):
                self.b.clear_replay_queue()
            for ev in st.replay_queue:
                imgui.bullet_text(f"#{ev.driver_id} t={ev.game_time:.1f} {ev.driver_name}")

        imgui.separator()
        imgui.text("Manual Replay")
        changed, self._manual_seconds = imgui.slider_float(
            "Go back (s)", self._manual_seconds, 1.0, 60.0, "%.1f")
        if changed:
            self.b.set_visual_preference("manual_replay_seconds", self._manual_seconds)
        changed, self._manual_driver_id = imgui.input_int(
            "Driver ID (optional)", self._manual_driver_id)
        if imgui.button("Trigger Replay"):
            self.b.trigger_manual_replay(self._manual_seconds, self._manual_driver_id)
        imgui.same_line()
        if self.b.replay_manager.has_last_manual_replay():
            if imgui.button("Repeat"):
                self.b.repeat_last_replay()
            imgui.same_line()
        if imgui.button("Abort"):
            self.b.abort_replay()

    def _panel_incidents(self):
        self._refresh()
        st = self.b.state
        if imgui.button("Clear incidents"):
            self.b.clear_incidents()

        imgui.separator()
        imgui.text("Filtro severidad")
        for i, label in enumerate(SEVERITY_LABELS):
            if i > 0:
                imgui.same_line()
            changed, new_val = imgui.checkbox(f"{label}##sev{i}", self._sev_mask[i])
            if changed:
                self._sev_mask[i] = new_val
                self.b.set_visual_preference("incident_severity_filter", list(self._sev_mask))

        imgui.same_line()
        imgui.text("  ")
        imgui.same_line()
        status_labels = ["Todos", "Recientes activos", "Recientes 30s"]
        if imgui.begin_combo("##status_filter", status_labels[self._incident_filter]):
            for idx, sl in enumerate(status_labels):
                if imgui.selectable(f"{sl}##sf{idx}", self._incident_filter == idx)[0]:
                    self._incident_filter = idx
                    self.b.set_visual_preference("incident_status_filter", idx)
            imgui.end_combo()

        if not st.incidents:
            imgui.text_disabled("No hay incidentes")
            if not st.accidents_enabled:
                imgui.text_disabled("Autofocus accidentes OFF (autopiloto no saltara al coche)")
            elif not st.sm_ok:
                imgui.text_disabled("Shared memory desconectada: sin telemetria")
            else:
                imgui.text_disabled("Esperando contactos o telemetria de sesion en fase verde")
            return

        from incidents.incident_fusion import editorial_candidate, native_review_candidate
        hidden = sum(not editorial_candidate(inc) for inc in st.incidents)
        changed, show = imgui.checkbox("Mostrar evidencias LMU relevantes", self._show_technical_contacts)
        if changed:
            self._show_technical_contacts = show
        if not self._show_technical_contacts:
            imgui.text_disabled(f"Registros auxiliares ocultos: {hidden}")
        session_time = st.session_time
        filtered = []
        for inc in reversed(st.incidents):
            if not editorial_candidate(inc) and not (self._show_technical_contacts and native_review_candidate(inc)):
                continue
            sev = int(getattr(inc, "severity", 0) or 0)
            if not getattr(inc, "native_unverified", False) and (not (0 <= sev < 4) or not self._sev_mask[sev]):
                continue
            from incidents.incident_fusion import display_active
            if self._incident_filter == 1 and not display_active(inc, session_time):
                continue
            if self._incident_filter == 2 and getattr(inc, "native_unverified", False):
                continue  # Native clock is not yet validated.
            if self._incident_filter == 2 and (session_time - float(getattr(inc, "game_time", 0) or 0)) > 30.0:
                continue
            filtered.append(inc)

        if not filtered:
            imgui.text_disabled("No hay incidentes relevantes para este filtro")
            return
        flags = imgui.TableFlags_.row_bg | imgui.TableFlags_.borders_outer_v | imgui.TableFlags_.resizable
        if not imgui.begin_table("##inc_table", 7, flags):
            return
        imgui.table_setup_column("Time", imgui.TableColumnFlags_.width_fixed, 78)
        imgui.table_setup_column("Type", imgui.TableColumnFlags_.width_fixed, 105)
        imgui.table_setup_column("#", imgui.TableColumnFlags_.width_fixed, 35)
        imgui.table_setup_column("Driver", imgui.TableColumnFlags_.width_fixed, 145)
        imgui.table_setup_column("Description", imgui.TableColumnFlags_.width_stretch)
        imgui.table_setup_column("Status", imgui.TableColumnFlags_.width_fixed, 65)
        imgui.table_setup_column("", imgui.TableColumnFlags_.width_fixed, 80)
        imgui.table_headers_row()

        for idx, inc in enumerate(filtered):
            imgui.table_next_row()
            slot = getattr(inc, "driver_id", None)
            car = self.b.race_data.get_car_by_slot(slot) if type(slot) is int and slot >= 0 else None
            driver = self.b.driver_name_for(inc)
            number = getattr(car, "display_car_number", str(slot)) if car else str(slot if slot is not None else "-")

            sev = int(getattr(inc, "severity", 0) or 0)
            sev_color = SEVERITY_COLORS[sev] if 0 <= sev < 4 else (1, 1, 1, 1)

            inc_type = getattr(inc, "type", None)
            if inc_type is None:
                inc_type = IncidentType.UNKNOWN
            type_label = TYPE_LABELS.get(inc_type, "?")

            imgui.table_set_column_index(0)
            imgui.text(self._fmt_time(float(getattr(inc, "game_time", 0) or 0)))
            imgui.table_set_column_index(1)
            if getattr(inc, "native_unverified", False):
                imgui.text_disabled("LMU CONTACT")
            else:
                imgui.text_colored(sev_color, type_label)
            imgui.table_set_column_index(2)
            imgui.text(str(number))
            imgui.table_set_column_index(3)
            if len(getattr(inc, "participants", ())) > 1:
                imgui.text_wrapped(" / ".join(c.name for c in inc.participants))
            else:
                imgui.text(driver)
            imgui.table_set_column_index(4)
            desc = getattr(inc, "description", "") or ""
            if getattr(inc, "native_promoted", False):
                desc = "[REST+damage] " + desc
            elif getattr(inc, "native_confirmed", False):
                desc = "[REST+SHM] " + desc
            if inc.native_unverified and inc.native_evaluation == "speed_loss_with_spin":
                desc += " [Speed loss + spin; candidate only]"
            imgui.text_wrapped(desc)
            imgui.table_set_column_index(5)
            active = display_active(inc, session_time)
            status_color = (0.30, 0.95, 0.50, 1.0) if active else (0.55, 0.60, 0.68, 1.0)
            imgui.text_colored(status_color, "Recent" if active else "Recorded")
            imgui.table_set_column_index(6)
            imgui.push_id(f"rep{idx}")
            if getattr(inc, "native_unverified", False):
                from incidents.incident_fusion import contact_evaluation_label
                imgui.text_wrapped(contact_evaluation_label(inc))
                if native_review_candidate(inc) and inc.driver_id >= 0 and imgui.small_button("REVIEW"):
                    self.b.replay_incident(inc)
            elif imgui.small_button("REPLAY"):
                self.b.replay_incident(inc)
            imgui.pop_id()

        imgui.end_table()

    def _panel_log(self):
        self._refresh()
        st = self.b.state
        imgui.text_colored((0.55, 0.60, 0.68, 1.0), st.last_status or "-")
        if st.last_impact_text:
            imgui.text_disabled(st.last_impact_text)
        imgui.separator()
        imgui.text_disabled(f"FPS: {imgui.get_io().framerate:.0f}")
        imgui.text_disabled(
            f"API REST: {'OK' if st.rest_ok else 'DOWN'}  |  WS: {'OK' if st.ws_ok else 'DOWN'}  |  "
            f"SHM: {'OK' if st.sm_ok else 'DOWN'}"
        )
        imgui.separator()
        if st.pinned:
            pin = st.pinned
            imgui.text_disabled(f"Pin: #{pin[0]} {pin[1]}")
        imgui.text_disabled(
            f"Replay: {'ON' if st.replay_active else 'OFF'}  |  "
            f"{st.replay_state_name}  |  Cooldown: {st.replay_cooldown_remaining:.0f}s"
        )

    # ---------------------------------------------------------- post-render
    def _after_dockable_windows(self):
        if os.environ.get("LMU_IMGUI_SMOKE") == "1":
            self._smoke_frames += 1
            if self._smoke_frames >= 30 and self._rp is not None:
                self._rp.app_shall_exit = True
        else:
            self._draw_manifest_welcome()

    def _draw_manifest_welcome(self):
        welcome = self._manifest
        if not welcome.active:
            return
        title = "Manifiesto del Proyecto##startup_manifest"
        if welcome.pending:
            imgui.open_popup(title)
            welcome.pending = False
        viewport = imgui.get_main_viewport()
        imgui.set_next_window_pos(
            (viewport.pos.x + viewport.size.x / 2,
             viewport.pos.y + viewport.size.y / 2),
            imgui.Cond_.appearing, (0.5, 0.5))
        imgui.set_next_window_size(
            (min(980.0, viewport.size.x * 0.92),
             min(790.0, viewport.size.y * 0.92)), imgui.Cond_.appearing)
        visible, _ = imgui.begin_popup_modal(title, None, imgui.WindowFlags_.no_saved_settings)
        if not visible:
            return
        try:
            now = time.monotonic()
            welcome.displayed(now)
            imgui.text_colored((0.35, 0.80, 1.0, 1.0), "PythonLMU  |  Bienvenido")
            imgui.text_disabled("Ñ4D2  ·  Geriatric Ñ  ·  Kalendas  ·  IBER")
            imgui.separator()
            child_visible = imgui.begin_child("##manifest_text", (0, -72), True)
            try:
                if child_visible:
                    for line in welcome.content.splitlines():
                        if line.startswith("#"):
                            imgui.text_colored((0.35, 0.80, 1.0, 1.0), line.lstrip("# ").strip())
                        elif line.startswith("**") and line.endswith("**"):
                            imgui.text_colored((1.0, 0.85, 0.3, 1.0), line[2:-2])
                        elif line:
                            imgui.text_wrapped(line)
                        else:
                            imgui.spacing()
                    if (imgui.get_scroll_y() > 0 or
                            (imgui.is_window_hovered() and imgui.get_io().mouse_wheel != 0)):
                        welcome.keep_reading()
            finally:
                imgui.end_child()
            remaining = welcome.remaining(now)
            if remaining is None:
                imgui.text_disabled("Lectura sin límite de tiempo")
            else:
                imgui.text_disabled(f"Continuará automáticamente en {remaining} s. Desplázate para seguir leyendo.")
            if imgui.button("Continuar al programa"):
                welcome.close()
                imgui.close_current_popup()
            elif remaining is not None:
                imgui.same_line()
                if imgui.button("Seguir leyendo"):
                    welcome.keep_reading()
                elif welcome.expired(now):
                    welcome.close()
                    imgui.close_current_popup()
        finally:
            imgui.end_popup()

    # ------------------------------------------------------------ helpers
    def _col_sort_val(self, s, col):
        if col == 0:
            return int(getattr(s, "position", 0) or 0)
        if col == 1:
            return str(getattr(s, "car_class", "") or "")
        if col == 2:
            return str(getattr(s, "display_car_number", "") or "")
        if col == 5:
            return str(getattr(s, "driver_name", "") or "").lower()
        if col == 6:
            return str(getattr(s, "vehicle_name", "") or "").lower()
        if col == 7:
            return float(getattr(s, "best_lap_time", 0) or 0)
        if col == 8:
            return float(getattr(s, "last_lap_time", 0) or 0)
        if col == 9:
            return float(getattr(s, "time_behind_leader", 0) or 0)
        if col == 10:
            return float(getattr(s, "time_behind_next", 0) or 0)
        if col == 11:
            return int(getattr(s, "laps_completed", 0) or 0)
        if col == 12:
            return int(getattr(s, "pit_stop_count", 0) or 0)
        if col == 13:
            return float(getattr(s, "speed", 0) or 0)
        if col == 15:
            return s.ve_fraction if getattr(s, "ve_available", False) else -1.0
        return ""

    @staticmethod
    def _fmt_time(t):
        if not t or t <= 0:
            return "0:00"
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = int(t % 60)
        if h > 0:
            return f"{h}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

    @staticmethod
    def _hex_color(hex_str):
        h = (hex_str or "").lstrip("#")
        if h.lower() == "1a1a1a":
            h = "f0a3a3"  # readable Hypercar label on dark dashboard
        if len(h) != 6:
            return (0.55, 0.60, 0.68, 1.0)
        try:
            return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)) + (1.0,)
        except ValueError:
            return (0.55, 0.60, 0.68, 1.0)

    @staticmethod
    def _status_color(status):
        s = (status or "").lower()
        if "dnf" in s or "dq" in s or s.startswith("acc"):
            return (0.92, 0.30, 0.24, 1.0)
        if "pit" in s:
            return (0.98, 0.72, 0.12, 1.0)
        return (0.35, 0.85, 0.55, 1.0)

    def _state_button(self, label, active):
        if active:
            imgui.push_style_color(imgui.Col_.button, imgui.get_color_u32((0.12, 0.42, 0.28, 1.0)))
            imgui.push_style_color(imgui.Col_.button_hovered, imgui.get_color_u32((0.16, 0.54, 0.36, 1.0)))
            imgui.push_style_color(imgui.Col_.button_active, imgui.get_color_u32((0.20, 0.66, 0.44, 1.0)))
        else:
            imgui.push_style_color(imgui.Col_.button, imgui.get_color_u32((0.30, 0.18, 0.18, 1.0)))
            imgui.push_style_color(imgui.Col_.button_hovered, imgui.get_color_u32((0.42, 0.24, 0.24, 1.0)))
            imgui.push_style_color(imgui.Col_.button_active, imgui.get_color_u32((0.54, 0.30, 0.30, 1.0)))
        try:
            clicked = imgui.button(label, (0, 0))
        finally:
            imgui.pop_style_color(3)
        return clicked
