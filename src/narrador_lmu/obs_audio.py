"""One loopback browser receiver, one current WAV, no backlog or disk files."""
import json
import re
import threading
import time
from uuid import uuid4


class ObsAudio:
    def __init__(self):
        self._changed = threading.Condition()
        self._owner = None
        self._until = 0.0
        self._clip = ""
        self._wav = None
        self._result = None

    def connected(self):
        with self._changed:
            return self._owner is not None and time.monotonic() < self._until

    def disconnect(self):
        with self._changed:
            self._owner = None
            self._until = 0
            self._changed.notify_all()

    def play(self, wav, cancel):
        """Called only by the serialized voice worker, never the UI or HTTP thread."""
        if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
            raise ValueError("Audio WAV no válido")
        with self._changed:
            if not self.connected():
                raise RuntimeError("Activa el narrador y conecta la fuente /audio en OBS.")
            owner = self._owner
            self._clip, self._wav, self._result = uuid4().hex, wav, None
            self._changed.notify_all()
            deadline = time.monotonic() + 60
            try:
                while not cancel.is_set():
                    if self._result == "ended":
                        return
                    if self._result == "error":
                        raise RuntimeError("La fuente de OBS no pudo reproducir la voz.")
                    if owner != self._owner or not self.connected():
                        raise RuntimeError("Se desconectó la fuente de audio de OBS.")
                    if time.monotonic() >= deadline:
                        raise TimeoutError("OBS no confirmó la reproducción.")
                    self._changed.wait(.05)
            finally:
                self._clip, self._wav = "", None
                self._changed.notify_all()

    def poll(self, client, seen, result="", timeout=1.0):
        """Long poll. Only the current receiver may acknowledge its current clip."""
        with self._changed:
            if self.connected() and client != self._owner:
                return None
            if not self.connected() and self._clip:
                self.disconnect()
                return None
            self._owner = client
            self._until = time.monotonic() + 3.5
            if result:
                if seen and seen == self._clip and self._wav is None:
                    self._result = result
                    self._changed.notify_all()
                return "", None
            # A dropped acknowledgement must not cause repeated empty polls.
            def changed():
                return (self._owner != client or self._wav is not None
                        or (seen and self._clip != seen))
            self._changed.wait_for(changed, timeout=timeout)
            if self._owner != client:
                return None
            if self._clip == seen:
                return seen, None
            wav, self._wav = self._wav, None
            return self._clip, wav

    def handle(self, request):
        port = request.server.server_port
        if request.headers.get("Origin") not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return request.send_body(403, "text/plain", b"Forbidden")
        try:
            length = int(request.headers.get("Content-Length", "0"))
            if not 0 < length <= 512:
                raise ValueError()
            data = json.loads(request.rfile.read(length))
            client, seen, result = data["client"], data["seen"], data.get("result", "")
            if not re.fullmatch("[0-9a-f]{32}", client) or (seen != "" and not re.fullmatch("[0-9a-f]{32}", seen)):
                raise ValueError()
            if result not in ("", "ended", "error"):
                raise ValueError()
        except (ValueError, KeyError, TypeError, AttributeError):
            return request.send_body(400, "text/plain", b"Bad request")
        reply = self.poll(client, seen, result)
        if reply is None:
            return request.send_body(409, "text/plain", b"Busy")
        clip, audio = reply
        request.send_response(200 if audio else 204)
        request.send_header("Cache-Control", "no-store")
        request.send_header("X-Clip", clip)
        if audio:
            request.send_header("Content-Type", "audio/wav")
            request.send_header("Content-Length", str(len(audio)))
        request.end_headers()
        if audio:
            request.wfile.write(audio)
