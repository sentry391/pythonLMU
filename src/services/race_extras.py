"""Datos para los overlays Risan: mapa del circuito, energia (VE), evolucion de
la diferencia, lluvia, parrilla de salida y podio. Solo lectura, sin
dependencias externas; todo se calcula con la clasificacion que ya existe.
"""
import math
from collections import deque
from statistics import median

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

    def update(self, standings, track_length, key=None):
        if key != self.key:
            self.reset(key)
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
            if self.n[b] < 25:
                self.n[b] += 1
                self.sx[b] += x
                self.sz[b] += z
            else:  # media movil: el trazado se ajusta si cambia
                self.sx[b] += x - self.sx[b] / self.n[b]
                self.sz[b] += z - self.sz[b] / self.n[b]

    def coverage(self):
        return sum(1 for c in self.n if c) / self.BINS

    def snapshot(self, standings, track_length, focused_slot=None, my_slot=None):
        """Devuelve el trazado y los coches en coordenadas 0..1000."""
        length = track_length if _finite(track_length) and track_length > 100 else self.max_dist
        pts = [(self.sx[i] / self.n[i], self.sz[i] / self.n[i]) for i in range(self.BINS) if self.n[i]]
        real = self.coverage() >= 0.6 and len(pts) >= 20
        cars = []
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
        for car in standings or []:
            dist = getattr(car, "lap_distance", None)
            pos = getattr(car, "car_position", None)
            point = None
            if real and pos is not None and _finite(getattr(pos, "x", None)) and not (pos.x == 0 and pos.z == 0):
                point = norm(pos.x, pos.z)
            elif length > 100 and _finite(dist):
                frac = (dist % length) / length
                if real:
                    b = int(frac * self.BINS) % self.BINS
                    for k in range(self.BINS):  # tramo con datos mas cercano
                        i = (b + k) % self.BINS
                        if self.n[i]:
                            point = norm(self.sx[i] / self.n[i], self.sz[i] / self.n[i])
                            break
                else:
                    point = circle(frac)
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
        for car in standings or []:
            if not getattr(car, "ve_available", False):
                continue
            ve, lap = getattr(car, "ve_fraction", None), getattr(car, "laps_completed", None)
            if not (_finite(ve) and 0 <= ve <= 1 and isinstance(lap, int)):
                continue
            t = self.tracks.get(car.slot_id)
            if t is None or lap < t["lap"] or ve > t["ve"] + 0.02:
                # nuevo coche, sesion reiniciada o recarga en boxes
                t = dict(lap=lap, ve=ve, boundary=None, samples=deque(maxlen=3))
                self.tracks[car.slot_id] = t
            elif lap == t["lap"] + 1:
                if t["boundary"] is not None:
                    used = t["boundary"] - ve
                    if 0.002 <= used <= 0.5 and not getattr(car, "pitting", False):
                        t["samples"].append(used)
                t["boundary"] = ve
                t["lap"] = lap
            elif lap > t["lap"] + 1:
                t.update(lap=lap, boundary=ve)
                t["samples"].clear()
            t["ve"] = ve

    def rows(self, standings, car_class=None, limit=10):
        out = []
        for car in standings or []:
            t = self.tracks.get(car.slot_id)
            if t is None or (car_class and _cls(car) != car_class):
                continue
            per_lap = median(t["samples"]) if len(t["samples"]) >= 2 else None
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


def rain_level(raining):
    if not _finite(raining) or raining < 0.05:
        return 0
    if raining < 0.3:
        return 1
    if raining < 0.7:
        return 2
    return 3


class RainWatch:
    """Avisa cuando cambia la lluvia (estable 10 s para no parpadear)."""

    def __init__(self):
        self.level = None
        self.candidate = None
        self.since = 0.0
        self.event = None

    def update(self, session, now):
        if session is None:
            return None
        raining = getattr(session, "raining", 0.0)
        level = rain_level(raining)
        if self.level is None:
            self.level = level
            return None
        if level == self.level:
            self.candidate = None
            return None
        if level != self.candidate:
            self.candidate, self.since = level, now
            return None
        if now - self.since >= 10.0 or now < self.since:
            old, self.level, self.candidate = self.level, level, None
            self.event = dict(time=now, old=old, new=level, label=RAIN_LABELS[level],
                              starts=level > old, raining=round(float(raining or 0), 2),
                              wetness=round(float(getattr(session, "average_path_wetness", 0) or 0), 2))
            return self.event
        return None

    def snapshot(self, session, now):
        level = self.level if self.level is not None else rain_level(getattr(session, "raining", 0) if session else 0)
        recent = self.event if self.event and 0 <= now - self.event["time"] <= 15 else None
        return dict(level=level, label=RAIN_LABELS[level],
                    raining=round(float(getattr(session, "raining", 0) or 0), 2) if session else 0,
                    wetness=round(float(getattr(session, "average_path_wetness", 0) or 0), 2) if session else 0,
                    track_temp=round(float(getattr(session, "track_temp", 0) or 0)) if session else None,
                    alert=recent)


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
