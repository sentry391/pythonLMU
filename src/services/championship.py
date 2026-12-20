"""Campeonato propio - Risan Apps.

Suma puntos por clase entre carreras. Se guarda en config/campeonato.json.
Cada carrera se apunta una sola vez (por circuito, sesion y hora de inicio)
y la ultima se puede deshacer.
"""
import json
import threading
from datetime import datetime
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "config" / "campeonato.json"
DEFAULT_POINTS = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1]


def _cls(car):
    value = getattr(car, "car_class", "") or ""
    return str(getattr(value, "value", value) or "?")


class Championship:
    def __init__(self, path=FILE):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.data = self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("races"), list):
                data.setdefault("name", "Campeonato Risan Apps")
                data.setdefault("enabled", False)
                data.setdefault("points", list(DEFAULT_POINTS))
                data.setdefault("fastest_lap_point", 1)
                return data
        except (OSError, ValueError):
            pass
        return dict(name="Campeonato Risan Apps", enabled=False, points=list(DEFAULT_POINTS),
                    fastest_lap_point=1, races=[])

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # ------------------------------------------------------------ ajustes
    @property
    def enabled(self):
        return bool(self.data.get("enabled"))

    def set_enabled(self, value):
        with self._lock:
            self.data["enabled"] = bool(value)
            self._save()

    def set_name(self, name):
        with self._lock:
            self.data["name"] = (str(name).strip() or "Campeonato Risan Apps")[:60]
            self._save()

    def new(self, name=None):
        with self._lock:
            self.data["races"] = []
            if name:
                self.data["name"] = str(name)[:60]
            self._save()

    # ------------------------------------------------------------ carreras
    def add_race(self, standings, session, race_key):
        """Apunta una carrera terminada. Devuelve False si ya estaba apuntada."""
        points = self.data.get("points") or DEFAULT_POINTS
        fl_point = int(self.data.get("fastest_lap_point", 1) or 0)
        with self._lock:
            if any(r.get("key") == race_key for r in self.data["races"]):
                return False
            by_class = {}
            for car in standings or []:
                by_class.setdefault(_cls(car), []).append(car)
            results = []
            for cls, cars in by_class.items():
                cars = sorted(cars, key=lambda c: getattr(c, "position_in_class", 0) or 999)
                fast = [c for c in cars if (getattr(c, "best_lap_time", 0) or 0) > 0]
                fl = min(fast, key=lambda c: c.best_lap_time).driver_name if fast else None
                for i, car in enumerate(cars):
                    pts = points[i] if i < len(points) else 0
                    got_fl = car.driver_name == fl
                    if got_fl and i < 10:  # punto extra solo si puntua
                        pts += fl_point
                    results.append(dict(driver=car.driver_name, car_class=cls, pos=i + 1,
                                        points=pts, fastest_lap=got_fl,
                                        team=getattr(car, "team_name", "") or ""))
            self.data["races"].append(dict(key=race_key, track=getattr(session, "track_name", "") or "",
                                           date=datetime.now().strftime("%d/%m/%Y"), results=results))
            self._save()
            return True

    def undo_last(self):
        with self._lock:
            if not self.data["races"]:
                return None
            race = self.data["races"].pop()
            self._save()
            return race.get("track")

    # ------------------------------------------------------------ tabla
    def standings(self):
        table = {}
        for r_index, race in enumerate(self.data["races"]):
            for row in race["results"]:
                key = (row["car_class"], row["driver"])
                entry = table.setdefault(key, dict(driver=row["driver"], car_class=row["car_class"],
                                                   team=row.get("team", ""), points=0, wins=0,
                                                   podiums=0, races=0, results=[]))
                entry["points"] += row["points"]
                entry["wins"] += row["pos"] == 1
                entry["podiums"] += row["pos"] <= 3
                entry["races"] += 1
                entry["results"].append(row["pos"])
        classes = {}
        for entry in table.values():
            classes.setdefault(entry["car_class"], []).append(entry)
        order = ["Hypercar", "LMP2", "LMP2_ELMS", "LMP3", "GT3", "GTE", "IC"]
        out = []
        for cls in sorted(classes, key=lambda c: (order.index(c) if c in order else 99, c)):
            rows = sorted(classes[cls], key=lambda e: (-e["points"], -e["wins"], -e["podiums"], e["driver"]))
            for i, e in enumerate(rows):
                e["pos"] = i + 1
            out.append(dict(car_class=cls, rows=rows))
        return dict(name=self.data.get("name", ""), races=len(self.data["races"]),
                    last_track=self.data["races"][-1]["track"] if self.data["races"] else "",
                    classes=out)
