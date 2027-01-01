"""Arranca el BroadcastBackend real con datos de prueba (modo interno --mock) sin ventana."""
import sys, types, os, tempfile, time, json, urllib.request
SRC = sys.argv[1]
work = tempfile.mkdtemp(); os.chdir(work); os.environ["LOCALAPPDATA"] = work; os.environ["APPDATA"] = work
sys.path.insert(0, SRC); sys.path.insert(0, os.path.dirname(SRC))
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
for name in ("imgui_bundle",):
    m = types.ModuleType(name); m.imgui = types.SimpleNamespace(); m.hello_imgui = types.SimpleNamespace(); sys.modules[name] = m
# Lector de memoria compartida (solo Windows) sustituido por uno vacio: en DEMO
# los datos vienen del cliente simulado del propio programa.
class _Reader:
    is_connected = False
    def __init__(self, *a, **k): pass
    def connect(self, *a, **k): return False
    def disconnect(self, *a, **k): return None
    def __getattr__(self, n): return lambda *a, **k: None
shm = types.ModuleType("sharedmemory.lmu_shared_memory_reader")
shm.LMUSharedMemoryReader = _Reader; shm.MockSharedMemoryReader = _Reader
import sharedmemory; sys.modules["sharedmemory.lmu_shared_memory_reader"] = shm; sharedmemory.lmu_shared_memory_reader = shm
import main_imgui as M
b = M.BroadcastBackend(mock=True)
b.start()
time.sleep(2.0)
for i in range(12):
    b.prepare_state(); b.push_overlay_data(); b.remote_control.drain(); time.sleep(0.5)
st = b.state
print("demo: coches", len(st.standings), "| sesión", getattr(st.session, "track_name", None), "| fase", getattr(st.session, "game_phase", None))
port = b.overlay_server.port
def get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as r: return r.status, r.read()
code, body = get("/api/extras"); ex = json.loads(body)
print("extras:", code, sorted(ex.keys()))
code, body = get("/api/session"); print("session:", json.loads(body).get("replay_active"))
for page in ["standings.html","focused.html","banner.html","duelo.html","vuelta_rapida.html","boxes.html","mapa.html","energia.html","diferencia.html","lluvia.html","parrilla.html","podio.html","campeonato.html","votacion.html","mando.html","index.html","style.css","app.js"]:
    code, _ = get("/" + page); assert code == 200, page
print("páginas: todas 200")
tok = b.remote_control.token
for action in ["siguiente", "camara-capo", "camara-auto", "mi-coche", "podio", "chat-elige", "modo-sencillo"]:
    if action == "modo-sencillo": continue  # la registra la ventana
    code, body = get(f"/control/{action}?k={tok}"); assert code == 200, action
b.remote_control.drain(); b.prepare_state()
print("acciones OK | mi coche:", b.risan.my_car, "| podio:", b.risan.show_podium, "| chat elige:", b.risan.vote.enabled, "| cámara manual:", b.state.camera_manual)
before = dict(b.runtime_preferences.requested)
b.focus_camera(0, 1); b.set_camera("Capó"); b.prepare_state()
after = b.runtime_preferences.requested
assert after["director_camera_requested"] == before["director_camera_requested"], "la camara manual no debe tocar la camara automatica"
assert after["director_driver_requested"] == before["director_driver_requested"], "ni la seleccion automatica de coches"
print("camara manual = solo un vistazo: OK")
classes = sorted({str(c.car_class) for c in b.state.standings})
print("clases en pista:", classes)
for action in ["mejor-de-clase", "mejor-hypercar", "mejor-lmp2", "mejor-gt3", "mejor-lmp3", "mejor-gte", "mejor-innovative"]:
    time.sleep(1.2)
    code, body = get(f"/control/{action}?k={tok}"); assert code == 200, action
    b.remote_control.drain(); b.prepare_state()
    f = b.state.focused
    print(f"  {action}: {b.last_status} | en pantalla: {getattr(f, 'driver_name', None)} ({getattr(f, "car_class_raw", None) or getattr(f, "car_class", None)})")
    assert "error" not in b.last_status.lower()
b.stop(); print("OK backend demo")
