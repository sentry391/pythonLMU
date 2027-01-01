"""Voice configuration and preview, independent of live speech."""
import subprocess
import threading
import time
from dataclasses import asdict
from .voice_preferences import VoicePreferences
from .obs_audio import ObsAudio
from .local_voice import PREFIX, installed_voices, local_voice, neural_voices, voice_for_language
from .piper_setup import CATALOG, install, selected_models


class VoiceControls:
    def __init__(self, path, engine=local_voice):
        self.path = path
        self.engine = engine
        self.obs_audio = ObsAudio()
        self.preferences = VoicePreferences.load(path)
        self._lock = threading.RLock()
        self._worker = None
        self._cancel = threading.Event()
        self._voices = []
        self._catalog_ready = False
        self._message = ""
        self._state = "idle"
        self._error = ""
        self._closed = False

    def snapshot(self):
        with self._lock:
            installed = {v["name"][len(PREFIX):].split(" ")[0] for v in self._voices
                         if v["name"].startswith(PREFIX)}
            catalog = [(model, label, size, model in installed)
                       for model, (label, size) in CATALOG.items()]
            return dict(obs_connected=self.obs_audio.connected(), catalog=catalog, catalog_ready=self._catalog_ready, message=self._message,
                        preferences=asdict(self.preferences), voices=list(self._voices),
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
            self._message = ""
            self._error = ""
            return True

    def _request(self, state, task):
        with self._lock:
            if self._closed or (self._worker and self._worker.is_alive()):
                return False
            if state in ("previewing", "downloading") and self.preferences.mode != "text":
                return False
            self._cancel = threading.Event()
            self._state, self._error, self._message = state, "", ""
            def run():
                try:
                    task()
                except Exception as exc:
                    with self._lock:
                        self._error = f"{type(exc).__name__}: {exc}"
                finally:
                    with self._lock:
                        self._state = "idle"
            self._worker = threading.Thread(target=run, name="voice-" + state, daemon=True)
            self._worker.start()
            return True

    def discover(self):
        def task():
            voices = installed_voices() if self.engine is local_voice else self.engine.installed_voices()
            with self._lock:
                self._voices = voices
                self._catalog_ready = True
        return self._request("discovering", task)

    def _refresh_neural(self):
        voices = neural_voices()
        with self._lock:
            self._voices = voices + [v for v in self._voices if not v["name"].startswith(PREFIX)]
            self._catalog_ready = True

    def scan_catalog(self):
        return self._request("discovering", self._refresh_neural)

    def _progress(self, message):
        with self._lock:
            self._message = message

    def _run_installer(self, command):
        if self._cancel.is_set():
            raise InterruptedError()
        deadline = time.monotonic() + 600
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
            try:
                while process.poll() is None:
                    if self._cancel.wait(.1):
                        raise InterruptedError()
                    if time.monotonic() >= deadline:
                        raise TimeoutError()
                if process.returncode:
                    raise subprocess.CalledProcessError(process.returncode, command)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()

    def download(self, models):
        selection = selected_models(models)

        def task():
            try:
                install(selection, background_run=self._run_installer, progress=self._progress)
            except InterruptedError:
                self._progress("Descarga cancelada.")
            except (OSError, ValueError, subprocess.SubprocessError):
                with self._lock:
                    self._error = f"Fallo al instalar. {self._message} Revisa piper_install.json."
                    self._message = ""
            else:
                self._progress("Instalación completada. Elige una voz en la lista de arriba.")
            finally:
                self._refresh_neural()
        return self._request("downloading", task)

    def preview(self):
        def task():
            with self._lock:
                p = self.preferences
                cancel = self._cancel
            options = {"obs": self.obs_audio} if p.output == "obs" else {}
            english = getattr(p, 'language', 'es') == 'en'
            engine = self.engine(voice_for_language(p.voice, getattr(p, 'language', 'es')), p.rate, p.volume, **options)
            try:
                engine.speak(
                    "Welcome to the Risan Apps broadcast. The driver improves a personal best by four tenths."
                    if english else
                    "Bienvenidos a la retransmisión de Risan Apps. "
                    "El piloto mejora su mejor tiempo personal en cuatro décimas.", cancel)
                if p.output == "obs" and not cancel.is_set():
                    self._progress("La fuente de navegador confirmó la reproducción.")
            finally:
                close = getattr(engine, "close", None)
                if close is not None:
                    close()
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
