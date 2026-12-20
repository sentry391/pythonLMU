"""Modo piloto: mientras conduces no se manda ninguna orden a LMU."""
import sys, os, types, tempfile, time
SRC = sys.argv[1]
work = tempfile.mkdtemp(); os.chdir(work); os.environ["LOCALAPPDATA"] = work; os.environ["APPDATA"] = work
sys.path.insert(0, SRC); sys.path.insert(0, os.path.dirname(SRC))
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
m = types.ModuleType("imgui_bundle"); m.imgui = types.SimpleNamespace(); m.hello_imgui = types.SimpleNamespace(); sys.modules["imgui_bundle"] = m
class _R:
    is_connected = False
    def __init__(self, *a, **k): pass
    def connect(self, *a, **k): return False
    def __getattr__(self, n): return lambda *a, **k: None
shm = types.ModuleType("sharedmemory.lmu_shared_memory_reader"); shm.LMUSharedMemoryReader = shm.MockSharedMemoryReader = _R
sys.modules["sharedmemory.lmu_shared_memory_reader"] = shm

# 1) Cliente de LMU: nada de escrituras, solo lecturas; salir de repeticion si se permite
from services.lmu_client import LmuClient
class Resp:
    def __init__(self, text="", code=200): self.text, self.status_code = text, code
    def json(self): return {}
class Session:
    def __init__(self): self.calls, self.replay = [], "false"
    def get(self, url, **k):
        self.calls.append(("GET", url)); return Resp(self.replay if "isActive" in url else "5")
    def put(self, url, **k): self.calls.append(("PUT", url)); return Resp()
    def post(self, url, **k): self.calls.append(("POST", url)); return Resp()
    def request(self, method, url, **k): self.calls.append((method, url)); return Resp()
c = LmuClient(); c._session = Session()
LmuClient.commands_blocked = True
try:
    assert c.focus_driver(3) is False
    assert c.change_camera("PILOTO") is False
    assert c.set_replay_time(100.0) is False
    assert c.toggle_replay_active() is False          # no entra en repeticion
    assert c.hide_ingame_panels(True) is False
    assert c.get_current_focused() == 5               # leer si
    c._session.replay = "true"
    assert c.toggle_replay_active() is True           # salir de una repeticion si
    writes = [x for x in c._session.calls if x[0] != "GET"]
    assert writes == [("POST", "http://localhost:6397/rest/replay/toggleactive")], writes
finally:
    LmuClient.commands_blocked = False
assert c.focus_driver(3) is True
print("cliente: bloquea camaras, coche, repeticiones y paneles; deja leer y salir de repeticion")

# 2) Programa real (datos de prueba): entrar y salir del modo piloto
import main_imgui as M
b = M.BroadcastBackend(mock=True)
b.start(); time.sleep(1.5)
req = b.runtime_preferences.requested
b.runtime_preferences.request("director_driver_requested", True)
b.runtime_preferences.request("director_camera_requested", True)
cfg = b.replay_manager.get_config(); cfg.auto_replay_enabled = True
b.toggle_driving_mode()
assert b.driving_mode and LmuClient.commands_blocked
assert not req["director_driver_requested"] and not req["director_camera_requested"]
assert cfg.auto_replay_enabled is False
b.toggle_director(); assert "Modo piloto" in b.last_status and not req["director_driver_requested"]
b.remote_control.submit("modo-piloto") if hasattr(b.remote_control, "submit") else b.toggle_driving_mode()
b.remote_control.drain()
assert not b.driving_mode and not LmuClient.commands_blocked
assert req["director_driver_requested"] and req["director_camera_requested"] and cfg.auto_replay_enabled
print("programa:", b.last_status)
b.stop(); print("OK modo piloto")

# 3) Overlays y narrador ocultos en modo piloto
import json, urllib.request
from narrador_lmu import narrador
b2 = M.BroadcastBackend(mock=True); b2.start(); time.sleep(1.0)
port = b2.overlay_server.port
get = lambda p: json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}{p}", timeout=3).read())
assert get("/api/hidden")["hidden"] is False
b2.toggle_driving_mode()
assert get("/api/hidden")["hidden"] is True and narrador.PAUSED is True
srv = narrador.ThreadingHTTPServer(("127.0.0.1", 0), narrador.Handler); srv.source_mode = "test"
import threading; threading.Thread(target=srv.serve_forever, daemon=True).start()
st = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/state", timeout=3).read())
assert st["status"] == "hidden", st
b2.toggle_driving_mode()
assert get("/api/hidden")["hidden"] is False and narrador.PAUSED is False
srv.shutdown(); b2.stop()
js = open(os.path.join(SRC, "overlays_web", "app.js"), encoding="utf-8").read()
assert "/api/hidden" in js
print("OK overlays y narrador ocultos en modo piloto")
