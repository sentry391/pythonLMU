"""Control de escenas de OBS (obs-websocket v5, incluido en OBS 28+) - Risan Apps.

Cambia OBS a la escena de repeticion cuando empieza una repeticion y vuelve a
la escena del directo al terminar. Cliente WebSocket minimo con la biblioteca
estandar (sin dependencias). Todo ocurre en un hilo propio: el panel nunca se
bloquea esperando a OBS.

En OBS: Herramientas > Ajustes del servidor WebSocket > Habilitar.
"""
import base64
import hashlib
import json
import os
import queue
import socket
import struct
import threading
import time
import uuid

from loguru import logger

class ObsRequestError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# Overlays que se meten en OBS con un boton: (nombre, ruta, ancho, alto, x, y, visible)
# Posiciones para un lienzo de 1920x1080; se escalan al lienzo real de OBS.
OVERLAYS = [
    ("Clasificacion", "/standings.html", 620, 900, 20, 20, True),
    ("Coche enfocado", "/focused.html", 920, 110, 500, 830, True),
    ("Banner", "/banner.html", 1920, 120, 0, 960, True),
    ("Duelo", "/duelo.html", 800, 100, 560, 20, True),
    ("Vuelta rapida", "/vuelta_rapida.html", 620, 100, 660, 130, True),
    ("Boxes", "/boxes.html", 450, 220, 1450, 20, True),
    ("Lluvia", "/lluvia.html", 520, 100, 700, 240, True),
    ("Parrilla", "/parrilla.html", 1000, 700, 460, 150, True),
    ("Podio", "/podio.html", 620, 1000, 650, 40, True),
    ("El chat elige", "/votacion.html", 400, 300, 1500, 600, True),
    ("Mapa", "/mapa.html", 440, 470, 1460, 260, False),
    ("Energia", "/energia.html", 460, 420, 1440, 260, False),
    ("Diferencia", "/diferencia.html", 500, 200, 1400, 760, False),
    ("Campeonato", "/campeonato.html", 1000, 600, 460, 200, False),
]
OVERLAY_SCENE = "Risan Apps - Overlays"


# enabled = conectar con OBS; auto_scenes = cambiar de escena solo (repeticion/podio).
DEFAULTS = dict(enabled=False, auto_scenes=True, host="127.0.0.1", port=4455, password="",
                scene_live="", scene_replay="", scene_podium="")


# Codigos de cierre de obs-websocket 5 que puede ver el usuario.
_CLOSE_REASONS = {
    4009: "Contraseña de OBS incorrecta: cópiala de OBS > Herramientas > Ajustes del servidor WebSocket > Mostrar información de conexión",
    4010: "Versión de obs-websocket no compatible: actualiza OBS a la versión 28 o superior",
    4011: "OBS ha expulsado la conexión",
}


class _WebSocket:
    """Cliente WebSocket (RFC 6455) para texto; suficiente para obs-websocket."""

    def __init__(self, host, port, timeout=4.0):
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        request = (f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                   f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                   "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: obswebsocket.json\r\n\r\n")
        self.sock.sendall(request.encode())
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = self.sock.recv(1024)
            if not chunk:
                raise ConnectionError("OBS cerro la conexion")
            response += chunk
            if len(response) > 16384:
                raise ConnectionError("Respuesta de OBS no valida")
        head, _, self._buffer = response.partition(b"\r\n\r\n")
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("OBS no acepto la conexion WebSocket")
        expected = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        if expected.lower() not in head.lower():
            raise ConnectionError("Saludo WebSocket incorrecto")

    def _read(self, n):
        while len(self._buffer) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("Conexion con OBS cerrada")
            self._buffer += chunk
        data, self._buffer = self._buffer[:n], self._buffer[n:]
        return data

    def _send_frame(self, opcode, payload):
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", n)
        mask = os.urandom(4)
        header += mask
        self.sock.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send_json(self, obj):
        self._send_frame(0x1, json.dumps(obj).encode())

    def recv_json(self):
        message = b""
        while True:
            b1, b2 = self._read(2)
            opcode, length = b1 & 0x0F, b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(length)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x8:
                code = struct.unpack("!H", data[:2])[0] if len(data) >= 2 else None
                raise ConnectionError(_CLOSE_REASONS.get(code, f"OBS cerro la conexion (codigo {code})"
                                                         if code else "OBS cerro la conexion"))
            if opcode == 0x9:  # ping -> pong
                self._send_frame(0xA, data)
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x1, 0x0, 0x2):
                message += data
                if b1 & 0x80:
                    return json.loads(message.decode("utf-8"))

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _auth(password, salt, challenge):
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


class ObsController:
    def __init__(self, load=None, save=None):
        self._save = save or (lambda cfg: None)
        cfg = dict(DEFAULTS)
        cfg.update({k: v for k, v in (load() if load else {}).items() if k in DEFAULTS})
        self.config = cfg
        self.status = "desactivado"
        self.error = ""
        self.scenes = []
        self.current_scene = ""
        self._queue = queue.Queue()
        self._stop = threading.Event()
        self._reconnect = threading.Event()
        self._thread = None
        self._in_replay = None
        self.overlay_status = ""

    # --------------------------------------------------------- interfaz
    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="obs-control", daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()

    def configure(self, **changes):
        changed = {k: v for k, v in changes.items() if k in DEFAULTS and self.config.get(k) != v}
        if not changed:
            return
        self.config.update(changed)
        self._save(dict(self.config))
        if set(changed) & {"enabled", "host", "port", "password"}:
            self._reconnect.set()

    def reconnect(self):
        self._reconnect.set()

    def on_replay_state(self, active):
        """Llamar en cada refresco; solo actua cuando cambia el estado."""
        active = bool(active)
        if active == self._in_replay:
            return
        first = self._in_replay is None
        self._in_replay = active
        if first and not active:
            return  # al arrancar no tocamos la escena del directo
        scene = self.config["scene_replay"] if active else self.config["scene_live"]
        if scene and self.config["enabled"] and self.config.get("auto_scenes", True):
            self._queue.put(("scene", scene))

    def on_race_finished(self):
        """Al terminar la carrera: escena del podio, si esta elegida."""
        if self.config["enabled"] and self.config.get("auto_scenes", True) and self.config["scene_podium"]:
            self._queue.put(("scene", self.config["scene_podium"]))

    def show_scene(self, scene):
        if scene:
            self._queue.put(("scene", scene))

    def add_overlays(self, base_url, narrator_url=None):
        """Crea en OBS la escena 'Risan Apps - Overlays' con todos los overlays
        colocados, y la mete dentro de las escenas de directo, repeticion y podio."""
        self.overlay_status = "Añadiendo overlays a OBS..."
        self._queue.put(("overlays", (base_url.rstrip("/"), narrator_url)))

    def refresh_scenes(self):
        self._queue.put(("list", None))

    # ------------------------------------------------------------ hilo
    def _run(self):
        while not self._stop.is_set():
            if not self.config["enabled"]:
                self.status = "desactivado"
                self._reconnect.wait(0.5)
                self._reconnect.clear()
                continue
            ws = None
            try:
                self.status = "conectando..."
                ws = _WebSocket(self.config["host"], self.config["port"])
                self._identify(ws)
                self.status = "conectado"
                self.error = ""
                self._list(ws)
                self._reconnect.clear()
                while not self._stop.is_set() and not self._reconnect.is_set() and self.config["enabled"]:
                    try:
                        kind, arg = self._queue.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if kind == "scene":
                        self._request(ws, "SetCurrentProgramScene", {"sceneName": arg})
                        self.current_scene = arg
                        logger.info(f"[OBS] Escena: {arg}")
                    elif kind == "list":
                        self._list(ws)
                    elif kind == "overlays":
                        try:
                            self.overlay_status = self._create_overlays(ws, *arg)
                        except ObsRequestError as exc:  # OBS dijo que no: la conexion sigue bien
                            self.overlay_status = f"OBS no aceptó un paso: {exc}"
                        except Exception as exc:
                            self.overlay_status = f"Se cortó la conexión con OBS: {exc}. Vuelve a pulsar."
                            raise
                self._reconnect.clear()
            except Exception as exc:
                self.status = "sin conexion"
                self.error = str(exc) or type(exc).__name__
                logger.debug(f"[OBS] {self.error}")
                self._reconnect.wait(3.0)
                self._reconnect.clear()
            finally:
                if ws is not None:
                    ws.close()

    def _identify(self, ws):
        hello = ws.recv_json()
        if hello.get("op") != 0:
            raise ConnectionError("Esto no parece OBS")
        identify = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = hello.get("d", {}).get("authentication")
        if auth:
            if not self.config["password"]:
                raise PermissionError("OBS pide contraseña")
            identify["authentication"] = _auth(self.config["password"], auth["salt"], auth["challenge"])
        ws.send_json({"op": 1, "d": identify})
        reply = ws.recv_json()
        if reply.get("op") != 2:
            raise PermissionError("Contraseña de OBS incorrecta")

    def _request(self, ws, request_type, data=None):
        request_id = uuid.uuid4().hex
        ws.send_json({"op": 6, "d": {"requestType": request_type, "requestId": request_id,
                                     "requestData": data or {}}})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            msg = ws.recv_json()
            if msg.get("op") == 7 and msg["d"].get("requestId") == request_id:
                status = msg["d"].get("requestStatus", {})
                if not status.get("result"):
                    raise ObsRequestError(status.get("code"), status.get("comment") or f"OBS rechazo {request_type}")
                return msg["d"].get("responseData") or {}
        raise TimeoutError("OBS no respondio")

    def _create_overlays(self, ws, base_url, narrator_url=None):
        video = self._request(ws, "GetVideoSettings")
        sx = float(video.get("baseWidth") or 1920) / 1920.0
        sy = float(video.get("baseHeight") or 1080) / 1080.0
        scenes = [s.get("sceneName") for s in self._request(ws, "GetSceneList").get("scenes", [])]
        if OVERLAY_SCENE not in scenes:
            self._request(ws, "CreateScene", {"sceneName": OVERLAY_SCENE})
        items = [(n, base_url + p, w, h, x, y, on) for n, p, w, h, x, y, on in OVERLAYS]
        if narrator_url:
            items.append(("Narrador", narrator_url, 1920, 1080, 0, 0, False))
            items.append(("Meteorologia", narrator_url.rsplit("/", 1)[0] + "/weather",
                          720, 100, 640, 350, False))
            # Voz del narrador por el mezclador de OBS (Salida > Navegador OBS):
            # sirve aunque OBS esté en otro PC.
            items.append(("Voz del narrador", narrator_url.rsplit("/", 1)[0] + "/audio", 8, 8, 0, 0, True))
        created = updated = 0
        for name, url, w, h, x, y, on in items:
            input_name = "Risan - " + name
            settings = {"url": url, "width": int(w * sx), "height": int(h * sy), "shutdown": False,
                        "reroute_audio": name == "Voz del narrador"}
            item_id = None
            try:
                item_id = self._request(ws, "CreateInput", {
                    "sceneName": OVERLAY_SCENE, "inputName": input_name, "inputKind": "browser_source",
                    "inputSettings": settings, "sceneItemEnabled": on})["sceneItemId"]
                created += 1
            except ObsRequestError as exc:
                if exc.code != 601:  # 601 = ya existe: solo se actualiza la direccion
                    raise
                self._request(ws, "SetInputSettings", {"inputName": input_name, "inputSettings": settings,
                                                       "overlay": True})
                updated += 1
                try:
                    self._request(ws, "GetSceneItemId", {"sceneName": OVERLAY_SCENE, "sourceName": input_name})
                except ObsRequestError:
                    item_id = self._request(ws, "CreateSceneItem", {"sceneName": OVERLAY_SCENE,
                                                                    "sourceName": input_name,
                                                                    "sceneItemEnabled": on})["sceneItemId"]
            if item_id is not None:  # solo se coloca lo nuevo: no movemos lo que ya colocaste tu
                self._request(ws, "SetSceneItemTransform", {
                    "sceneName": OVERLAY_SCENE, "sceneItemId": item_id,
                    "sceneItemTransform": {"positionX": round(x * sx, 1), "positionY": round(y * sy, 1)}})
        nested = []
        for key in ("scene_live", "scene_replay", "scene_podium"):
            target = self.config.get(key)
            if not target or target == OVERLAY_SCENE or target in nested or target not in scenes:
                continue
            try:
                self._request(ws, "GetSceneItemId", {"sceneName": target, "sourceName": OVERLAY_SCENE})
            except ObsRequestError:
                self._request(ws, "CreateSceneItem", {"sceneName": target, "sourceName": OVERLAY_SCENE,
                                                      "sceneItemEnabled": True})
            nested.append(target)
        self._list(ws)
        msg = f"Listo: {created} overlays nuevos" + (f", {updated} actualizados" if updated else "")
        msg += (" y metidos en " + ", ".join(nested)) if nested else \
            f". Añade la escena '{OVERLAY_SCENE}' como fuente en tu escena del directo."
        logger.info(f"[OBS] {msg}")
        return msg

    def _list(self, ws):
        data = self._request(ws, "GetSceneList")
        self.scenes = [s.get("sceneName", "") for s in reversed(data.get("scenes", []))]
        self.current_scene = data.get("currentProgramSceneName", "")
