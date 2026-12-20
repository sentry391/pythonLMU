import sys; sys.path.insert(0, sys.argv[1])
from types import SimpleNamespace as C
from services.race_story import RaceStory, duel_for, my_car_bonus, build_summary
def car(slot, name, cls, pic, tbl, best, pit=False, player=False, laps_b=0, team="Equipo"):
    return C(slot_id=slot, driver_name=name, car_class=cls, position_in_class=pic, position=pic,
             time_behind_leader=tbl, laps_behind_leader=laps_b, best_lap_time=best, last_lap_time=best+0.5,
             pitting=pit, is_player=player, pit_stop_count=0, team_name=team, display_car_number=str(slot))
rs = RaceStory()
s1 = [car(50,"Fuoco","Hypercar",1,0,207.4), car(6,"Estre","Hypercar",2,1.2,207.6, player=True), car(8,"Buemi","Hypercar",3,3.9,207.9),
      car(92,"Serra","GT3",1,190,238.8), car(46,"Rossi","GT3",2,191.9,238.9)]
print(rs.update(s1, 100, "lm"))
s2 = [car(6,"Estre","Hypercar",1,0,207.2, player=True), car(50,"Fuoco","Hypercar",2,0.8,207.4), car(8,"Buemi","Hypercar",3,3.9,207.9, pit=True),
      car(92,"Serra","GT3",1,190,238.8), car(46,"Rossi","GT3",2,191.9,238.9)]
ev = rs.update(s2, 160, "lm"); print([ (e.kind, e.driver_name, e.detail) for e in ev])
s2[2].pitting=False; ev = rs.update(s2, 190, "lm"); print([(e.kind, round(e.detail["pit_time"])) for e in ev])
print("duelo:", duel_for(50, s2))
print("mi coche:", my_car_bonus(s2)[0])
s2b = list(s2); s2b[1] = car(50,"Fuoco","Hypercar",2,0.8,207.4, laps_b=1)
print("doblado -> sin rival:", my_car_bonus(s2b)[0])
inc = [C(game_time=150, driver_name="Calado", description="Trompo en Tertre Rouge")]
t, txt = build_summary(s2, C(track_name="Circuit de la Sarthe", session="Carrera"), rs.snapshot(), inc, "17/12/2026 00:30")
print(t); print(txt)
