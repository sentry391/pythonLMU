"""Botones de mejor piloto por clase, también GTE e Innovative Car."""
import sys, types
from types import SimpleNamespace as C
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
for name in ("imgui_bundle",):
    m = types.ModuleType(name); m.imgui = C(); m.hello_imgui = C(); sys.modules[name] = m
class _R:
    def __init__(self, *a, **k): pass
    def __getattr__(self, n): return lambda *a, **k: None
shm = types.ModuleType("sharedmemory.lmu_shared_memory_reader"); shm.LMUSharedMemoryReader = shm.MockSharedMemoryReader = _R
sys.modules["sharedmemory.lmu_shared_memory_reader"] = shm
import main_imgui as M
b = M.BroadcastBackend.__new__(M.BroadcastBackend)
focused = []
b.focus_driver = lambda slot: focused.append(slot) or True
b._director_enabled = lambda: True
cand = lambda s, n, c: C(slot_id=s, driver_name=n, car_class=c)
b.driver_autopilot = C(_last_focus_slot=1, get_top_candidates_with_score=lambda: [
    cand(2, "Hyper B", "Hypercar"), cand(7, "Inno", "Innovative"), cand(5, "Ferrari GTE", "LMGTE"), cand(4, "Elms P2", "LMP2_ELMS")])
car = lambda s, n, c, p: C(slot_id=s, driver_name=n, car_class=c, position=p)
b.state = C(focused=C(car_class_raw="Hypercar"), standings=[car(9, "Garage 56", "IC", 30)])
b.last_status = ""
for cls, slot in (("Innovative", 7), ("GTE", 5), ("LMP2", 4), (None, 2)):
    focused.clear(); b.switch_to_best_in_class(cls)
    print(cls, "->", b.last_status); assert focused == [slot], (cls, focused)
b.driver_autopilot.get_top_candidates_with_score = lambda: []
focused.clear(); b.switch_to_best_in_class("Innovative"); print("sin candidatos ->", b.last_status); assert focused == [9]
print("OK mejor de clase")
