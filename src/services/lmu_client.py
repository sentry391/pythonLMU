"""LMU REST API Client - matches C# LMUBroadcasting API"""
import requests
import time
import threading
from urllib.parse import quote
from typing import Optional, List, Dict, Any
from loguru import logger

from models.race_car import CarVelocity, CarPosition, AttackMode
from models.driver_standing import DriverStanding
from models.session_info import SessionInfo
from models.driver_identity import clean_driver_name


class LmuClient:
    """Client for interacting with LMU REST API"""
    
    def __init__(self, base_url: str = "http://localhost:6397"):
        self.base_url = base_url.rstrip('/')
        self._session = requests.Session()
        self._session.headers.update({"Accept": "application/json"})
        self._last_focused_slot_id: Optional[int] = None
        self._timeout = 5
        self._poll_warning_lock = threading.Lock()
        self._poll_warnings = {}
        
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()
    
    def connect(self):
        """Initialize the HTTP session"""
        logger.info(f"[LMUClient] Connected to {self.base_url}")
    
    def disconnect(self):
        """Close the HTTP session"""
        if self._session:
            self._session.close()
            logger.info("[LMUClient] Disconnected")
    
    @property
    def last_focused_slot_id(self) -> Optional[int]:
        return self._last_focused_slot_id
    
    def _warn_poll_failure(self, endpoint, error):
        """Keep transition logs readable while retaining a count of failures."""
        now = time.monotonic()
        with self._poll_warning_lock:
            last, suppressed = self._poll_warnings.get(endpoint, (None, 0))
            if last is not None and now - last < 10:
                self._poll_warnings[endpoint] = (last, suppressed + 1)
                return
            self._poll_warnings[endpoint] = (now, 0)
        logger.warning(f"[LMUClient] {endpoint}: {error} (repeated failures suppressed: {suppressed})")

    def _poll_recovered(self, endpoint):
        with self._poll_warning_lock:
            previous = self._poll_warnings.pop(endpoint, None)
        if previous is not None:
            logger.info(f"[LMUClient] {endpoint} recovered (additional failures: {previous[1]})")

    # Risan Apps - modo piloto: mientras conduces, el programa no manda ninguna
    # orden a LMU (camaras, coche enfocado, repeticiones, paneles). Solo lee datos.
    # Unica excepcion: salir de una repeticion que ya estuviera en marcha.
    commands_blocked = False

    def _http(self, operation, url, *args, **kwargs):
        """Measure existing requests, without retrying or changing responses."""
        from services.rest_metrics import rest_metrics
        method = operation
        if operation == "request":
            # The generic requests path passes the HTTP verb before the URL.
            method, url, args = url, args[0], args[1:]
        if LmuClient.commands_blocked and str(method).lower() not in ("get", "head", "options"):
            leaving_replay = (str(url).rstrip("/").endswith("/rest/replay/toggleactive")
                              and self.get_replay_status() is True)
            if not leaving_replay:
                raise RuntimeError("Modo piloto: ordenes a LMU bloqueadas")
        started = time.monotonic()
        response = None
        try:
            if operation == "request":
                response = self._session.request(method, url, *args, **kwargs)
            else:
                response = getattr(self._session, operation)(url, *args, **kwargs)
            return response
        finally:
            try:
                rest_metrics.record(method, url, time.monotonic()-started, response)
            except Exception:
                # Diagnostics are never allowed to affect a simulator command.
                pass

    def get_native_incidents(self):
        """Return the unfiltered native contact list, or None on failure."""
        try:
            response = self._http("get", 
                f"{self.base_url}/rest/watch/getIncidentsList/0", timeout=2,
                allow_redirects=False)
            if response.status_code == 200:
                payload = response.json()
                if isinstance(payload, list):
                    return payload
        except Exception as exc:
            logger.debug(f"[LMUClient] Native incidents unavailable: {exc}")
        return None

    def get_session_info(self) -> Optional[SessionInfo]:
        """Get current session information"""
        try:
            resp = self._http("get", f"{self.base_url}/rest/watch/sessioninfo", timeout=self._timeout)
            if resp.status_code == 200:
                data = resp.json()
                session = SessionInfo(
                    session=data.get("session", ""),
                    current_event_time=data.get("currentEventTime", 0),
                    end_event_time=data.get("endEventTime", 0),
                    game_phase=data.get("gamePhase", 0),
                    ambient_temp=data.get("ambientTemp", 0),
                    track_temp=data.get("trackTemp", 0),
                    raining=data.get("raining", 0),
                    narrator_conditions={k: data[k] for k in ("raining", "averagePathWetness",
                                                           "minPathWetness", "maxPathWetness",
                                                           "ambientTemp", "trackTemp")
                                         if k in data},
                    number_of_vehicles=data.get("numberOfVehicles", 0),
                    time_remaining_in_game_phase=data.get("timeRemainingInGamePhase", 0),
                    track_name=data.get("trackName", ""),
                    game_mode=data.get("gameMode", ""),
                    max_time=data.get("maxTime", 0),
                    start_event_time=data.get("startEventTime", 0),
                    race_completion=data.get("raceCompletion", {}),
                    yellow_flag_state=data.get("yellowFlagState", ""),
                    number_of_players=data.get("numberOfPlayers", 0),
                    max_players=data.get("maxPlayers", 0),
                    lap_distance=data.get("lapDistance", 0),
                    raining_intensity=data.get("raining", 0),
                    average_path_wetness=data.get("averagePathWetness", 0),
                    max_path_wetness=data.get("maxPathWetness", 0),
                    min_path_wetness=data.get("minPathWetness", 0),
                    wind_speed=data.get("windSpeed", {}),
                    in_realtime=data.get("inRealtime", False),
                    password_protected=data.get("passwordProtected", False),
                    server_name=data.get("serverName", ""),
                    server_port=data.get("serverPort", 0),
                    player_name=data.get("playerName", ""),
                    player_file_name=data.get("playerFileName", "")
                )
                self._poll_recovered("sessioninfo")
                return session
            self._warn_poll_failure("sessioninfo", f"HTTP {resp.status_code}")
        except Exception as e:
            self._warn_poll_failure("sessioninfo", e)
        return None
    
    def get_standings(self) -> List[DriverStanding]:
        """Get current race standings"""
        try:
            resp = self._http("get", f"{self.base_url}/rest/watch/standings", timeout=self._timeout)
            if resp.status_code == 200:
                data = resp.json()
                standings = []
                for entry in data:
                    if not isinstance(entry, dict):
                        continue
                    slot = entry.get("slotId", entry.get("slotID"))
                    if type(slot) is not int or slot < 0:
                        continue
                    # Parse carVelocity if present
                    car_velocity = None
                    if entry.get("carVelocity"):
                        cv = entry["carVelocity"]
                        car_velocity = CarVelocity(
                            x=cv.get("x", 0),
                            y=cv.get("y", 0),
                            z=cv.get("z", 0),
                            velocity=cv.get("velocity", 0)
                        )
                    
                    # Parse carPosition if present
                    car_position = None
                    if entry.get("carPosition"):
                        cp = entry["carPosition"]
                        car_position = CarPosition(
                            x=cp.get("x", 0),
                            y=cp.get("y", 0),
                            z=cp.get("z", 0)
                        )
                    
                    # Parse attackMode if present
                    attack_mode = None
                    if entry.get("attackMode"):
                        am = entry["attackMode"]
                        attack_mode = AttackMode(
                            total_count=am.get("totalCount", 0),
                            remaining_count=am.get("remainingCount", 0),
                            time_remaining=am.get("timeRemaining", 0)
                        )
                    
                    car_class_str = self._normalize_class(entry.get("carClass", ""))
                    
                    def valid_numeric(key, maximum):
                        value = entry.get(key)
                        return (isinstance(value, (int, float)) and not isinstance(value, bool)
                                and 0 <= value <= maximum)

                    fuel_ok = valid_numeric("fuelFraction", 1.0)
                    battery_ok = valid_numeric("batteryPercent", 100.0)
                    standing = DriverStanding(
                        slot_id=slot,
                        driver_name=clean_driver_name(entry.get("driverName", "")),
                        car_class=car_class_str,
                        position=entry.get("position", 0),
                        laps_completed=entry.get("lapsCompleted", 0),
                        last_lap_time=entry.get("lastLapTime", 0),
                        best_lap_time=entry.get("bestLapTime", 0),
                        lap_distance=entry.get("lapDistance", 0),
                        sector=entry.get("sector", ""),
                        pitting=entry.get("pitting", False),
                        penalties=entry.get("penalties", 0),
                        vehicle_name=entry.get("vehicleName", ""),
                        vehicle_filename=entry.get("vehicleFilename", ""),
                        fuel_fraction=entry["fuelFraction"] if fuel_ok else 0.0,
                        fuel_available=fuel_ok,
                        battery_available=battery_ok,
                        tire_compound_name_front=entry.get("tireCompoundNameFront") or "",
                        tire_compound_name_rear=entry.get("tireCompoundNameRear") or "",
                        # Nuevos campos
                        steam_id=entry.get("steamID", 0),
                        car_number=entry.get("carNumber", ""),
                        has_focus=entry.get("hasFocus", False),
                        in_control=entry.get("inControl", 0),
                        pit_status=entry.get("pitState", ""),
                        in_garage_stall=entry.get("inGarageStall", False),
                        laps_behind_next=entry.get("lapsBehindNext", 0),
                        laps_behind_leader=entry.get("lapsBehindLeader", 0),
                        time_behind_leader=entry.get("timeBehindLeader", 0.0),
                        time_behind_next=entry.get("timeBehindNext", 0.0),
                        speed=entry.get("carVelocity", {}).get("velocity", 0) * 3.6 if entry.get("carVelocity") else 0.0,
                        lap_start_et=entry.get("lapStartET", 0),
                        estimated_lap_time=entry.get("estimatedLapTime", 0),
                        pit_group=entry.get("pitGroup", ""),
                        flag=entry.get("flag", ""),
                        under_yellow=entry.get("underYellow", False),
                        count_lap_flag=entry.get("countLapFlag", ""),
                        server_scored=entry.get("serverScored", False),
                        game_phase=entry.get("gamePhase", ""),
                        qualification=entry.get("qualification", 0),
                        time_into_lap=entry.get("timeIntoLap", 0),
                        car_id=entry.get("carId", ""),
                        headlights=entry.get("headlights", False),
                        drs_active=entry.get("drsActive", False),
                        full_team_name=entry.get("fullTeamName", ""),
                        car_velocity=car_velocity,
                        car_position=car_position,
                        attack_mode=attack_mode,
                        battery_percent=entry["batteryPercent"] if battery_ok else 0.0,
                        battery_value=entry.get("batteryValue", 0),
                        max_battery=entry.get("maxBattery", 0),
                        electric_motor_state=entry.get("electricMotorState", 0),
                        electric_motor_torque=entry.get("electricMotorTorque", 0),
                        electric_motor_rpm=entry.get("electricMotorRPM", 0),
                        tire_temp_front=entry.get("tireTempFront", 0),
                        tire_temp_rear=entry.get("tireTempRear", 0),
                        tire_pressure_front=entry.get("tirePressureFront", 0),
                        tire_pressure_rear=entry.get("tirePressureRear", 0),
                        tire_wear_front=entry.get("tireWearFront", 0),
                        tire_wear_rear=entry.get("tireWearRear", 0),
                        best_sector_time_1=entry.get("bestSectorTime1", 0),
                        best_sector_time_2=entry.get("bestSectorTime2", 0),
                        last_sector_time_1=entry.get("lastSectorTime1", 0),
                        last_sector_time_2=entry.get("lastSectorTime2", 0),
                        current_sector_time_1=entry.get("currentSectorTime1", 0),
                        current_sector_time_2=entry.get("currentSectorTime2", 0),
                        cuts=entry.get("cuts", 0),
                        cuts_points=entry.get("cutsPoints", 0),
                        nationality=entry.get("nationality", ""),

                        # Additional API fields - pits and stint
                        total_pit_stops=entry.get("totalPitStops", 0),
                        last_pit_stop_time=entry.get("lastPitStopTime", 0.0),
                        pit_stop_time=entry.get("pitStopTime", 0.0),
                        exit_pit_location=entry.get("exitPitLocation", ""),
                        stint_time_remaining=entry.get("stintTimeRemaining", 0.0),
                        forced_pit_stop=entry.get("forcedPitStop", False),

                        # Driver status
                        driver_status=entry.get("driverStatus", ""),
                        suspended=entry.get("suspended", False),
                        disconnected=entry.get("disconnected", False),

                        # Start position
                        start_position=entry.get("startPosition", 0),

                        # Penalties and warnings
                        code_penalty=entry.get("codePenalty", 0),
                        warnings=entry.get("warnings", 0),

                        # Hybrid/ERS system
                        boost_active=entry.get("boostActive", False),
                        boost_amount=entry.get("boostAmount", 0.0),
                        hybrid_system_state=entry.get("hybridSystemState", ""),

                        # Additional tyre info
                        current_tyre_set=entry.get("currentTyreSet", 0),
                        actual_tyre_compound=entry.get("actualTyreCompound", ""),

                        # Additional API fields from real LMU API
                        track_edge=entry.get("trackEdge", 0.0),
                        path_lateral=entry.get("pathLateral", 0.0),
                        car_acceleration_x=entry.get("carAcceleration", {}).get("x", 0.0) if entry.get("carAcceleration") else 0.0,
                        car_acceleration_y=entry.get("carAcceleration", {}).get("y", 0.0) if entry.get("carAcceleration") else 0.0,
                        car_acceleration_z=entry.get("carAcceleration", {}).get("z", 0.0) if entry.get("carAcceleration") else 0.0,
                        car_acceleration_velocity=entry.get("carAcceleration", {}).get("velocity", 0.0) if entry.get("carAcceleration") else 0.0,
                        pit_lap_distance=entry.get("pitLapDistance", 0.0),
                        ve_fraction=entry["veFraction"] if valid_numeric("veFraction", 1.0) else 0.0,
                        ve_available=valid_numeric("veFraction", 1.0),
                        upgrade_pack=entry.get("upgradePack", ""),
                        laps_behind_class_leader=entry.get("lapsBehindClassLeader", 0),
                        time_behind_class_leader=entry.get("timeBehindClassLeader", 0.0),
                        finish_status=entry.get("finishStatus", ""),
                        is_focused=entry.get("focus", False),
                        is_player=entry.get("player", False),
                    )
                    if standing.driver_name:
                        standings.append(standing)
                
                # Calculate position_in_class for each standing
                if standings:
                    # Group by car class
                    class_groups = {}
                    for s in standings:
                        if s.car_class not in class_groups:
                            class_groups[s.car_class] = []
                        class_groups[s.car_class].append(s)
                    
                    # Sort each class group by position (general) and assign position_in_class
                    for car_class, class_standings in class_groups.items():
                        sorted_class = sorted(class_standings, key=lambda s: s.position)
                        for i, s in enumerate(sorted_class, 1):
                            s.position_in_class = i
                
                self._poll_recovered("standings")
                return standings
            self._warn_poll_failure("standings", f"HTTP {resp.status_code}")
        except Exception as e:
            self._warn_poll_failure("standings", e)
        return []
    
    def focus_driver(self, slot_id: int) -> bool:
        """Focus on a specific driver (switch camera)"""
        try:
            resp = self._http("put", f"{self.base_url}/rest/watch/focus/{slot_id}", timeout=self._timeout)
            if resp.status_code in (200, 204):
                self._last_focused_slot_id = slot_id
                logger.info(f"[LMUClient] Focused on slot {slot_id}")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to focus driver: {e}")
        return False
    
    CAMERA_MAPPING = {
        "PILOTO": 1,
        "COCKPIT": 1,
        "PARACHOQUES": 2,
        "PERSECUCION": 3,
        "SWINGMAN": 3,
        "CIRCUITO": 4,
        "TRACKING": 4,
        "LIBRE": 5,
        "NARIZ": 6,
        "NOSECAM": 6,
        "TRASERA": 8,
        "HELICOPTERO": 5,
        "SEGURIDAD": 4,
        "PITSTOP": 5,
        "PITLANE": 5,
    }
    
    def change_camera(self, camera_type, slot_id: int = 1, cycle: bool = False) -> bool:
        """Compatibility entry point for the LMU camera selection endpoint.

        The legacy Python names slot_id and cycle mean trackSideGroup and
        shouldAdvance in LMU, not a driver ID or a continuous auto-cycle flag.
        Driver selection uses focus_driver() separately.
        """
        return self.select_camera_view(camera_type, track_side_group=slot_id,
                                       should_advance=cycle)

    def select_camera_view(self, camera_type, track_side_group: int = 1,
                           should_advance: bool = False) -> bool:
        """Select a camera type/group, optionally requesting advancement."""

        try:
            if isinstance(camera_type, str):
                camera_type = self.CAMERA_MAPPING.get(camera_type.upper(), 1)
            
            advance_str = "true" if should_advance else "false"
            url = f"{self.base_url}/rest/watch/focus/{camera_type}/{track_side_group}/{advance_str}"
            resp = self._http("put", url, timeout=self._timeout)
            if resp.status_code in (200, 204):
                logger.info(f"[LMUClient] Changed camera to type {camera_type}, group={track_side_group}, shouldAdvance={advance_str}")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to change camera: {e}")
        return False
    
    def get_current_focused(self) -> Optional[int]:
        """Get currently focused driver slot ID"""
        try:
            resp = self._http("get", f"{self.base_url}/rest/watch/focus", timeout=self._timeout)
            if resp.status_code == 200:
                content = resp.text.strip()
                if content.isdigit():
                    return int(content)
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to get focused driver: {e}")
        return None
    
    def is_in_watch_mode(self) -> bool:
        """Check if game is in watch/replay mode"""
        try:
            resp = self._http("get", f"{self.base_url}/rest/sessions/GetGameState", timeout=self._timeout)
            if resp.status_code == 200:
                data = resp.json()
                state = data.get("gameState", "")
                return state in ("watch", "replay")
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to get game state: {e}")
        return False
    
    def toggle_replay_active(self) -> bool:
        """Toggle replay mode on/off - POST /rest/replay/toggleactive"""
        try:
            resp = self._http("post", f"{self.base_url}/rest/replay/toggleactive", timeout=self._timeout)
            return resp.status_code in (200, 204)
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to toggle replay: {e}")
            return False
    
    def get_replay_status(self) -> Optional[bool]:
        """Return True/False only for a confirmed response; None if unknown."""
        try:
            resp = self._http("get", f"{self.base_url}/rest/replay/isActive", timeout=self._timeout)
            if resp.status_code == 200:
                value = resp.text.strip().lower()
                if value in ("true", "false"):
                    return value == "true"
                try:
                    payload = resp.json()
                except ValueError:
                    payload = None
                if isinstance(payload, dict):
                    payload = payload.get("isActive", payload.get("active", payload.get("replayActive")))
                if isinstance(payload, bool):
                    return payload
                if isinstance(payload, str) and payload.strip().lower() in ("true", "false"):
                    return payload.strip().lower() == "true"
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to check replay status: {e}")
        return None

    def is_replay_active(self) -> bool:
        """Legacy boolean interface; use get_replay_status for control decisions."""
        return self.get_replay_status() is True

    def set_replay_time(self, seconds: float) -> bool:
        """Set replay time position - PUT /rest/watch/replaytime/{time}"""
        try:
            resp = self._http("put", f"{self.base_url}/rest/watch/replaytime/{seconds}", timeout=self._timeout)
            return resp.status_code in (200, 204)
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to set replay time: {e}")
            return False
    
    def get_focused_car_id(self) -> int:
        """Get currently focused car ID"""
        try:
            resp = self._http("get", f"{self.base_url}/rest/watch/focus", timeout=self._timeout)
            if resp.status_code == 200:
                content = resp.text.strip()
                if content.isdigit():
                    return int(content)
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to get focused car: {e}")
        return 0
    
    @staticmethod
    def _normalize_class(car_class: str) -> str:
        """Normalize car class name using centralized ClassMapper."""
        from models.class_mapper import ClassMapper
        return ClassMapper.normalize(car_class)
    
    # ============================
    # OVERLAY CONTROL
    # ============================
    
    @property
    def overlay_control_url(self) -> str:
        """URL for LMU overlay control panel"""
        return f"{self.base_url}/overlays/controlpanel.html"
    
    @property
    def overlay_display_url(self) -> str:
        """URL for LMU overlay display"""
        return f"{self.base_url}/overlays/overlays.html"
    
    def toggle_overlay(self, overlay_name: str, visible: bool = True) -> bool:
        """Toggle an overlay on/off"""
        try:
            url = f"{self.base_url}/rest/broadcast/toggleOverlay/{quote(overlay_name)}"
            method = "PUT" if visible else "DELETE"
            resp = self._http("request", method, url, timeout=self._timeout)
            if resp.status_code in (200, 204):
                logger.info(f"[LMUClient] Toggled overlay '{overlay_name}' to {visible}")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to toggle overlay: {e}")
        return False
    
    def set_overlay_visibility(self, overlay_name: str, visible: bool) -> bool:
        """Set overlay visibility"""
        return self.toggle_overlay(overlay_name, visible)
    
    def toggle_session_overlay(self, visible: bool = True) -> bool:
        """Toggle session info overlay"""
        return self.toggle_overlay("sessionInfo", visible)
    
    def toggle_standings_tower(self, visible: bool = True) -> bool:
        """Toggle standings tower overlay"""
        return self.toggle_overlay("standingsTower", visible)
    
    def toggle_driver_info(self, visible: bool = True) -> bool:
        """Toggle driver info overlay (Detail Panel)"""
        return self.toggle_overlay("driverInfo", visible)
    
    def toggle_onboard_box(self, visible: bool = True) -> bool:
        """Toggle onboard driver box overlay"""
        return self.toggle_overlay("onboardDriverBox", visible)
    
    def toggle_onboard_hud(self, visible: bool = True) -> bool:
        """Toggle onboard HUD overlay"""
        return self.toggle_overlay("onboardHud", visible)
    
    def toggle_battle_box(self, visible: bool = True) -> bool:
        """Toggle 1v1 battle overlay"""
        return self.toggle_overlay("battleBox", visible)
    
    def toggle_starting_order(self, visible: bool = True) -> bool:
        """Toggle starting order overlay"""
        return self.toggle_overlay("startingOrder", visible)
    
    def toggle_session_results(self, visible: bool = True) -> bool:
        """Toggle session results overlay"""
        return self.toggle_overlay("sessionResults", visible)
    
    def toggle_midrace_results(self, visible: bool = True) -> bool:
        """Toggle mid-race results overlay"""
        return self.toggle_overlay("midraceResults", visible)
    
    def toggle_code_80(self, enabled: bool = True) -> bool:
        """Toggle FCY (Code 80) flag"""
        try:
            url = f"{self.base_url}/rest/broadcast/toggleCode80"
            method = "PUT" if enabled else "DELETE"
            resp = self._http("request", method, url, timeout=self._timeout)
            if resp.status_code in (200, 204):
                logger.info(f"[LMUClient] Code 80 (FCY): {enabled}")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to toggle Code 80: {e}")
        return False
    
    def toggle_safety_car(self, enabled: bool = True) -> bool:
        """Toggle Safety Car"""
        try:
            url = f"{self.base_url}/rest/broadcast/toggleSafetyCar"
            method = "PUT" if enabled else "DELETE"
            resp = self._http("request", method, url, timeout=self._timeout)
            if resp.status_code in (200, 204):
                logger.info(f"[LMUClient] Safety Car: {enabled}")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to toggle Safety Car: {e}")
        return False
    
    def refresh_overlays_page(self) -> bool:
        """Refresh the overlays page"""
        try:
            url = f"{self.base_url}/rest/broadcast/refreshOverlaysPage"
            resp = self._http("put", url, timeout=self._timeout)
            if resp.status_code in (200, 204):
                logger.info("[LMUClient] Overlays page refreshed")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to refresh overlays: {e}")
        return False
    
    def hide_ingame_panels(self, hide: bool = True) -> bool:
        """Hide/show in-game panels"""
        try:
            url = f"{self.base_url}/rest/broadcast/hideIngamePanels"
            method = "PUT" if hide else "DELETE"
            resp = self._http("request", method, url, timeout=self._timeout)
            if resp.status_code in (200, 204):
                logger.info(f"[LMUClient] In-game panels hidden: {hide}")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to hide panels: {e}")
        return False
    
    def set_car_class_filter(self, car_class: str, visible: bool = True) -> bool:
        """Set car class filter in overlays"""
        try:
            url = f"{self.base_url}/rest/broadcast/setCarClassFilter"
            data = {"carClass": car_class, "visible": visible}
            resp = self._http("put", url, json=data, timeout=self._timeout)
            if resp.status_code in (200, 204):
                logger.info(f"[LMUClient] Car class filter: {car_class} = {visible}")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to set car class filter: {e}")
        return False
    
    def set_starting_order(self) -> bool:
        """Set current positions as starting order"""
        try:
            url = f"{self.base_url}/rest/broadcast/setStartingOrder"
            resp = self._http("put", url, timeout=self._timeout)
            if resp.status_code in (200, 204):
                logger.info("[LMUClient] Starting order set")
                return True
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to set starting order: {e}")
        return False
    
    def get_broadcast_settings(self) -> Dict[str, Any]:
        """Get current broadcast settings"""
        try:
            resp = self._http("get", f"{self.base_url}/rest/broadcast/getSettings", timeout=self._timeout)
            if resp.status_code == 200:
                return resp.json()
        except Exception as e:
            logger.warning(f"[LMUClient] Failed to get broadcast settings: {e}")
        return {}
