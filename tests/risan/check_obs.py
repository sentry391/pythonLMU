import sys, types, socket, threading, base64, hashlib, json, struct, os, time
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
from services.obs_control import ObsController
PASSWORD="secreto"; SALT="sal123"; CH="reto456"; log=[]
def recv_frame(c, buf):
    def read(n):
        nonlocal buf
        while len(buf) < n: buf += c.recv(4096)
        d, buf = buf[:n], buf[n:]; return d
    b1, b2 = read(2); ln = b2 & 0x7F
    if ln == 126: ln = struct.unpack("!H", read(2))[0]
    m = read(4); d = bytes(x ^ m[i%4] for i,x in enumerate(read(ln)))
    assert b2 & 0x80, "client must mask"
    return b1 & 0x0F, d, buf
def send(c, obj, op=1):
    p = json.dumps(obj).encode() if op == 1 else obj
    h = bytes([0x80|op]) + (bytes([len(p)]) if len(p) < 126 else bytes([126]) + struct.pack("!H", len(p)))
    c.sendall(h + p)
def server(sock):
    c, _ = sock.accept(); req = b""
    while b"\r\n\r\n" not in req: req += c.recv(1024)
    key = [l.split(b": ")[1] for l in req.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
    acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
    c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
    send(c, {"op":0,"d":{"rpcVersion":1,"authentication":{"salt":SALT,"challenge":CH}}})
    buf=b""; op, d, buf = recv_frame(c, buf); ident = json.loads(d)
    secret = base64.b64encode(hashlib.sha256((PASSWORD+SALT).encode()).digest()).decode()
    good = base64.b64encode(hashlib.sha256((secret+CH).encode()).digest()).decode()
    log.append(("auth_ok", ident["d"].get("authentication") == good))
    send(c, {"op":2,"d":{"negotiatedRpcVersion":1}})
    send(c, b"hola", op=9)  # ping
    while True:
        try: op, d, buf = recv_frame(c, buf)
        except Exception: return
        if op == 0xA: log.append(("pong", d)); continue
        msg = json.loads(d)["d"]; log.append((msg["requestType"], msg["requestData"]))
        rd = {"scenes":[{"sceneName":"Repeticion"},{"sceneName":"Directo"}],"currentProgramSceneName":"Directo"} if msg["requestType"]=="GetSceneList" else {}
        send(c, {"op":7,"d":{"requestType":msg["requestType"],"requestId":msg["requestId"],"requestStatus":{"result":True,"code":100},"responseData":rd}})
s = socket.socket(); s.bind(("127.0.0.1", 14455)); s.listen(1)
threading.Thread(target=server, args=(s,), daemon=True).start()
saved = {}
obs = ObsController(load=lambda: {"enabled":True,"port":14455,"password":PASSWORD,"scene_live":"Directo","scene_replay":"Repeticion"}, save=saved.update)
obs.start(); time.sleep(1.0)
print("estado:", obs.status, obs.error, "escenas:", obs.scenes)
obs.on_replay_state(False)   # arranque en directo: no toca nada
obs.on_replay_state(True); time.sleep(0.8)
obs.on_replay_state(True)    # sin cambio
obs.on_replay_state(False); time.sleep(0.8)
for l in log: print(l)
sets = [l for l in log if l[0] == "SetCurrentProgramScene"]
assert log[0] == ("auth_ok", True) and ("pong", b"hola") in log
assert [x[1]["sceneName"] for x in sets] == ["Repeticion", "Directo"], sets
obs.configure(scene_live="Principal"); print("guardado:", saved.get("scene_live"))
obs.stop(); print("OK obs")

# Conectar sin cambiar de escena solo (otras apps manejan las escenas)
import queue as _q
from services.obs_control import ObsController as _O
o = _O(load=lambda: dict(enabled=True, auto_scenes=False, scene_live="Directo", scene_replay="Rep", scene_podium="Podio"), save=lambda c: None)
o._queue = _q.Queue()
o.on_replay_state(False); o.on_replay_state(True); o.on_race_finished()
assert o._queue.empty(), "con auto_scenes desactivado no cambia de escena"
o.configure(auto_scenes=True); o._queue = _q.Queue(); o.on_replay_state(False); o.on_race_finished()
assert o._queue.qsize() == 2
print("OK obs sin cambio de escena")
