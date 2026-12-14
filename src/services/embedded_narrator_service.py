"""Opt-in lifecycle adapter for the optional NarradorLMU 0.18 package."""
import os
from pathlib import Path


class EmbeddedNarratorService:
    def __init__(self):
        self.runtime = None

    def start(self, provider):
        if self.runtime is not None or os.environ.get("PYTHONLMU_EMBEDDED_NARRATOR") != "1":
            return
        from narrador_lmu.embedded import EmbeddedNarrator
        settings = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PythonLMU" / "narrator.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        runtime = EmbeddedNarrator(provider, settings_path=settings)
        runtime.start()
        self.runtime = runtime

    def stop(self):
        if self.runtime is not None:
            self.runtime.stop()
            self.runtime = None
