"""Mock LMU REST client - returns synthetic demo data without needing LMU.

Mirrors LmuClient's public API so the dashboard, autopilots and replay flow
work unchanged when running with --mock (no LMU installed).
"""
from loguru import logger

from services.lmu_client import LmuClient
from models.session_info import SessionInfo
from models.driver_standing import DriverStanding


_MOCK_SESSION = {
    "session": "Race",
    "track_name": "Sebring International Raceway",
    "game_phase": 5,
    "current_event_time": 3660.0,
    "time_remaining_in_game_phase": 10800.0,
    "end_event_time": 14460.0,
    "track_temp": 28.0,
    "ambient_temp": 22.0,
    "number_of_vehicles": 6,
    "number_of_players": 1,
    "max_players": 60,
    "yellow_flag_state": "",
    "server_name": "LMU Demo Server",
    "lap_distance": 6.019,
}

_MOCK_CARS = [
    dict(slot_id=1, driver_name="Diego Silva",  car_class="Hypercar", team_name="Team Picante",    car_number="1",  position=1, laps=42, best=94.2, last=95.0, speed=283.0, gap_leader=0.0,  gap_next=12.3, tire="Slick F", status="running"),
    dict(slot_id=7, driver_name="Martin Weber", car_class="Hypercar", team_name="Nordkraft Racing", car_number="7", position=2, laps=42, best=94.8, last=95.4, speed=279.0, gap_leader=12.3, gap_next=33.4, tire="Slick F", status="running"),
    dict(slot_id=5, driver_name="Alex Costa",   car_class="Hypercar", team_name="Lusitania Motorsport", car_number="5", position=3, laps=41, best=95.6, last=96.1, speed=272.0, gap_leader=45.7, gap_next=-1.0, tire="Slick M", status="running", pitting=True),
    dict(slot_id=88, driver_name="Tomas Roca",  car_class="GT3",     team_name="Roca Motorsport",  car_number="88", position=4, laps=41, best=100.1, last=100.7, speed=254.0, gap_leader=70.2, gap_next=6.9, tire="Medium",  status="running"),
    dict(slot_id=24, driver_name="Niklas Berg", car_class="GT3",     team_name="Scandinavian Racing", car_number="24", position=5, laps=41, best=100.6, last=101.2, speed=251.0, gap_leader=77.1, gap_next=4.2, tire="Medium",  status="running"),
    dict(slot_id=31, driver_name="Sara Vidal",  car_class="GT3",     team_name="Iberica GT Team",  car_number="31", position=6, laps=41, best=101.0, last=101.8, speed=249.0, gap_leader=81.3, gap_next=0.0, tire="Soft",    status="running"),
]


class MockLmuClient(LmuClient):
    """Drop-in client replacement serving canned data without HTTP."""

    def __init__(self, base_url: str = "http://localhost:6397"):
        super().__init__(base_url=base_url)
        self._replay = False

    def connect(self):
        logger.info("[MockClient] Connected (demo mode, no LMU needed)")
        return True

    def disconnect(self):
        return True

    def get_session_info(self) -> SessionInfo:
        return SessionInfo(
            session=_MOCK_SESSION["session"],
            track_name=_MOCK_SESSION["track_name"],
            game_phase=_MOCK_SESSION["game_phase"],
            current_event_time=_MOCK_SESSION["current_event_time"],
            time_remaining_in_game_phase=_MOCK_SESSION["time_remaining_in_game_phase"],
            end_event_time=_MOCK_SESSION["end_event_time"],
            track_temp=_MOCK_SESSION["track_temp"],
            ambient_temp=_MOCK_SESSION["ambient_temp"],
            number_of_vehicles=_MOCK_SESSION["number_of_vehicles"],
            number_of_players=_MOCK_SESSION["number_of_players"],
            max_players=_MOCK_SESSION["max_players"],
            yellow_flag_state=_MOCK_SESSION["yellow_flag_state"],
            server_name=_MOCK_SESSION["server_name"],
            lap_distance=_MOCK_SESSION["lap_distance"],
            race_completion={"timeCompletion": 0.25},
        )

    def get_standings(self):
        standings = []
        for car in _MOCK_CARS:
            standings.append(DriverStanding(
                slot_id=car["slot_id"],
                driver_name=car["driver_name"],
                car_class=car["car_class"],
                position=car["position"],
                laps_completed=car["laps"],
                last_lap_time=car["last"],
                best_lap_time=car["best"],
                lap_delta=car["last"] - car["best"],
                pitting=car.get("pitting", False),
                vehicle_name=car["driver_name"],
                vehicle_filename=f"car{car['car_number']}.veh",
                car_number=str(car["car_number"]),
                team_name=car["team_name"],
                full_team_name=car["team_name"],
                time_behind_leader=car["gap_leader"],
                time_behind_next=car["gap_next"],
                speed=car["speed"],
                tire_compound_name_front=car["tire"],
                tire_compound_name_rear="Hard",
                actual_tyre_compound=car["tire"],
                driver_status=car["status"],
                finish_status="" if car["status"] == "running" else car["status"],
                fuel_fraction=0.65,
            ))

        groups = {}
        for s in standings:
            groups.setdefault(s.car_class, []).append(s)
        for cls, cls_standings in groups.items():
            for i, s in enumerate(sorted(cls_standings, key=lambda x: x.position), 1):
                s.position_in_class = i
        return standings

    def get_current_focused(self):
        return self._last_focused_slot_id or 1

    def focus_driver(self, slot_id: int) -> bool:
        self._last_focused_slot_id = int(slot_id)
        return True

    def is_in_watch_mode(self) -> bool:
        return True

    def change_camera(self, camera_type, slot_id: int = 1, cycle: bool = False) -> bool:
        return True

    def get_focused_car_id(self) -> int:
        return self._last_focused_slot_id or 1

    def toggle_replay_active(self) -> bool:
        self._replay = not self._replay
        return True

    def get_replay_status(self):
        return self.is_replay_active()

    def is_replay_active(self) -> bool:
        return self._replay

    def set_replay_time(self, seconds: float) -> bool:
        return True

    def toggle_overlay(self, overlay_name: str, visible: bool = True) -> bool:
        return True

    def set_overlay_visibility(self, overlay_name: str, visible: bool) -> bool:
        return True

    def toggle_session_overlay(self, visible: bool = True) -> bool:
        return True

    def toggle_standings_tower(self, visible: bool = True) -> bool:
        return True

    def toggle_driver_info(self, visible: bool = True) -> bool:
        return True

    def toggle_onboard_box(self, visible: bool = True) -> bool:
        return True

    def toggle_onboard_hud(self, visible: bool = True) -> bool:
        return True

    def toggle_battle_box(self, visible: bool = True) -> bool:
        return True

    def toggle_starting_order(self, visible: bool = True) -> bool:
        return True

    def toggle_session_results(self, visible: bool = True) -> bool:
        return True

    def toggle_midrace_results(self, visible: bool = True) -> bool:
        return True

    def toggle_code_80(self, enabled: bool = True) -> bool:
        return True

    def toggle_safety_car(self, enabled: bool = True) -> bool:
        return True

    def refresh_overlays_page(self) -> bool:
        return True

    def hide_ingame_panels(self, hide: bool = True) -> bool:
        return True

    def set_car_class_filter(self, car_class: str, visible: bool = True) -> bool:
        return True

    def set_starting_order(self) -> bool:
        return True

    def get_broadcast_settings(self):
        return {}