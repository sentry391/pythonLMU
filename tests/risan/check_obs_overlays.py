import sys, types, socket, threading, base64, hashlib, json, struct, time
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
from services.obs_control import ObsController, OVERLAYS, OVERLAY_SCENE
# OBS falso con escenas, entradas y elementos (sin contraseña)
obs_state = {"scenes": {"Directo": [], "Repeticion": []}, "inputs": {}, "log": []}
def recv_frame(c, buf):
    def read(n):
        nonlocal buf
        while len(buf) < n:
            d = c.recv(4096)
            if not d: raise ConnectionError
            buf += d
        x, buf = buf[:n], buf[n:]; return x
    b1, b2 = read(2); ln = b2 & 0x7F
    if ln == 126: ln = struct.unpack("!H", read(2))[0]
    elif ln == 127: ln = struct.unpack("!Q", read(8))[0]
    m = read(4); return bytes(x ^ m[i%4] for i,x in enumerate(read(ln))), buf
def send(c, obj):
    p = json.dumps(obj).encode()
    h = bytes([0x81]) + (bytes([len(p)]) if len(p) < 126 else bytes([126]) + struct.pack("!H", len(p)) if len(p) < 65536 else bytes([127]) + struct.pack("!Q", len(p)))
    c.sendall(h + p)
def handle(rt, d):
    S = obs_state; obs_state["log"].append(rt)
    ok = lambda data=None: (True, 100, "", data or {})
    err = lambda code, msg: (False, code, msg, {})
    if rt == "GetVideoSettings": return ok({"baseWidth": 2560, "baseHeight": 1440})
    if rt == "GetSceneList": return ok({"scenes": [{"sceneName": n} for n in S["scenes"]], "currentProgramSceneName": "Directo"})
    if rt == "CreateScene":
        if d["sceneName"] in S["scenes"]: return err(601, "exists")
        S["scenes"][d["sceneName"]] = []; return ok()
    if rt == "CreateInput":
        if d["inputName"] in S["inputs"]: return err(601, "exists")
        S["inputs"][d["inputName"]] = dict(d["inputSettings"], kind=d["inputKind"])
        S["scenes"][d["sceneName"]].append({"src": d["inputName"], "id": len(S["inputs"]), "enabled": d["sceneItemEnabled"], "pos": None})
        return ok({"sceneItemId": len(S["inputs"])})
    if rt == "SetInputSettings": S["inputs"][d["inputName"]].update(d["inputSettings"]); return ok()
    if rt == "GetSceneItemId":
        for it in S["scenes"].get(d["sceneName"], []):
            if it["src"] == d["sourceName"]: return ok({"sceneItemId": it["id"]})
        return err(600, "not found")
    if rt == "CreateSceneItem":
        S["scenes"][d["sceneName"]].append({"src": d["sourceName"], "id": 900 + len(S["scenes"][d["sceneName"]]), "enabled": True, "pos": None}); return ok({"sceneItemId": 900})
    if rt == "SetSceneItemTransform":
        for it in S["scenes"][d["sceneName"]]:
            if it["id"] == d["sceneItemId"]: it["pos"] = (d["sceneItemTransform"]["positionX"], d["sceneItemTransform"]["positionY"])
        return ok()
    if rt == "SetCurrentProgramScene": return ok()
    return err(204, "unknown " + rt)
def server(sock):
    while True:
        c, _ = sock.accept(); req = b""
        while b"\r\n\r\n" not in req: req += c.recv(1024)
        key = [l.split(b": ")[1] for l in req.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
        acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
        c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
        send(c, {"op": 0, "d": {"rpcVersion": 1}}); buf = b""
        try:
            d, buf = recv_frame(c, buf); send(c, {"op": 2, "d": {"negotiatedRpcVersion": 1}})
            while True:
                d, buf = recv_frame(c, buf); m = json.loads(d)["d"]
                r, code, cm, data = handle(m["requestType"], m.get("requestData", {}))
                send(c, {"op": 7, "d": {"requestType": m["requestType"], "requestId": m["requestId"], "requestStatus": {"result": r, "code": code, "comment": cm}, "responseData": data}})
        except Exception: c.close()
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", 14456)); s.listen(2)
threading.Thread(target=server, args=(s,), daemon=True).start()
obs = ObsController(load=lambda: {"enabled": True, "port": 14456, "scene_live": "Directo", "scene_replay": "Repeticion"})
obs.start(); time.sleep(0.8); print("estado:", obs.status, obs.error)
obs.add_overlays("http://127.0.0.1:8081/", "http://127.0.0.1:8765/overlay")
for _ in range(50):
    if obs.overlay_status.startswith(("Listo", "OBS", "Se")): break
    time.sleep(0.1)
print("1ª vez:", obs.overlay_status)
ov = obs_state["scenes"][OVERLAY_SCENE]
print("en la escena:", len(ov), "| visibles:", sum(i["enabled"] for i in ov), "| clasificación en", ov[0]["pos"], "| ancho", obs_state["inputs"]["Risan - Clasificacion"]["width"])
print("dentro de Directo:", [i["src"] for i in obs_state["scenes"]["Directo"]], "| Repeticion:", [i["src"] for i in obs_state["scenes"]["Repeticion"]])
assert len(ov) == len(OVERLAYS) + 3 and ov[0]["pos"] == (26.7, 26.7)
meteo = obs_state["inputs"]["Risan - Meteorologia"]
assert meteo["url"] == "http://127.0.0.1:8765/weather"
assert not next(item for item in ov if item["src"] == "Risan - Meteorologia")["enabled"]
voz = obs_state["inputs"]["Risan - Voz del narrador"]
assert voz["url"] == "http://127.0.0.1:8765/audio" and voz.get("reroute_audio") is True, voz
assert obs_state["inputs"]["Risan - Clasificacion"].get("reroute_audio") is False
assert obs_state["inputs"]["Risan - Clasificacion"]["url"] == "http://127.0.0.1:8081/standings.html"
# 2ª vez con otra IP: actualiza direcciones, no duplica, no mueve lo colocado
ov[0]["pos"] = (5, 5); obs.overlay_status = ""
obs.add_overlays("http://192.168.1.50:8081", None)
for _ in range(50):
    if obs.overlay_status.startswith(("Listo", "OBS", "Se")): break
    time.sleep(0.1)
print("2ª vez:", obs.overlay_status)
print("url ahora:", obs_state["inputs"]["Risan - Clasificacion"]["url"], "| posición respetada:", ov[0]["pos"], "| elementos:", len(ov), "| en Directo:", len(obs_state["scenes"]["Directo"]))
assert ov[0]["pos"] == (5, 5) and len(ov) == len(OVERLAYS) + 3 and len(obs_state["scenes"]["Directo"]) == 1
assert obs_state["inputs"]["Risan - Clasificacion"]["url"].startswith("http://192.168.1.50:8081/")
obs.stop(); print("OK obs overlays")
