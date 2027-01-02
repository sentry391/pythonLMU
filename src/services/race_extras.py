"""Datos para los overlays Risan: mapa del circuito, energia (VE), evolucion de
la diferencia, lluvia, parrilla de salida y podio. Solo lectura, sin
dependencias externas; todo se calcula con la clasificacion que ya existe.
"""
import math
from collections import deque
from narrador_lmu.risan_news import recent_consumption
from narrador_lmu.weather_news import rain_level, valid

PHASE_FORMATION = (1, 2, 3)
PHASE_COUNTDOWN = 4
PHASE_GREEN = 5
PHASE_OVER = 8


def _cls(car):
    value = getattr(car, "car_class", "") or ""
    return str(getattr(value, "value", value) or "?")


def _num(car):
    return str(getattr(car, "display_car_number", "") or getattr(car, "car_number", "") or car.slot_id)


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def session_finished(session, standings=None, leader_done_since=None, now=None, grace=180.0):
    """Fin de carrera: fase 8 (sesion terminada en LMU) o, si el reloj llega al
    100 %, cuando el lider ya ha terminado y han pasado `grace` segundos."""
    phase = int(getattr(session, "game_phase", 0) or 0)
    if phase == PHASE_OVER:
        return True
    if leader_done_since is not None and now is not None and now - leader_done_since >= grace:
        return True
    return False


def leader_finished(standings):
    for car in standings or []:
        if (getattr(car, "position", 0) == 1
                and "finish" in str(getattr(car, "finish_status", "") or "").lower()):
            return True
    return False


# ------------------------------------------------------------------ mapa
class TrackMap:
    """Dibuja el trazado con las posiciones reales de los coches. Divide la
    vuelta en tramos (por distancia recorrida) y promedia las coordenadas de
    todos los coches que pasan por cada tramo."""
    BINS = 240

    def __init__(self):
        self.reset()

    def reset(self, key=None):
        self.key = key
        self.sx = [0.0] * self.BINS
        self.sz = [0.0] * self.BINS
        self.n = [0] * self.BINS
        self.max_dist = 0.0
        self._geometry = None
        self._updates = 0

    def update(self, standings, track_length, key=None):
        if key != self.key:
            self.reset(key)
        self._updates += 1
        for car in standings or []:
            dist = getattr(car, "lap_distance", None)
            if _finite(dist) and dist > self.max_dist:
                self.max_dist = dist
        length = track_length if _finite(track_length) and track_length > 100 else self.max_dist
        if length <= 100:
            return
        for car in standings or []:
            pos = getattr(car, "car_position", None)
            dist = getattr(car, "lap_distance", None)
            if pos is None or getattr(car, "pitting", False) or not _finite(dist):
                continue
            x, z = getattr(pos, "x", None), getattr(pos, "z", None)
            if not (_finite(x) and _finite(z)) or (x == 0 and z == 0):
                continue
            b = int((dist % length) / length * self.BINS) % self.BINS
            if not self.n[b]:
                self._geometry = None
            if self.n[b] < 25:
                self.n[b] += 1
                self.sx[b] += x
                self.sz[b] += z
            else:  # media movil: el trazado se ajusta si cambia
                self.sx[b] += x - self.sx[b] / self.n[b]
                self.sz[b] += z - self.sz[b] / self.n[b]

    def coverage(self):
        return sum(1 for c in self.n if c) / self.BINS

    def _project_track(self):
        # The panel updates twice per second. Rebuild immediately for new
        # sections and every ten updates for refinements of existing sections.
        if self._geometry is not None and self._updates < 10:
            return self._geometry
        pts = [(self.sx[i] / self.n[i], self.sz[i] / self.n[i]) for i in range(self.BINS) if self.n[i]]
        real = len(pts) >= self.BINS * .6 and len(pts) >= 20
        if real:
            xs = [p[0] for p in pts]
            zs = [p[1] for p in pts]
            minx, maxx, minz, maxz = min(xs), max(xs), min(zs), max(zs)
            span = max(maxx - minx, maxz - minz, 1.0)
            ox = (1000 - (maxx - minx) / span * 900) / 2
            oz = (1000 - (maxz - minz) / span * 900) / 2

            def norm(x, z):
                return (round(ox + (x - minx) / span * 900, 1), round(oz + (maxz - z) / span * 900, 1))
            outline = [norm(*p) for p in pts]
        else:
            # Sin coordenadas: circuito esquematico (circulo) por distancia.
            def circle(frac):
                a = 2 * math.pi * frac - math.pi / 2
                return (round(500 + 420 * math.cos(a), 1), round(500 + 420 * math.sin(a), 1))
            outline = [circle(i / 120) for i in range(120)]
        self._geometry = (real, outline, norm if real else circle)
        self._updates = 0
        return self._geometry

    def snapshot(self, standings, track_length, focused_slot=None, my_slot=None):
        """Devuelve el trazado y los coches en coordenadas 0..1000."""
        length = track_length if _finite(track_length) and track_length > 100 else self.max_dist
        real, outline, project = self._project_track()
        cars = []
        for car in standings or []:
            dist = getattr(car, "lap_distance", None)
            pos = getattr(car, "car_position", None)
            point = None
            if real and pos is not None and _finite(getattr(pos, "x", None)) and _finite(getattr(pos, "z", None)) and not (pos.x == 0 and pos.z == 0):
                point = project(pos.x, pos.z)
            elif length > 100 and _finite(dist):
                frac = (dist % length) / length
                if real:
                    b = int(frac * self.BINS) % self.BINS
                    for k in range(self.BINS):  # tramo con datos mas cercano
                        i = (b + k) % self.BINS
                        if self.n[i]:
                            point = project(self.sx[i] / self.n[i], self.sz[i] / self.n[i])
                            break
                else:
                    point = project(frac)
            if point is None:
                continue
            cars.append(dict(slot_id=car.slot_id, number=_num(car), car_class=_cls(car),
                             x=point[0], y=point[1], pos=getattr(car, "position_in_class", 0),
                             pit=bool(getattr(car, "pitting", False)),
                             focused=car.slot_id == focused_slot, mine=car.slot_id == my_slot))
        return dict(real=real, outline=outline, cars=cars)


# --------------------------------------------------------------- energia
class EnergyTable:
    """Energia virtual (VE) restante y consumo por vuelta de cada coche."""

    def __init__(self):
        self.reset()

    def reset(self, key=None):
        self.key = key
        self.tracks = {}

    def update(self, standings, key=None):
        if key != self.key:
            self.reset(key)
        current = {}
        for car in standings or []:
            if (not getattr(car, "ve_available", False) or getattr(car, "disconnected", False)
                    or getattr(car, "suspended", False) or getattr(car, "in_garage_stall", False)):
                continue
            ve, lap = getattr(car, "ve_fraction", None), getattr(car, "laps_completed", None)
            if not (_finite(ve) and 0 <= ve <= 1 and type(lap) is int and lap >= 0):
                continue
            ident = (car.driver_name, _cls(car), _num(car), getattr(car, "vehicle_name", ""))
            clean = not (getattr(car, "pitting", False) or getattr(car, "under_yellow", False))
            t = self.tracks.get(car.slot_id)
            if (not t or t["ident"] != ident or not clean or not t["clean"]
                    or not 0 <= lap-t["lap"] <= 1 or ve > t["ve"] + .002):
                t = dict(ident=ident, clean=clean, boundary=None, samples=deque(maxlen=3))
            elif lap == t["lap"] + 1:
                if t["boundary"] is not None:
                    used = t["boundary"] - ve
                    if .002 <= used <= .5:
                        t["samples"].append(used)
                    else:
                        t["samples"].clear()
                t["boundary"] = ve
            t.update(lap=lap, ve=ve)
            current[car.slot_id] = t
        self.tracks = current

    def rows(self, standings, car_class=None, limit=10):
        out = []
        for car in standings or []:
            t = self.tracks.get(car.slot_id)
            if t is None or (car_class and _cls(car) != car_class):
                continue
            per_lap = recent_consumption(t["samples"])
            laps_left = t["ve"] / per_lap if per_lap else None
            out.append(dict(slot_id=car.slot_id, number=_num(car), driver_name=car.driver_name,
                            car_class=_cls(car), pos=getattr(car, "position_in_class", 0),
                            ve=round(t["ve"] * 100, 1),
                            per_lap=round(per_lap * 100, 2) if per_lap else None,
                            laps_left=round(laps_left, 1) if laps_left is not None else None,
                            pit=bool(getattr(car, "pitting", False))))
        # Primero quien tendra que parar antes; sin estimacion, al final por VE.
        out.sort(key=lambda r: (r["laps_left"] is None, r["laps_left"] if r["laps_left"] is not None else r["ve"]))
        return out[:limit]


# ------------------------------------------------- evolucion de la diferencia
class GapHistory:
    WINDOW = 240.0

    def __init__(self):
        self.pair = None
        self.samples = deque()

    def update(self, duel, now):
        if not duel:
            return
        pair = (duel["first"]["slot_id"], duel["second"]["slot_id"])
        if pair != self.pair:
            self.pair = pair
            self.samples.clear()
        if self.samples and now - self.samples[-1][0] < 2.0:
            return
        if self.samples and now < self.samples[-1][0]:
            self.samples.clear()
        self.samples.append((now, float(duel["gap"])))
        while self.samples and now - self.samples[0][0] > self.WINDOW:
            self.samples.popleft()

    def snapshot(self, duel):
        if not duel or self.pair != (duel["first"]["slot_id"], duel["second"]["slot_id"]) or len(self.samples) < 2:
            return None
        t0 = self.samples[0][0]
        pts = [(round(t - t0, 1), round(g, 3)) for t, g in self.samples]
        n = len(pts)
        mx = sum(p[0] for p in pts) / n
        my = sum(p[1] for p in pts) / n
        den = sum((p[0] - mx) ** 2 for p in pts)
        slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / den if den else 0.0
        lap = duel["second"].get("last_lap") or duel["first"].get("last_lap") or 0
        per_lap = slope * lap if lap and lap > 0 else None
        if per_lap is None or abs(per_lap) < 0.05 or pts[-1][0] < 20:
            trend = "estable"
        elif per_lap < 0:
            trend = "recorta"
        else:
            trend = "se aleja"
        return dict(points=pts, per_lap=round(per_lap, 2) if per_lap is not None else None, trend=trend)


# ----------------------------------------------------------------- lluvia
RAIN_LABELS = {0: "seco", 1: "llovizna", 2: "lluvia", 3: "lluvia fuerte"}


def _weather_value(session, key, attr):
    # The model also has zero-valued defaults for fields absent from LMU.
    raw = getattr(session, "narrator_conditions", None)
    if isinstance(raw, dict):
        return raw.get(key)
    return getattr(session, attr, None)


class RainWatch:
    """Only for the short OBS alert. Never generate a spoken headline here."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.key = self.last = self.level = self.candidate = self.since = self.event = None

    def update(self, session, now):
        level = rain_level(_weather_value(session, "raining", "raining"))
        if level is None or not _finite(now):
            self.reset()
            return
        key = tuple(getattr(session, field, None) for field in ("track_name", "session", "start_event_time"))
        if key != self.key or self.last is None or not 0 <= now-self.last <= 8:
            self.reset()
            self.key, self.level = key, level
        self.last = now
        if level == self.level:
            self.candidate = None
        elif level != self.candidate:
            self.candidate, self.since = level, now
            self.event = None
        elif now - self.since >= 10:
            old, self.level, self.candidate = self.level, level, None
            self.event = dict(time=now, old=old, new=level, label=RAIN_LABELS[level], starts=level > old)
            return self.event

    def snapshot(self, session, now):
        if self.level is None or not 0 <= now-self.last <= 8:
            return
        rain = _weather_value(session, "raining", "raining")
        wet = _weather_value(session, "averagePathWetness", "average_path_wetness")
        temp = _weather_value(session, "trackTemp", "track_temp")
        recent = self.event if self.event and 0 <= now - self.event["time"] <= 15 else None
        return dict(level=self.level, label=RAIN_LABELS[self.level],
                    raining=round(rain, 2) if valid(rain, 0, 1) else None,
                    wetness=round(wet, 2) if valid(wet, 0, 1) else None,
                    track_temp=round(temp) if valid(temp, -30, 90) else None, alert=recent)


# ------------------------------------------------------- parrilla y podio
CLASS_ORDER = ["Hypercar", "LMP2", "LMP2_ELMS", "LMP3", "GT3", "GTE", "IC"]


def _by_class(standings):
    groups = {}
    for car in standings or []:
        groups.setdefault(_cls(car), []).append(car)
    keys = sorted(groups, key=lambda c: (CLASS_ORDER.index(c) if c in CLASS_ORDER else 99, c))
    return [(k, sorted(groups[k], key=lambda c: getattr(c, "position_in_class", 0) or getattr(c, "position", 999)))
            for k in keys]


def grid(standings, session):
    phase = int(getattr(session, "game_phase", 0) or 0) if session else 0
    label = {1: "VUELTAS DE RECONOCIMIENTO", 2: "PARRILLA", 3: "VUELTA DE FORMACIÓN",
             4: "SALIDA INMINENTE"}.get(phase, "PARRILLA DE SALIDA")
    return dict(phase=phase, label=label,
                track=getattr(session, "track_name", "") if session else "",
                classes=[dict(car_class=cls, cars=[dict(pos=getattr(c, "position", 0),
                                                         pos_in_class=getattr(c, "position_in_class", 0),
                                                         number=_num(c), driver_name=c.driver_name,
                                                         team=getattr(c, "team_name", "") or getattr(c, "vehicle_name", ""))
                                                    for c in cars])
                         for cls, cars in _by_class(standings)])


def podium(standings, session):
    classes = []
    for cls, cars in _by_class(standings):
        fast = [c for c in cars if _finite(getattr(c, "best_lap_time", 0)) and c.best_lap_time > 0]
        fl = min(fast, key=lambda c: c.best_lap_time) if fast else None
        classes.append(dict(car_class=cls,
                            top=[dict(pos=i + 1, number=_num(c), driver_name=c.driver_name,
                                      team=getattr(c, "team_name", "") or getattr(c, "vehicle_name", ""))
                                 for i, c in enumerate(cars[:3])],
                            fastest=dict(driver_name=fl.driver_name, lap=fl.best_lap_time) if fl else None))
    return dict(track=getattr(session, "track_name", "") if session else "", classes=classes)
