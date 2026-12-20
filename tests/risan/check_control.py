import sys, types, time, urllib.request, urllib.error, tempfile, os
SRC = sys.argv[1]
sys.path.insert(0, SRC)
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
for mod in ("requests",):
    try: __import__(mod)
    except ImportError: sys.modules[mod] = types.ModuleType(mod)
import services.remote_control as rcm
rcm.TOKEN_FILE = __import__("pathlib").Path(tempfile.mkdtemp()) / "clave.txt"
from services.remote_control import RemoteControl, load_token
from services.overlay_server_service import OverlayServerService

tok = load_token(rcm.TOKEN_FILE); assert tok == load_token(rcm.TOKEN_FILE), "token persists"
rc = RemoteControl(tok)
calls = []
rc.register("director", "Director", lambda: calls.append("director"))
rc.register("camara-capo", "Capo", lambda: calls.append("capo"))
srv = OverlayServerService(port=18081)
srv.control_handler = rc.handle
srv.start(); time.sleep(0.3)
def get(path, method="GET"):
    req = urllib.request.Request("http://127.0.0.1:18081" + path, method=method, data=b"" if method == "POST" else None)
    try:
        with urllib.request.urlopen(req) as r: return r.status, r.read().decode()
    except urllib.error.HTTPError as e: return e.code, e.read().decode()
print(get(f"/control/director?k={tok}"))
print(get(f"/control/camara-capo?k={tok}", "POST"))
print(get("/control/director?k=mala"))
print(get("/control/director"))
print(get(f"/control/noexiste?k={tok}"))
print(get("/health"))
assert calls == [], "nothing runs on HTTP thread"
rc.drain()
print("ejecutadas:", calls)
assert calls == ["director", "capo"]
print(rc.url("director"))
srv.stop()
print("OK control")
