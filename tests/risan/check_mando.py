import sys, types, time, tempfile
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
for m in ("requests",):
    try: __import__(m)
    except ImportError: sys.modules[m] = types.ModuleType(m)
import services.remote_control as rcm
rcm.TOKEN_FILE = __import__("pathlib").Path(tempfile.mkdtemp()) / "k.txt"
from services.remote_control import RemoteControl
from services.overlay_server_service import OverlayServerService
import shutil
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("OMITIDA: falta playwright (navegador de pruebas)"); sys.exit(0)
CHROME = next((c for c in (shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chrome")) if c), None)
if CHROME is None:
    print("OMITIDA: no hay Chrome/Chromium"); sys.exit(0)
rc = RemoteControl(); calls = []
for n, l in [("director","Director automático ON/OFF"),("siguiente","Siguiente piloto"),("repetir-incidente","Repetir último incidente"),("podio","Podio ON/OFF"),("extra-x","Acción nueva")]:
    rc.register(n, l, lambda n=n: calls.append(n))
srv = OverlayServerService(port=18082); srv.control_handler = rc.handle; srv.start(); time.sleep(0.3)
srv.update_session({"track_name": "Spa", "replay_active": False})
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME)
    pg = b.new_page(viewport={"width":390,"height":700}, device_scale_factor=2); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(f"http://127.0.0.1:18082/mando.html?k={rc.token}"); pg.wait_for_timeout(1200)
    pg.click("text=Director automático ON/OFF"); pg.click("text=Repetir último incidente"); pg.click("text=Acción nueva"); pg.wait_for_timeout(600)
    print("mensaje:", pg.inner_text("#msg"), "| estado:", pg.inner_text("#state"))
    pg2 = b.new_page(); pg2.goto("http://127.0.0.1:18082/mando.html?k=mala"); pg2.wait_for_timeout(800); print("clave mala:", pg2.inner_text("#msg"))
    b.close()
rc.drain(); print("ejecutadas:", calls, "| errores JS:", errs or "ninguno")
assert calls == ["director", "repetir-incidente", "extra-x"]
srv.stop(); print("OK mando")
