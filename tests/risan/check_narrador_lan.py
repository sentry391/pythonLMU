"""El texto del narrador se puede abrir desde el OBS de otro PC si la red local está activada."""
import sys, os, types, socket, json, urllib.request, tempfile
SRC = sys.argv[1]; sys.path.insert(0, SRC)
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
from narrador_lmu.embedded import EmbeddedNarrator
def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.1.1", 9)); return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
for host, expect_lan in (("127.0.0.1", False), ("0.0.0.0", True)):
    os.environ["LMU_NARRATOR_HOST"] = host
    n = EmbeddedNarrator(lambda: None, settings_path=os.path.join(tempfile.mkdtemp(), "s.json"))
    n.start()
    try:
        bound = n.server.server_address[0]
        assert bound == host, bound
        ip = lan_ip()
        if ip and ip != "127.0.0.1":
            try:
                with urllib.request.urlopen(f"http://{ip}:8765/api/state", timeout=2) as r:
                    ok = r.status == 200 and "status" in json.loads(r.read())
            except OSError:
                ok = False
            assert ok == expect_lan, (host, ok)
            print(f"{host}: desde {ip} ->", "se ve" if ok else "no se ve")
        with urllib.request.urlopen("http://127.0.0.1:8765/overlay", timeout=2) as r:
            assert r.status == 200
    finally:
        n.stop()
print("OK narrador en red local")

# --- Marcar la casilla con el programa abierto: se aplica sin reiniciar ---
import time, threading
from types import SimpleNamespace
os.environ["LMU_NARRATOR_HOST"] = "127.0.0.1"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
from services.embedded_narrator_service import EmbeddedNarratorService
from services.overlay_server_service import OverlayServerService as OverlayServer
import services.risan_features as rf
class Settings(dict):
    def set(self, k, v): self[k] = v
    def save(self): return True
svc = EmbeddedNarratorService()
srv = OverlayServer(port=18081); srv.narrator_provider = lambda: None
b = SimpleNamespace(settings=Settings(), _schedule_settings_save=lambda: None, overlay_server=srv, embedded_narrator=svc)
b.set_narrator_enabled = lambda on: svc.request_enabled(srv.narrator_provider, on)
srv.start()
svc.start(srv.narrator_provider, True)
for _ in range(100):
    if svc.runtime is not None: break
    time.sleep(.05)
feat = rf.RisanFeatures.__new__(rf.RisanFeatures); feat.b = b
assert not feat.narrator_lan_active()
feat.set_allow_lan(True)
for _ in range(200):
    if feat.lan_status: break
    time.sleep(.05)
print("svc:", svc._state, svc._error, svc.runtime); print("estado:", feat.lan_status, "| overlays:", srv._host, "| narrador en red:", feat.narrator_lan_active())
assert feat.lan_status == "Red local activada" and srv._host == "0.0.0.0" and feat.narrator_lan_active()
ip = lan_ip()
if ip:
    with urllib.request.urlopen(f"http://{ip}:8765/overlay", timeout=2) as r: assert r.status == 200
    with urllib.request.urlopen(f"http://{ip}:{srv._port}/standings.html", timeout=2) as r: assert r.status == 200
    print("desde", ip, "se ven el narrador y los overlays")
feat.lan_status = ""; feat.set_allow_lan(False)
for _ in range(200):
    if feat.lan_status: break
    time.sleep(.05)
assert not feat.narrator_lan_active() and srv._host == "127.0.0.1"
svc.stop(); srv.stop()
print("OK casilla aplicada al momento")
