"""Funciones Risan sobre el backend: cuaderno de carrera, modo mi coche,
escenas de OBS, overlays (duelo, vuelta rapida, boxes, mapa, energia,
diferencia, lluvia, parrilla, podio, campeonato, votacion), campeonato,
el chat elige y predicciones de Twitch.

Se llama desde el hilo del panel (prepare_state, cada ~0,5 s). Nada aqui
bloquea: OBS, Twitch y el resumen van en sus propios hilos.
"""
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from loguru import logger

from services.championship import Championship
from services.obs_control import ObsController
from services.race_extras import (EnergyTable, GapHistory, RainWatch, TrackMap, grid,
                                  leader_finished, podium, session_finished,
                                  PHASE_FORMATION, PHASE_COUNTDOWN, PHASE_GREEN)
from services.race_story import RaceStory, build_summary, duel_for, my_car_bonus
from services.twitch import ChatVote, TwitchChat, TwitchPredictions, prediction_outcomes

SUMMARY_DIR = Path(__file__).resolve().parents[2] / "reports" / "resumenes"


def _cls(car):
    value = getattr(car, "car_class", "") or ""
    return str(getattr(value, "value", value) or "?")


class RisanFeatures:
    def __init__(self, backend, championship=None):
        self.b = backend
        settings = backend.settings
        if settings.get("allow_lan") is True:
            # Antes de arrancar el narrador: su texto tambien se abre desde otro PC.
            os.environ["LMU_NARRATOR_HOST"] = "0.0.0.0"
        self.story = RaceStory()
        self.my_car = settings.get("my_car_mode") is True
        self.my_car_name = ""
        self.my_car_slot = None
        self.obs = ObsController(load=lambda: settings.get("obs_control", {}) or {},
                                 save=lambda cfg: self._save("obs_control", cfg))
        self.last_summary = ""
        self.summary_status = ""
        self._summary_busy = False
        self._extras = {}
        # overlays de informacion
        self.track_map = TrackMap()
        self.energy = EnergyTable()
        self.gaps = GapHistory()
        self.rain = RainWatch()
        # final de carrera
        self.show_podium = False
        self._finish_done_for = None
        self._leader_done_since = None
        self._leader_done_key = None
        # campeonato
        self.championship = championship or Championship()
        self.championship_status = ""
        # Twitch
        from services.update_check import UpdateCheck
        self.update = UpdateCheck()
        self.vote = ChatVote()
        self.vote.subs_only = settings.get("chat_vote_subs_only") is not False
        self.vote.enabled = settings.get("chat_vote_enabled") is True
        self.chat = TwitchChat(self.vote.on_message)
        self.twitch_channel = settings.get("twitch_channel", "") or ""
        self.predictions = TwitchPredictions(load=lambda: settings.get("twitch_predictions", {}) or {},
                                             save=lambda cfg: self._save("twitch_predictions", cfg))
        self._prediction_for = None
        self._vote_pin = None   # (slot, until)
        self.vote_status = ""

    def _save(self, key, value):
        self.b.settings.set(key, value)
        self.b._schedule_settings_save()

    def start(self):
        self.update.start()
        self.obs.start()
        if self.twitch_channel:
            self.chat.set_channel(self.twitch_channel)

    def stop(self):
        self.obs.stop()
        self.chat.stop()

    # ------------------------------------------------------------ refresco
    def tick(self, st):
        session = st.session
        standings = st.standings or []
        now = float(st.session_time or 0.0)
        key = None
        if session is not None:
            key = f"{getattr(session, 'track_name', '')}|{getattr(session, 'session', '')}"
        if key != self._leader_done_key:
            self._leader_done_key = key
            self._leader_done_since = None
            self.show_podium = False
        try:
            self.story.update(standings, now, key)
        except Exception as exc:
            logger.debug(f"[Risan] story: {exc}")

        # Modo mi coche
        bonus, me = my_car_bonus(standings) if self.my_car else ({}, None)
        self.my_car_name = me.driver_name if me is not None else ""
        self.my_car_slot = me.slot_id if me is not None else None
        try:
            self.b.driver_autopilot.set_focus_bonus(bonus)
        except Exception:
            pass

        # Escenas de OBS en repeticiones
        self.obs.on_replay_state(st.replay_active)

        # Do not infer changes from a replay, a neutralisation or a clock reset.
        live_green = (not st.replay_active and session is not None and getattr(st, "rest_ok", True)
                      and getattr(session, "game_phase", 5) == 5
                      and str(getattr(session, "yellow_flag_state", "") or "").lower() in ("", "none", "0"))
        previous = getattr(self, "_last_live_sample", None)
        energy_key = (key, getattr(session, "start_event_time", None))
        if not live_green or previous is None or not 0 <= now - previous <= 8:
            self.energy.reset()
            self.rain.reset()
        self._last_live_sample = now if live_green else None

        track_length = getattr(session, "lap_distance", 0.0) if session is not None else 0.0
        for name, fn in (("map", lambda: self.track_map.update(standings, track_length, key) if not st.replay_active else None),
                         ("energy", lambda: self.energy.update(standings if live_green else [], energy_key)),
                         ("rain", lambda: self.rain.update(session if live_green else None, now))):
            try:
                fn()
            except Exception as exc:
                logger.debug(f"[Risan] {name}: {exc}")

        # El chat elige
        self._tick_vote(standings)

        # Predicciones y final de carrera
        is_race = session is not None and self._is_race(session)
        if is_race:
            self._tick_prediction(session, standings, key)
            if leader_finished(standings) and self._leader_done_since is None:
                self._leader_done_since = now
            if (self._finish_done_for != key
                    and session_finished(session, standings, self._leader_done_since, now)):
                self._finish_done_for = key
                self._on_race_finished(session, standings, key)

        self._extras = self._build_extras(st, standings, now, session, is_race)

    @staticmethod
    def _is_race(session):
        try:
            from models.session_mode import classify_session, SessionMode
            return classify_session(session) == SessionMode.RACE
        except Exception:
            return "race" in str(getattr(session, "session", "")).lower()

    def _on_race_finished(self, session, standings, key):
        logger.info("[Risan] Fin de carrera detectado")
        self.show_podium = True
        self.obs.on_race_finished()
        self.generate_summary(auto=True)
        if self.championship.enabled:
            race_key = f"{key}|{getattr(session, 'start_event_time', 0)}|{datetime.now():%Y%m%d}"
            try:
                added = self.championship.add_race(standings, session, race_key)
                self.championship_status = ("Carrera sumada al campeonato" if added
                                            else "Esta carrera ya estaba en el campeonato")
            except Exception as exc:
                self.championship_status = f"No se pudo sumar al campeonato: {exc}"
        self._resolve_prediction(standings)

    # ------------------------------------------------------------ overlays
    def _build_extras(self, st, standings, now, session, is_race):
        focused_slot = getattr(st.focused, "slot_id", None) if st.focused else None
        fastest = self.story.recent("fastest_lap", 12.0, now)
        pits_now = self.story.pitting_now(now)
        pit_out = self.story.recent("pit_out", 10.0, now)
        names = {c.slot_id: c for c in standings}

        def car_info(slot):
            car = names.get(slot)
            if car is None:
                return {}
            return dict(slot_id=slot, driver_name=car.driver_name,
                        number=getattr(car, "display_car_number", "") or str(slot),
                        car_class=_cls(car), stops=int(getattr(car, "pit_stop_count", 0) or 0))
        pits = []
        for slot, seconds in sorted(pits_now.items(), key=lambda kv: kv[1]):
            info = car_info(slot)
            if info:
                pits.append(dict(info, seconds=round(seconds, 1), state="en boxes"))
        for e in reversed(pit_out):
            info = car_info(e.slot_id) or dict(slot_id=e.slot_id, driver_name=e.driver_name, car_class=e.car_class)
            pits.append(dict(info, seconds=round(e.detail.get("pit_time", 0.0), 1), state="sale"))

        duel = duel_for(focused_slot, standings)
        self.gaps.update(duel, now)
        phase = int(getattr(session, "game_phase", 0) or 0) if session is not None else 0
        valid = {str(getattr(c, "display_car_number", "") or c.slot_id) for c in standings}
        out = dict(
            replay=bool(st.replay_active),
            phase=phase,
            duel=duel,
            gap_history=self.gaps.snapshot(duel),
            fastest_lap=fastest[-1].as_dict() if fastest else None,
            pits=pits[:4],
            my_car=self.my_car_name,
            rain=self.rain.snapshot(session, now),
            vote=self.vote.snapshot(valid_numbers=valid),
            grid=grid(standings, session) if is_race and phase in PHASE_FORMATION + (PHASE_COUNTDOWN,) else None,
            podium=podium(standings, session) if self.show_podium else None,
            championship=self.championship.standings() if self.championship.enabled else None,
        )
        try:
            track_length = getattr(session, "lap_distance", 0.0) if session is not None else 0.0
            out["map"] = self.track_map.snapshot(standings, track_length, focused_slot, self.my_car_slot)
        except Exception as exc:
            logger.debug(f"[Risan] map snapshot: {exc}")
            out["map"] = None
        try:
            out["energy"] = self.energy.rows(standings, None, limit=60)
        except Exception:
            out["energy"] = []
        return out

    def extras(self):
        return self._extras

    # ------------------------------------------------------------ red y OBS
    @property
    def allow_lan(self):
        return self.b.settings.get("allow_lan") is True

    def set_allow_lan(self, value):
        value = bool(value)
        self._save("allow_lan", value)
        try:
            self.b.settings.save()  # que no se pierda si se cierra el programa enseguida
        except Exception:
            pass
        threading.Thread(target=self._apply_lan, args=(value,), name="risan-lan", daemon=True).start()

    def _apply_lan(self, value):
        """Aplica la red local al momento: reinicia los overlays y el narrador."""
        host = "0.0.0.0" if value else "127.0.0.1"
        os.environ["LMU_NARRATOR_HOST"] = host
        server = self.b.overlay_server
        try:
            if getattr(server, "_host", host) != host:
                server.stop()
                server._host = host
                server.start()
        except Exception as exc:
            self.lan_status = f"No se pudieron reiniciar los overlays: {exc}"
            return
        narrator = getattr(self.b, "embedded_narrator", None)
        if narrator is not None and getattr(narrator, "runtime", None) is not None:
            try:
                if self.b.set_narrator_enabled(False):
                    worker = getattr(narrator, "_worker", None)
                    if worker is not None:
                        worker.join(timeout=12)
                    self.b.set_narrator_enabled(True)
                    worker = getattr(narrator, "_worker", None)
                    if worker is not None:
                        worker.join(timeout=12)
            except Exception as exc:
                self.lan_status = f"No se pudo reiniciar el narrador: {exc}"
                return
        if narrator is not None and getattr(narrator, "_state", "") == "error":
            self.lan_status = "El narrador no pudo reiniciarse: " + str(getattr(narrator, "_error", ""))
            return
        self.lan_status = "Red local activada" if value else "Red local desactivada"

    lan_status = ""

    def narrator_lan_active(self):
        narrator = getattr(self.b, "embedded_narrator", None)
        runtime = getattr(narrator, "runtime", None)
        server = getattr(runtime, "server", None)
        try:
            return server is not None and server.server_address[0] == "0.0.0.0"
        except Exception:
            return False

    @property
    def lan_active(self):
        return getattr(self.b.overlay_server, "_host", "127.0.0.1") == "0.0.0.0"

    def overlay_base_url(self, lan_ip):
        """Direccion de los overlays vista desde el PC de OBS."""
        host = str(self.obs.config.get("host") or "127.0.0.1").strip().lower()
        local = host in ("127.0.0.1", "localhost", "::1")
        port = getattr(self.b.overlay_server, "port", 8081)
        return f"http://{'127.0.0.1' if local else lan_ip}:{port}", local

    def add_overlays_to_obs(self, lan_ip):
        base, local = self.overlay_base_url(lan_ip)
        if not local and not self.lan_active:
            self.obs.overlay_status = ("OBS está en otro equipo: marca 'OBS, Stream Deck o móvil en otro "
                                       "equipo de casa' y vuelve a pulsar.")
            return
        narrator = f"http://{'127.0.0.1' if local else lan_ip}:8765/overlay"
        if not self.obs.config.get("enabled"):
            self.obs.configure(enabled=True)  # hace falta la conexion con OBS
        self.obs.add_overlays(base, narrator)

    # ------------------------------------------------------------ campeonato
    def add_current_race(self):
        st = self.b.state
        if not st.standings or st.session is None:
            self.championship_status = "No hay clasificación para sumar"
            return
        key = f"manual|{getattr(st.session, 'track_name', '')}|{datetime.now():%Y%m%d%H%M%S}"
        self.championship.add_race(list(st.standings), st.session, key)
        self.championship_status = "Carrera sumada a mano al campeonato"

    def undo_last_race(self):
        track = self.championship.undo_last()
        self.championship_status = f"Quitada la carrera de {track}" if track is not None else "No hay carreras que quitar"

    # ------------------------------------------------------------ podio
    def toggle_podium(self):
        self.show_podium = not self.show_podium
        if self.show_podium:
            self.obs.on_race_finished()
        self.b.last_status = "Podio: " + ("visible" if self.show_podium else "oculto")

    # ------------------------------------------------------------ mi coche
    def toggle_my_car(self):
        self.my_car = not self.my_car
        self._save("my_car_mode", self.my_car)
        self.b.last_status = "Modo mi coche: " + ("activado" if self.my_car else "desactivado")

    # ------------------------------------------------------------ el chat elige
    def set_twitch_channel(self, channel):
        self.twitch_channel = (channel or "").strip().rstrip("/").split("/")[-1].lstrip("#@").strip().lower()
        self._save("twitch_channel", self.twitch_channel)
        self.chat.set_channel(self.twitch_channel)

    def set_chat_vote_subs_only(self, value):
        self.vote.subs_only = bool(value)
        self._save("chat_vote_subs_only", self.vote.subs_only)

    def toggle_chat_vote(self):
        self.vote.enabled = not self.vote.enabled
        self._save("chat_vote_enabled", self.vote.enabled)
        self.b.last_status = "El chat elige: " + ("activado" if self.vote.enabled else "desactivado")

    def _tick_vote(self, standings):
        by_number = {str(getattr(c, "display_car_number", "") or c.slot_id): c for c in standings}
        winner = self.vote.tick(set(by_number))
        pinned = self.b.pinned_car
        if winner:
            car = by_number.get(winner["number"])
            if car is not None and not self.b.replay_manager.is_replay_active():
                try:
                    pinned.pin(car.slot_id, car.driver_name, winner["number"])
                    self.b.focus_driver(car.slot_id)
                    self._vote_pin = (car.slot_id, time.monotonic() + self.vote.hold)
                    self.vote_status = f"El chat ha elegido #{winner['number']} {car.driver_name} ({winner['votes']} votos)"
                    self.b.last_status = self.vote_status
                except Exception as exc:
                    logger.warning(f"[Risan] voto: {exc}")
        if self._vote_pin and time.monotonic() >= self._vote_pin[1]:
            slot = self._vote_pin[0]
            self._vote_pin = None
            info = pinned.get_pinned_info()
            if info and info[0] == slot:  # solo soltamos el ancla si sigue siendo la del chat
                pinned.unpin()

    # ------------------------------------------------------------ predicciones
    def _tick_prediction(self, session, standings, key):
        p = self.predictions
        if (not p.cfg.get("enabled") or not p.cfg.get("access_token") or self._prediction_for == key
                or int(getattr(session, "game_phase", 0) or 0) != PHASE_GREEN or p.current):
            return
        self._prediction_for = key
        car_class = p.cfg.get("car_class") or "Hypercar"
        outcomes = prediction_outcomes(standings, car_class)
        if len(outcomes) < 2:
            return
        title = f"¿Quién gana en {({'IC': 'Innovative Car'}).get(car_class, car_class)}?"
        p.run_async(p.create, title, outcomes, 300)

    def _resolve_prediction(self, standings):
        p = self.predictions
        if not p.current:
            return
        car_class = p.cfg.get("car_class") or "Hypercar"
        cars = sorted((c for c in standings if _cls(c) == car_class),
                      key=lambda c: getattr(c, "position_in_class", 0) or 999)
        winner = cars[0].driver_name.strip()[:25] if cars else None
        if winner not in p.current["outcomes"] and "Otro piloto" in p.current["outcomes"] and winner:
            winner = "Otro piloto"
        p.run_async(p.end, winner)

    def start_prediction_now(self):
        """Boton manual: crea la prediccion con la clasificacion actual."""
        st = self.b.state
        p = self.predictions
        car_class = p.cfg.get("car_class") or "Hypercar"
        outcomes = prediction_outcomes(st.standings or [], car_class)
        if len(outcomes) < 2:
            p.error = f"No hay suficientes pilotos en {car_class}"
            return
        shown = {"IC": "Innovative Car"}.get(car_class, car_class)
        p.run_async(p.create, f"¿Quién gana en {shown}?", outcomes, 300)

    # ------------------------------------------------------------ resumen
    def generate_summary(self, auto=False):
        if self._summary_busy:
            return
        st = self.b.state
        standings = list(st.standings or [])
        session = st.session
        if not standings or session is None:
            self.summary_status = "Sin datos de carrera para el resumen"
            return
        incidents = []
        try:
            from incidents.incident_fusion import editorial_candidate
            with self.b._incidents_lock:
                rows = [i for i in self.b._incidents if editorial_candidate(i)]
            for inc in rows:
                if int(getattr(inc, "severity", 0) or 0) >= 2:
                    incidents.append(SimpleNamespace(
                        game_time=getattr(inc, "game_time", 0.0),
                        driver_name=self.b.driver_name_for(inc),
                        description=getattr(inc, "description", "")))
        except Exception as exc:
            logger.debug(f"[Risan] incidentes resumen: {exc}")
        events = self.story.snapshot()
        self._summary_busy = True
        self.summary_status = "Generando resumen..."

        def work():
            try:
                stamp = datetime.now()
                title, text = build_summary(standings, session, events, incidents,
                                            stamp.strftime("%d/%m/%Y %H:%M"))
                SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
                safe = "".join(ch if ch.isalnum() or ch in " -_" else "_"
                               for ch in str(getattr(session, "track_name", "") or "carrera"))[:40].strip()
                path = SUMMARY_DIR / f"{stamp:%Y-%m-%d_%H-%M} {safe}.txt"
                path.write_text(title + "\n\n" + text + "\n", encoding="utf-8")
                self.last_summary = str(path)
                self.summary_status = ("Resumen automático guardado: " if auto else "Resumen guardado: ") + path.name
                self.b.last_status = self.summary_status
                logger.info(f"[Risan] {self.summary_status}")
            except Exception as exc:
                self.summary_status = f"No se pudo crear el resumen: {exc}"
            finally:
                self._summary_busy = False
        threading.Thread(target=work, name="resumen-carrera", daemon=True).start()

    def open_summaries(self):
        SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(SUMMARY_DIR))  # Windows
        except (AttributeError, OSError) as exc:
            self.summary_status = f"Carpeta: {SUMMARY_DIR} ({exc})"
