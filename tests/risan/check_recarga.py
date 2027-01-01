import sys, types, time
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
from services.overlay_server_service import OverlayServerService
import shutil
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("OMITIDA: falta playwright (navegador de pruebas)"); sys.exit(0)
CHROME = next((c for c in (shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chrome")) if c), None)
if CHROME is None:
    print("OMITIDA: no hay Chrome/Chromium"); sys.exit(0)
s1 = OverlayServerService(port=18097); s1.start()
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME)
    pg = br.new_page(); navs = []
    pg.on("framenavigated", lambda f: navs.append(f.url))
    pg.on("pageerror", lambda e: print("ERR", e))
    pg.goto("http://127.0.0.1:18097/standings.html"); time.sleep(3)
    print("antes:", pg.evaluate("fetch('/api/hidden').then(r=>r.text())"))
    s1.stop(); time.sleep(4)
    s2 = OverlayServerService(port=18097); s2._handler._cache.clear(); s2.start(); time.sleep(1)
    print("despues:", pg.evaluate("fetch('/api/hidden').then(r=>r.text())"))
    time.sleep(5)
    print("navegaciones:", len(navs), "(2 = se recargo sola)"); assert len(navs) == 2
    br.close(); s2.stop()
print("OK recarga automatica")
