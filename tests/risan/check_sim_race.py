import os
"""Carrera simulada que pasa por RisanFeatures real. Uso: sim_race.py SRC OUT_JSON"""
import sys, types, math, json, tempfile, threading, time
from types import SimpleNamespace as C
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
from pathlib import Path
import services.risan_features as rf
from services.championship import Championship
rf.SUMMARY_DIR = Path(tempfile.mkdtemp())
class Settings(dict):
    def set(self, k, v): self[k] = v
pins = []
class Pinned:
    info = None
    def pin(self, s, n, d): self.info = (s, n, d); pins.append(("pin", s))
    def unpin(self): pins.append(("unpin", self.info[0] if self.info else None)); self.info = None
    def get_pinned_info(self): return self.info
focus = []
backend = C(settings=Settings(), _schedule_settings_save=lambda: None, last_status="",
            driver_autopilot=C(set_focus_bonus=lambda b: None), pinned_car=Pinned(),
            replay_manager=C(is_replay_active=lambda: False), focus_driver=focus.append,
            _incidents_lock=threading.Lock(), _incidents=[], driver_name_for=lambda i: "X", state=None)
champ = Championship(Path(tempfile.mkdtemp()) / "c.json"); champ.set_enabled(True)
f = rf.RisanFeatures(backend, championship=champ)
f.toggle_my_car(); f.toggle_chat_vote()
L = 13626.0
DRIVERS = [(50,"A. Fuoco","Hypercar",208.0,False),(6,"K. Estre","Hypercar",208.2,False),(8,"S. Buemi","Hypercar",208.5,False),
           (2,"E. Bamber","Hypercar",209.0,False),(7,"Oscar Risan","Hypercar",208.4,True),(22,"R. Rast","LMP2",215.0,False),
           (28,"J. Kubica","LMP2",215.4,False),(92,"M. Serra","GT3",238.5,False),(46,"V. Rossi","GT3",238.9,False),(81,"C. Eastwood","GT3",239.3,False)]
def shape(d):  # trazado con forma de circuito (no un circulo)
    a = d / L * 2 * math.pi
    r = 1 + 0.35 * math.sin(3 * a) + 0.15 * math.cos(5 * a)
    return C(x=1200 * r * math.cos(a), y=0, z=700 * r * math.sin(a))
def standings(t, phase):
    out = []
    for i, (slot, name, cls, lap_t, me) in enumerate(DRIVERS):
        speed = L / lap_t
        if slot == 6: speed *= 1.004  # Estre recorta a Fuoco
        dist_total = max(0.0, t - 60) * speed - i * 140
        laps = int(dist_total // L) if dist_total > 0 else 0
        d = dist_total % L
        pit = slot == 8 and 400 < t < 440
        ve = max(0.05, 0.95 - (dist_total / L) * (0.075 if cls == "Hypercar" else 0.06) - (0.02 if slot == 7 else 0))
        out.append(C(slot_id=slot, driver_name=name, car_class=cls, lap_distance=d, laps_completed=laps,
                     car_position=shape(d), pitting=pit, is_player=me, ve_available=cls != "LMP2", ve_fraction=ve,
                     best_lap_time=lap_t if laps > 0 else 0, last_lap_time=lap_t + 0.3, pit_stop_count=int(pit),
                     team_name="Equipo " + name.split()[-1], display_car_number=str(slot), finish_status="",
                     _dist=dist_total))
    for cls in {c.car_class for c in out}:
        same = sorted([c for c in out if c.car_class == cls], key=lambda c: -c._dist)
        for j, c in enumerate(same): c.position_in_class = j + 1
    allc = sorted(out, key=lambda c: -c._dist)
    lead = allc[0]
    for j, c in enumerate(allc):
        c.position = j + 1
        speed = L / 210
        c.time_behind_leader = max(0.0, (lead._dist - c._dist) / speed); c.laps_behind_leader = int((lead._dist - c._dist) // L)
    return out
session = C(track_name="Circuit de la Sarthe", session="RACE", game_phase=3, lap_distance=L, raining=0.0,
           average_path_wetness=0.0, track_temp=31, start_event_time=0, race_completion_percent=0, current_event_time=0)
snap = {}
for t in range(0, 900, 2):
    session.game_phase = 3 if t < 50 else 4 if t < 60 else 5
    if t >= 600: session.raining = 0.45; session.average_path_wetness = 0.3
    session.current_event_time = t
    st_list = standings(t, session.game_phase)
    if t == 40: snap["grid"] = None
    focused = next(c for c in st_list if c.slot_id == 6)
    st = C(session=session, standings=st_list, session_time=t, focused=focused, replay_active=False)
    backend.state = st
    if t == 300:
        for u, n in [("a","7"),("b","7"),("c","50")]: f.vote.on_message(u, "!sigue " + n, now=time.monotonic(), badges={"subscriber"})
        f.vote._opened -= 60
    f.tick(st)
    if t == 40: snap["grid_phase"] = f.extras()["grid"]
    if t == 300: snap["vote_after"] = f.extras()["vote"]
    if t == 420: snap["pits"] = f.extras()["pits"]
    if t == 620: snap["rain_alert"] = f.extras()["rain"]
session.game_phase = 8; f.tick(st); time.sleep(0.3)
ex = f.extras()
json.dump(dict(ex, grid=snap["grid_phase"], pits=snap["pits"], rain=snap["rain_alert"]), open(sys.argv[2] if len(sys.argv) > 2 else os.devnull, "w"), default=str)
print("mapa real:", ex["map"]["real"], len(ex["map"]["outline"]), "coches", len(ex["map"]["cars"]))
print("energía top:", [(r["number"], r["ve"], r["laps_left"]) for r in ex["energy"] if r["car_class"] == "Hypercar"][:3])
print("duelo:", ex["duel"]["first"]["driver_name"], "vs", ex["duel"]["second"]["driver_name"], ex["duel"]["gap"], "| tendencia:", ex["gap_history"]["trend"], ex["gap_history"]["per_lap"])
print("parrilla:", snap["grid_phase"]["label"], [c["car_class"] for c in snap["grid_phase"]["classes"]])
print("voto:", snap["vote_after"]["winner"], "| ancla:", pins, "| foco:", focus)
print("boxes:", [(p["number"], p["state"], p["seconds"]) for p in snap["pits"]])
print("lluvia:", snap["rain_alert"]["alert"])
print("podio:", [(c["car_class"], [r["driver_name"] for r in c["top"]]) for c in ex["podium"]["classes"]])
print("campeonato:", [(k["car_class"], [(r["driver"], r["points"]) for r in k["rows"][:3]]) for k in ex["championship"]["classes"]])
print("resumen:", f.summary_status)
assert ex["map"]["real"] and ex["podium"] and ex["championship"]["races"] == 1 and snap["vote_after"]["winner"]["number"] == "7"
assert ("pin", 7) in pins and snap["rain_alert"]["alert"]["label"] == "lluvia" and f.summary_status.startswith("Resumen automático")
f.tick(st); assert f.championship.standings()["races"] == 1, "solo una vez"
print("OK carrera simulada")
