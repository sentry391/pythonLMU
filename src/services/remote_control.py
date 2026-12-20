"""Control remoto (Stream Deck, movil...) - Risan Apps.

Cada accion se pide con una URL:
    http://127.0.0.1:8081/control/<accion>?k=<clave>
La clave se genera la primera vez y se guarda en config/stream_deck_clave.txt,
para que ninguna pagina web ajena pueda mandar ordenes al programa.

Las peticiones llegan por el hilo del servidor HTTP; aqui solo se encolan.
El panel ImGui las ejecuta en su propio hilo con drain(), igual que un clic.
"""
import hmac
import queue
import secrets
from pathlib import Path

from loguru import logger

TOKEN_FILE = Path(__file__).resolve().parents[2] / "config" / "stream_deck_clave.txt"


def load_token(path=TOKEN_FILE):
    path = Path(path)
    try:
        token = path.read_text(encoding="utf-8").strip()
        if len(token) >= 8:
            return token
    except OSError:
        pass
    token = secrets.token_urlsafe(9)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(token + "\n", encoding="utf-8")
    except OSError as exc:
        logger.warning(f"[RemoteControl] No se pudo guardar la clave: {exc}")
    return token


class RemoteControl:
    def __init__(self, token=None):
        self.token = token or load_token()
        self._actions = {}   # nombre -> (etiqueta, funcion)
        self._queue = queue.Queue(maxsize=50)
        self.last = ""

    def register(self, name, label, fn):
        self._actions[name] = (label, fn)

    def actions(self):
        return [(name, label) for name, (label, _fn) in self._actions.items()]

    def url(self, name, host="127.0.0.1", port=8081):
        return f"http://{host}:{port}/control/{name}?k={self.token}"

    def handle(self, name, token):
        """Llamado desde el hilo HTTP. Devuelve (codigo_http, texto)."""
        if not token or not hmac.compare_digest(str(token), self.token):
            return 403, "Clave incorrecta"
        if name == "_lista":
            import json
            return 200, json.dumps([dict(name=n, label=l) for n, l in self.actions()], ensure_ascii=False)
        if name not in self._actions:
            return 404, "Accion desconocida: " + name
        try:
            self._queue.put_nowait(name)
        except queue.Full:
            return 503, "Demasiadas ordenes seguidas"
        return 200, "OK " + self._actions[name][0]

    def submit(self, name):
        """Para botones propios del programa (modo sencillo)."""
        if name in self._actions:
            try:
                self._queue.put_nowait(name)
            except queue.Full:
                pass

    def drain(self):
        """Ejecuta las ordenes pendientes. Solo desde el hilo de la interfaz."""
        while True:
            try:
                name = self._queue.get_nowait()
            except queue.Empty:
                return
            label, fn = self._actions[name]
            try:
                fn()
                self.last = label
                logger.info(f"[RemoteControl] {label}")
            except Exception as exc:
                logger.error(f"[RemoteControl] {label} fallo: {exc}")
