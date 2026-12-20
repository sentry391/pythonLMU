"""Cuaderno de carrera - Risan Apps.

Observa la clasificacion (cada ~0,5 s desde el panel) y apunta lo que pasa:
cambios de lider por clase, vueltas rapidas de clase y entradas/salidas de
boxes. Con eso se alimentan los overlays nuevos (duelo, vuelta rapida, boxes),
el modo "mi coche" y el resumen de final de carrera.

Solo lee datos; nunca controla el simulador. Sin dependencias externas.
"""
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Optional


def _cls(car):
    value = getattr(car, "car_class", "") or ""
    return str(getattr(value, "value", value) or "?")


def fmt_lap(seconds):
    if not seconds or seconds <= 0:
        return "-"
    minutes, secs = divmod(float(seconds), 60.0)
    return f"{int(minutes)}:{secs:06.3f}"


def fmt_clock(seconds):
    seconds = max(0, int(seconds or 0))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


@dataclass
class StoryEvent:
    kind: str            # lead_change | fastest_lap | pit_in | pit_out
    time: float          # tiempo de sesion (s)
    car_class: str
    slot_id: int
    driver_name: str
    detail: Dict = field(default_factory=dict)

    def as_dict(self):
        return dict(kind=self.kind, time=self.time, car_class=self.car_class,
                    slot_id=self.slot_id, driver_name=self.driver_name, **self.detail)


class RaceStory:
    MAX_EVENTS = 500

    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self, key=None):
        with getattr(self, "_lock", threading.Lock()):
            self.key = key
            self.events: List[StoryEvent] = []
            self._leaders: Dict[str, int] = {}
            self._class_best: Dict[str, float] = {}
            self._pitting: Dict[int, float] = {}
            self._last_time = 0.0
            self.finished_summary_written = False

    # ------------------------------------------------------------ entrada
    def update(self, standings, session_time, session_key=None):
        """standings: lista de DriverStanding (o equivalentes). Devuelve eventos nuevos."""
        if session_key is not None and session_key != self.key:
            self.reset(session_key)
        if not standings:
            return []
        now = float(session_time or 0.0)
        new = []
        with self._lock:
            if now + 5.0 < self._last_time:
                # El reloj ha ido hacia atras: sesion reiniciada.
                self._leaders.clear()
                self._class_best.clear()
                self._pitting.clear()
            self._last_time = now
            by_class: Dict[str, list] = {}
            for car in standings:
                by_class.setdefault(_cls(car), []).append(car)

            for cls, cars in by_class.items():
                leader = min(cars, key=lambda c: (getattr(c, "position_in_class", 0) or 999,
                                                 getattr(c, "position", 999)))
                previous = self._leaders.get(cls)
                if previous is not None and previous != leader.slot_id:
                    old = next((c for c in cars if c.slot_id == previous), None)
                    new.append(StoryEvent("lead_change", now, cls, leader.slot_id, leader.driver_name,
                                          dict(previous_driver=getattr(old, "driver_name", ""))))
                self._leaders[cls] = leader.slot_id

                best_car = None
                for car in cars:
                    lap = float(getattr(car, "best_lap_time", 0.0) or 0.0)
                    if lap > 0 and (best_car is None or lap < best_car[1]):
                        best_car = (car, lap)
                if best_car:
                    car, lap = best_car
                    old_best = self._class_best.get(cls)
                    if old_best is None:
                        self._class_best[cls] = lap
                    elif lap < old_best - 1e-4:
                        self._class_best[cls] = lap
                        new.append(StoryEvent("fastest_lap", now, cls, car.slot_id, car.driver_name,
                                              dict(lap_time=lap, improvement=old_best - lap)))

            for car in standings:
                slot = car.slot_id
                pitting = bool(getattr(car, "pitting", False))
                if pitting and slot not in self._pitting:
                    self._pitting[slot] = now
                    new.append(StoryEvent("pit_in", now, _cls(car), slot, car.driver_name,
                                          dict(stops=int(getattr(car, "pit_stop_count", 0) or 0))))
                elif not pitting and slot in self._pitting:
                    started = self._pitting.pop(slot)
                    new.append(StoryEvent("pit_out", now, _cls(car), slot, car.driver_name,
                                          dict(pit_time=max(0.0, now - started))))

            self.events.extend(new)
            del self.events[:-self.MAX_EVENTS]
        return new

    # ------------------------------------------------------------ consultas
    def recent(self, kind, seconds, now):
        with self._lock:
            return [e for e in self.events if e.kind == kind and 0 <= now - e.time <= seconds]

    def pitting_now(self, now):
        with self._lock:
            return {slot: now - start for slot, start in self._pitting.items()}

    def snapshot(self):
        with self._lock:
            return list(self.events)


def class_gap(ahead, behind):
    """Diferencia en segundos entre dos coches de la misma clase.
    None si van en vueltas distintas (doblado)."""
    if int(getattr(ahead, "laps_behind_leader", 0) or 0) != int(getattr(behind, "laps_behind_leader", 0) or 0):
        return None
    gap = float(getattr(behind, "time_behind_leader", 0.0) or 0.0) - float(getattr(ahead, "time_behind_leader", 0.0) or 0.0)
    return gap if gap >= 0 else None


# ---------------------------------------------------------------- duelo
def duel_for(focused_slot, standings):
    """Pareja para el overlay de duelo: el coche enfocado y su rival mas cercano
    de la misma clase (delante si esta cerca; si no, el de detras)."""
    if not standings or focused_slot is None:
        return None
    car = next((c for c in standings if c.slot_id == focused_slot), None)
    if car is None:
        return None
    same = sorted((c for c in standings if _cls(c) == _cls(car)),
                  key=lambda c: getattr(c, "position_in_class", 0) or getattr(c, "position", 0))
    idx = next((i for i, c in enumerate(same) if c.slot_id == car.slot_id), None)
    if idx is None:
        return None
    ahead = same[idx - 1] if idx > 0 else None
    behind = same[idx + 1] if idx + 1 < len(same) else None
    gap_ahead = class_gap(ahead, car) if ahead else None
    gap_behind = class_gap(car, behind) if behind else None
    if gap_ahead is not None and (gap_behind is None or gap_ahead <= max(gap_behind, 1.5)):
        first, second, gap = ahead, car, gap_ahead
    elif gap_behind is not None:
        first, second, gap = car, behind, gap_behind
    else:
        return None
    same_lap = True

    def info(c):
        return dict(slot_id=c.slot_id, driver_name=c.driver_name,
                    number=getattr(c, "display_car_number", "") or getattr(c, "car_number", "") or str(c.slot_id),
                    position_in_class=getattr(c, "position_in_class", 0),
                    last_lap=float(getattr(c, "last_lap_time", 0.0) or 0.0),
                    best_lap=float(getattr(c, "best_lap_time", 0.0) or 0.0))
    return dict(car_class=_cls(car), first=info(first), second=info(second),
                gap=round(gap or 0.0, 3), same_lap=same_lap,
                close=bool(same_lap and gap is not None and gap <= 1.5))


# ------------------------------------------------------------ mi coche
def my_car_bonus(standings, window=2.5, own_bonus=25.0, rival_bonus=10.0):
    """Bonus de seleccion para el modo 'mi coche': tu coche y quien este a
    menos de `window` segundos delante o detras en tu misma clase."""
    me = next((c for c in standings or [] if getattr(c, "is_player", False)), None)
    if me is None:
        return {}, None
    bonus = {me.slot_id: own_bonus}
    same = sorted((c for c in standings if _cls(c) == _cls(me)),
                  key=lambda c: getattr(c, "position_in_class", 0) or getattr(c, "position", 0))
    idx = next(i for i, c in enumerate(same) if c.slot_id == me.slot_id)
    if idx > 0:
        gap = class_gap(same[idx - 1], me)
        if gap is not None and gap <= window:
            bonus[same[idx - 1].slot_id] = rival_bonus
    if idx + 1 < len(same):
        gap = class_gap(me, same[idx + 1])
        if gap is not None and gap <= window:
            bonus[same[idx + 1].slot_id] = rival_bonus
    return bonus, me


# ------------------------------------------------------------ resumen
def build_summary(standings, session_info, story_events, incidents, generated_at, brand="Risan Apps"):
    """Texto listo para la descripcion de YouTube. Devuelve (titulo, texto)."""
    track = getattr(session_info, "track_name", "") or "Circuito"
    session_name = getattr(session_info, "session", "") or "Carrera"
    by_class: Dict[str, list] = {}
    for car in standings or []:
        by_class.setdefault(_cls(car), []).append(car)
    order = ["Hypercar", "LMP2", "LMP2_ELMS", "LMP3", "GT3", "GTE", "IC"]
    classes = sorted(by_class, key=lambda c: (order.index(c) if c in order else 99, c))

    winners = []
    lines = [f"{track} | {session_name}", ""]
    for cls in classes:
        cars = sorted(by_class[cls], key=lambda c: getattr(c, "position_in_class", 0) or 999)
        if not cars:
            continue
        winners.append(f"{cars[0].driver_name} ({cls})")
        lines.append(f"🏁 {cls}")
        for i, car in enumerate(cars[:3]):
            medal = ["🥇", "🥈", "🥉"][i]
            team = getattr(car, "team_name", "") or getattr(car, "vehicle_name", "")
            lines.append(f"{medal} {car.driver_name}" + (f" | {team}" if team else ""))
        fast = [c for c in cars if (getattr(c, "best_lap_time", 0) or 0) > 0]
        if fast:
            fl = min(fast, key=lambda c: c.best_lap_time)
            lines.append(f"⏱ Vuelta rápida: {fl.driver_name} {fmt_lap(fl.best_lap_time)}")
        lines.append("")

    leads = [e for e in story_events if e.kind == "lead_change"]
    pits = [e for e in story_events if e.kind == "pit_out"]
    key_moments = []
    for e in leads:
        prev = e.detail.get("previous_driver")
        key_moments.append((e.time, f"Nuevo líder en {e.car_class}: {e.driver_name}"
                                    + (f" (adelanta a {prev})" if prev else "")))
    for inc in incidents or []:
        key_moments.append((float(getattr(inc, "game_time", 0) or 0),
                            f"Incidente: {getattr(inc, 'driver_name', '') or 'piloto'} - "
                            f"{getattr(inc, 'description', '') or 'accidente'}"))
    key_moments.sort(key=lambda m: m[0])

    if key_moments:
        lines.append("📌 Momentos clave (tiempo de carrera)")
        for t, text in key_moments[:25]:
            lines.append(f"{fmt_clock(t)} {text}")
        lines.append("")
    lines.append(f"📊 Cambios de líder: {len(leads)} | Paradas en boxes: {len(pits)}"
                 + (f" | Incidentes destacados: {len(incidents)}" if incidents else ""))
    lines.append("")
    lines.append(f"Retransmisión: {brand}")
    lines.append(f"Resumen generado automáticamente el {generated_at}")
    title = f"{track} - " + (", ".join(winners[:2]) if winners else session_name)
    return title, "\n".join(lines)
