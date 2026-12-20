"""Voice configuration and preview, independent of live speech."""
import threading
from dataclasses import asdict
from .voice_preferences import VoicePreferences
from .neural_voice import HybridVoice


class VoiceControls:
    def __init__(self, path, engine=HybridVoice):
        self.path = path
        self.engine = engine
        self.preferences = VoicePreferences.load(path)
        self._lock = threading.RLock()
        self._worker = None
        self._cancel = threading.Event()
        self._voices = []
        self._state = "idle"
        self._error = ""
        self._closed = False

    def snapshot(self):
        with self._lock:
            return dict(preferences=asdict(self.preferences), voices=list(self._voices),
                        state=self._state, error=self._error)

    def configure(self, **changes):
        with self._lock:
            if self._closed:
                return False
            candidate = VoicePreferences.from_dict(dict(asdict(self.preferences), **changes))
            if candidate == self.preferences:
                return True
            try:
                candidate.save(self.path)
            except OSError as exc:
                self._error = str(exc)
                return False
            if candidate.mode != "text":
                self._cancel.set()
            self.preferences = candidate
            self._error = ""
            return True

    def _request(self, state, task):
        with self._lock:
            if self._closed or (self._worker and self._worker.is_alive()):
                return False
            if state == "previewing" and self.preferences.mode != "text":
                return False
            self._cancel = threading.Event()
            self._state, self._error = state, ""
            def run():
                try:
                    task()
                except Exception as exc:
                    with self._lock:
                        self._error = f"{type(exc).__name__}: {exc}"
                finally:
                    with self._lock:
                        self._state = "idle"
            self._worker = threading.Thread(target=run, name="voice-preview", daemon=True)
            self._worker.start()
            return True

    def discover(self):
        def task():
            voices = self.engine.installed_voices()
            with self._lock:
                self._voices = voices
        return self._request("discovering", task)

    def preview(self):
        def task():
            with self._lock:
                p = self.preferences
                cancel = self._cancel
            english = getattr(p, 'language', 'es') == 'en'
            try:
                engine = self.engine(p.voice, p.rate, p.volume, language=getattr(p, 'language', 'es'))
            except TypeError:
                engine = self.engine(p.voice, p.rate, p.volume)
            engine.speak(
                "Welcome to the Risan Apps broadcast. The driver improves a personal best by four tenths."
                if english else
                "Bienvenidos a la retransmisión de Risan Apps. "
                "El piloto mejora su mejor tiempo personal en cuatro décimas.", cancel)
        return self._request("previewing", task)

    def cancel(self):
        with self._lock:
            self._cancel.set()

    def close(self):
        with self._lock:
            self._closed = True
            self._cancel.set()
            worker = self._worker
        if worker and worker is not threading.current_thread():
            worker.join(timeout=12)
        return not worker or not worker.is_alive()
