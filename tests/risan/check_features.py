import sys, types, time, threading, tempfile
from types import SimpleNamespace as C
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
import services.risan_features as rf
from pathlib import Path
rf.SUMMARY_DIR = Path(tempfile.mkdtemp())
class Settings(dict):
    def set(self, k, v): self[k] = v
bonus_seen = {}
backend = C(settings=Settings(), _schedule_settings_save=lambda: None, last_status="",
            driver_autopilot=C(set_focus_bonus=lambda b: bonus_seen.update(last=b)),
            pinned_car=C(pin=lambda *a: None, unpin=lambda: None, get_pinned_info=lambda: None),
            replay_manager=C(is_replay_active=lambda: False), focus_driver=lambda s: None,
            _incidents_lock=threading.Lock(), _incidents=[], driver_name_for=lambda i: "X", state=None)
from services.championship import Championship
f = rf.RisanFeatures(backend, championship=Championship(Path(tempfile.mkdtemp()) / "c.json"))
def car(slot, name, cls, pic, tbl, best, player=False, pit=False):
    return C(slot_id=slot, driver_name=name, car_class=cls, position_in_class=pic, position=pic, time_behind_leader=tbl,
             laps_behind_leader=0, best_lap_time=best, last_lap_time=best+.3, pitting=pit, is_player=player,
             pit_stop_count=1, team_name="T", display_car_number=str(slot))
standings = [car(50,"Fuoco","Hypercar",1,0,207.4), car(6,"Oscar Risan","Hypercar",2,1.1,207.6,player=True), car(8,"Buemi","Hypercar",3,9,208,pit=True)]
session = C(track_name="Le Mans", session="RACE", game_phase=5, race_completion_percent=50, current_event_time=600)
st = C(session=session, standings=standings, session_time=600, focused=C(slot_id=6), replay_active=False)
f.toggle_my_car(); backend.state = st; f.tick(st)
print("bonus:", bonus_seen["last"], "| mi coche:", f.my_car_name)
x = f.extras(); print("duelo:", x["duel"]["first"]["driver_name"], "vs", x["duel"]["second"]["driver_name"], x["duel"]["gap"])
print("boxes:", x["pits"])
session.game_phase = 8; st.session_time = 900; f.tick(st); time.sleep(0.5)
print(f.summary_status); out = list(rf.SUMMARY_DIR.glob("*.txt")); print(out[0].read_text()[:160])
f.tick(st); time.sleep(0.3); assert len(list(rf.SUMMARY_DIR.glob("*.txt"))) == 1, "only once per race"
f.toggle_my_car(); f.tick(st); assert bonus_seen["last"] == {}
print("OK features")
