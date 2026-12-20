"""Optional narrator lifecycle. UI requests never wait for the worker."""
import os
import threading
from pathlib import Path


class EmbeddedNarratorService:
    def __init__(self):
        self.runtime = None
        self._lock = threading.RLock()
        self._worker = None
        self._closed = False
        self._state = "inactive"
        self._error = ""
        self._voice_controls = None

    def voice_controls(self):
        with self._lock:
            if self._closed:
                raise RuntimeError("Narrator service closed")
            if self._voice_controls is None:
                from narrador_lmu.voice_controls import VoiceControls
                path = self.diagnostics_path().parent.parent / "narrator_voice.json"
                self._voice_controls = VoiceControls(path)
            return self._voice_controls

    def snapshot(self):
        with self._lock:
            return self._state, self._error

    @staticmethod
    def diagnostics_path():
        return (Path(os.environ.get("LOCALAPPDATA") or Path.home()) /
                "PythonLMU" / "logs" / "narrator_diagnostics.json")

    def diagnostics_status(self):
        with self._lock:
            runtime = self.runtime
            active = self._state == 'active'
        diagnostics = getattr(runtime, 'diagnostics', None)
        count, saved, error = diagnostics.report if diagnostics is not None else (0, None, None)
        return dict(active=active, count=count, saved=saved, error=error)

    def open_diagnostics_folder(self):
        folder = self.diagnostics_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(folder))
        else:
            raise OSError("Abrir carpeta solo disponible en Windows")

    def _activate(self, provider):
        from narrador_lmu.embedded import EmbeddedNarrator
        settings = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PythonLMU" / "narrator.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        controls = self.voice_controls()
        runtime = EmbeddedNarrator(provider, settings_path=settings,
                                   voice_preferences=lambda: controls.preferences,
                                   obs_audio=controls.obs_audio)
        runtime.start()
        self.runtime = runtime

    def _deactivate(self):
        if self.runtime is not None:
            self.runtime.stop()
            self.runtime = None

    def _transition(self, provider, enabled):
        try:
            if enabled:
                self._activate(provider)
            else:
                self._deactivate()
            with self._lock:
                self._state = "active" if enabled else "inactive"
                self._error = ""
        except Exception as exc:
            with self._lock:
                self._state = "error"
                self._error = f"{type(exc).__name__}: {exc}"

    def request_enabled(self, provider, enabled):
        with self._lock:
            if self._closed or (self._worker and self._worker.is_alive()):
                return False
            if enabled and self.runtime is not None:
                return False
            if not enabled and self.runtime is None:
                self._state, self._error = "inactive", ""
                return True
            if enabled and not callable(provider):
                self._state, self._error = "error", "Narrator provider unavailable"
                return False
            self._state = "starting" if enabled else "stopping"
            self._error = ""
            self._worker = threading.Thread(target=self._transition, args=(provider, enabled),
                                            name="narrator-lifecycle", daemon=True)
            self._worker.start()
            return True

    def start(self, provider, enabled=True):
        """Start by default without blocking application startup.

        The caller supplies the persisted preference. Activation errors (for
        example an occupied port) stay visible in the narrator panel.
        """
        if not enabled:
            return False
        return self.request_enabled(provider, True)

    def stop(self):
        with self._lock:
            self._closed = True
            worker = self._worker
            voice = self._voice_controls
        if voice is not None:
            voice.close()
        if worker and worker is not threading.current_thread():
            worker.join(timeout=12)
            if worker.is_alive():
                raise RuntimeError("Narrator transition still running")
        self._deactivate()
        with self._lock:
            self._state, self._error = "inactive", ""
