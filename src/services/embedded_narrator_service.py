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

    def snapshot(self):
        with self._lock:
            return self._state, self._error

    def _activate(self, provider):
        from narrador_lmu.embedded import EmbeddedNarrator
        settings = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PythonLMU" / "narrator.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        runtime = EmbeddedNarrator(provider, settings_path=settings)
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

    def start(self, provider):
        # Preserve the existing opt-in launcher. UI can activate independently.
        if os.environ.get("PYTHONLMU_EMBEDDED_NARRATOR") != "1":
            return
        with self._lock:
            if self._closed or self.runtime is not None:
                return
            self._activate(provider)
            self._state, self._error = "active", ""

    def stop(self):
        with self._lock:
            self._closed = True
            worker = self._worker
        if worker and worker is not threading.current_thread():
            worker.join(timeout=12)
            if worker.is_alive():
                raise RuntimeError("Narrator transition still running")
        self._deactivate()
        with self._lock:
            self._state, self._error = "inactive", ""
