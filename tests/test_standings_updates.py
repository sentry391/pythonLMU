"""Regression checks for the two race caches and the OBS timing tower."""
import json
import threading
import time
from unittest.mock import Mock, patch
from urllib.request import urlopen

from incidents.replay_manager import ReplayManager, ReplayIncidentEvent, ReplayState
from models.driver_standing import DriverStanding
from models.race_car import CarPosition
from models.session_info import SessionInfo
from services.overlay_server_service import OverlayServerService
from services.race_data_service import RaceDataService


def test_same_slot_refreshes_and_clears_player_and_coordinates_in_both_models():
    data = RaceDataService(Mock())

    def publish(pos, player, rank):
        row = DriverStanding(slot_id=0, driver_name="Ana", position=rank,
                             car_position=pos, is_player=player)
        data._update_standings_inplace([row])
        data._update_cars_inplace([row.to_race_car()])

    publish(CarPosition(x=1, y=2, z=3), False, 7)
    standing = data.get_latest_standings()[0]
    car = data.get_car_by_slot(0)
    for position, player, rank in [(CarPosition(x=4, y=5, z=6), True, 6), (None, False, 5)]:
        publish(position, player, rank)
        assert data.get_latest_standings()[0] is standing
        assert data.get_car_by_slot(0) is car
        for model in (standing, car):
            assert model.car_position == position
            assert model.is_player is player
            assert model.position == rank


def test_session_reports_only_confirmed_broadcast_states_without_polling_lmu():
    from main_imgui import BroadcastBackend

    backend = BroadcastBackend.__new__(BroadcastBackend)
    backend._incidents_lock = threading.Lock()
    backend._incidents = []
    backend._mock = False
    backend.race_data = race = Mock()
    race.get_latest_session_info.return_value = SessionInfo(session="Race", current_event_time=42)
    race.get_latest_standings.return_value = [DriverStanding(driver_name="Ana", position=1)]
    race.get_focused_car.return_value = None
    race.automatic_control_allowed.return_value = True
    backend.overlay_server = overlay = Mock()
    backend.replay_manager = replay = ReplayManager()
    replay._controller = Mock()

    def check(expected):
        overlay.update_session.reset_mock()
        backend.push_overlay_data()
        overlay.update_session.assert_called_once()
        data = overlay.update_session.call_args.args[0]
        assert data["broadcast_status"] == expected
        if race.get_latest_session_info.return_value:
            assert data["elapsed"] == 42
        replay._controller.get_replay_status.assert_not_called()

    check("waiting")
    replay._external_status = False
    replay._external_check_at = time.monotonic() + 1
    check("live")
    replay._state = ReplayState.ENTERING_REPLAY
    check("waiting")
    replay._state = ReplayState.PLAYING
    replay._last_status = True
    replay._last_status_observed = time.monotonic()
    for incident_id in (1, 0):
        replay._current_event = ReplayIncidentEvent(incident_id=incident_id)
        check("replay")
    replay._state = ReplayState.RETURNING_TO_LIVE
    check("waiting")
    replay._state = ReplayState.IDLE
    replay._external_status = True
    check("replay")
    replay._last_status_observed -= 6
    check("waiting")
    replay._external_status = False
    replay._last_status = False
    replay._external_check_at = time.monotonic() + 1
    check("live")
    race.automatic_control_allowed.return_value = False
    check("waiting")
    race.get_latest_session_info.return_value = None
    check("waiting")
    backend._mock = True
    check("demo")


def test_session_cache_expires_when_dashboard_stalls_and_recovers_on_same_frame():
    service = OverlayServerService(port=0)
    service.start()
    try:
        url = f"http://127.0.0.1:{service._server.server_port}/api/session"

        def status():
            with urlopen(url, timeout=3) as response:
                return json.load(response)["broadcast_status"]

        with patch("services.overlay_server_service.time", return_value=100) as clock:
            service.update_session({"broadcast_status": "live"})
            assert status() == "live"
            frame = {"broadcast_status": "replay"}
            service.update_session(frame)
            assert status() == "replay"
            clock.return_value += 4
            assert status() == "waiting"
            service.update_session(frame)
            assert status() == "replay"
    finally:
        service.stop()
