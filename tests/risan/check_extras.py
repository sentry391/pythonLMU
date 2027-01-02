import sys, math
from types import SimpleNamespace as C
sys.path.insert(0, sys.argv[1])
from services.race_extras import TrackMap, EnergyTable, GapHistory, RainWatch, grid, podium, session_finished, leader_finished
L = 5000.0
def car(slot, dist, cls="Hypercar", pic=1, ve=None, lap=10, pit=False, pos=True):
    a = dist / L * 2 * math.pi
    p = C(x=800*math.cos(a), y=0, z=400*math.sin(a)) if pos else None
    return C(slot_id=slot, driver_name=f"P{slot}", car_class=cls, position=pic, position_in_class=pic, lap_distance=dist,
             car_position=p, pitting=pit, ve_available=ve is not None, ve_fraction=ve if ve is not None else 0.0,
             laps_completed=lap, best_lap_time=200+slot, team_name="T", display_car_number=str(slot), finish_status="")
tm = TrackMap()
for step in range(120):
    tm.update([car(i, (i*250 + step*61.7) % L) for i in range(20)], L, "k")
snap = tm.snapshot([car(1, 1000), car(2, 2500, pit=True)], L, focused_slot=1)
print("cobertura", round(tm.coverage(), 2), "real", snap["real"], "puntos", len(snap["outline"]), "coches", [(c["slot_id"], c["x"], c["y"], c["pit"]) for c in snap["cars"]])
assert snap["real"] and all(0 <= v <= 1000 for p in snap["outline"] for v in p)
# sin coordenadas -> circulo
tm2 = TrackMap(); s2 = tm2.snapshot([car(1, 1250, pos=False)], L); print("sin GPS:", s2["real"], s2["cars"][0]["x"], s2["cars"][0]["y"])
assert not s2["real"] and s2["cars"]
# energia: coche 7 gasta 5%/vuelta, coche 8 gasta 8%/vuelta
et = EnergyTable()
for lap in range(10, 15):
    et.update([car(7, 0, ve=0.9-0.05*(lap-10), lap=lap), car(8, 0, ve=0.9-0.08*(lap-10), lap=lap), car(92, 0, cls="GT3", ve=0.5, lap=lap)], "k")
rows = et.rows([car(7,0), car(8,0), car(92,0,cls="GT3")], "Hypercar")
print("energia:", [(r["slot_id"], r["ve"], r["per_lap"], r["laps_left"]) for r in rows])
assert rows[0]["slot_id"] == 8 and abs(rows[0]["per_lap"] - 8) < .01
et.update([car(8, 0, ve=1.0, lap=15)], "k"); print("tras repostar:", et.rows([car(8,0)])[0]["laps_left"])
# gap: el segundo recorta 0.1 s cada 10 s, vuelta de 200 s -> -2 s/vuelta
gh = GapHistory()
for t in range(0, 60, 2):
    gh.update(dict(first=dict(slot_id=1, last_lap=200), second=dict(slot_id=2, last_lap=200), gap=2.0-0.01*t), 1000+t)
s = gh.snapshot(dict(first=dict(slot_id=1, last_lap=200), second=dict(slot_id=2, last_lap=200), gap=1.4))
print("gap:", s["trend"], s["per_lap"], len(s["points"]))
assert s["trend"] == "recorta" and abs(s["per_lap"] + 2.0) < 0.05
# lluvia
rw = RainWatch(); sess = C(raining=0.0, average_path_wetness=0, track_temp=30)
rw.update(sess, 0); sess.raining = 0.4
print([rw.update(sess, t) for t in (1, 5, 12)][-1])
assert rw.snapshot(sess, 13)["alert"]["label"] == "lluvia"
# parrilla / podio / fin
st = [car(1, 0, pic=1), car(2, 0, pic=2), car(92, 0, cls="GT3", pic=1)]
print(grid(st, C(game_phase=3, track_name="Spa"))["label"], [c["car_class"] for c in podium(st, C(track_name="Spa"))["classes"]])
print("fin fase 8:", session_finished(C(game_phase=8)), "| fase 5:", session_finished(C(game_phase=5)))
st[0].finish_status = "FSTAT_FINISHED"; print("lider terminado:", leader_finished(st), session_finished(C(game_phase=5), st, 100, 300))
print("OK extras")

# Reuse only the outline. Cars, focus and pit status remain live.
cached = tm.snapshot([car(1,1000)], L)
moved = tm.snapshot([car(1,2000,pit=True)], L, focused_slot=1)
assert cached["outline"] is moved["outline"]
assert moved["cars"][0]["focused"] and moved["cars"][0]["pit"]
assert moved["cars"][0]["x"] != cached["cars"][0]["x"]
for _ in range(10):
    tm.update([car(1,2000)], L, "k")
assert tm.snapshot([],L)["outline"] is not cached["outline"]
tm.update([], L, "new-session")
assert not tm.snapshot([], L)["real"]
