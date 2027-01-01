"""Dispatch persisted voice names without importing Piper into PythonLMU."""
import base64
import json
from pathlib import Path
import queue
import re
import subprocess
import threading
import time

from . import application_audio
from .piper_setup import MODEL, SHARVARD, interpreter, piper_home
from .windows_voice import WindowsVoice, _AUDIO_LOCK

PREFIX = "Piper: "
SPEAKERS = {SHARVARD + " (masculina)": 0, SHARVARD + " (femenina)": 1}
_MODEL = re.compile(r"[a-z]{2,3}_[A-Z]{2}-[A-Za-z0-9_-]{1,140}")


def model_path(model):
    if not _MODEL.fullmatch(model):
        raise ValueError("Nombre de voz Piper incorrecto")
    path = piper_home() / "voices" / (model + ".onnx")
    if not path.is_file() or not path.with_suffix(".onnx.json").is_file():
        raise FileNotFoundError("Falta la voz Piper o su configuración")
    return path.resolve(strict=True)


def neural_voices():
    neural = []
    if interpreter().is_file():
        for path in sorted((piper_home() / "voices").glob("*.onnx")):
            try:
                model_path(path.stem)
            except (OSError, ValueError):
                continue
            culture = path.stem.split("-")[0].replace("_", "-")
            if path.stem == SHARVARD:
                for speaker in SPEAKERS:
                    label = "Piper: SHARVARD " + speaker[len(SHARVARD)+1:]
                    neural.append(dict(name=PREFIX + speaker, culture=culture, label=label))
            else:
                neural.append(dict(name=PREFIX + path.stem, culture=culture))
    return sorted(neural, key=lambda row: not row["culture"].startswith("es-"))


def installed_voices():
    neural = neural_voices()
    try:
        windows = WindowsVoice.installed_voices()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        if not neural:
            raise
        windows = []
    return neural + windows


def local_voice(name="", rate=0, volume=80, *, obs=None):
    if name == PREFIX + "auto":
        choices = [v["name"] for v in neural_voices() if v["culture"].lower().startswith("es-")]
        name = PREFIX + MODEL if PREFIX + MODEL in choices else next(iter(choices), "")
    if name.startswith(PREFIX):
        return PiperVoice(name[len(PREFIX):], rate, volume, obs=obs)
    return WindowsVoice(name, rate, volume, obs=obs)


class PiperUnavailable(RuntimeError):
    """Synthesis failed before any audio was authorized."""


def _read_replies(stream, replies):
    try:
        for line in stream:
            replies.put(json.loads(line))
    except (OSError, ValueError):
        pass
    finally:
        replies.put(None)


class PiperVoice:
    """One reusable CPU worker per live queue. Preview owns a separate instance."""
    def __init__(self, model, rate, volume, *, obs=None):
        self.obs = obs
        self.model = SHARVARD if model in SPEAKERS else model
        self.speaker = SPEAKERS.get(model, 0 if model == SHARVARD else None)
        self.rate = max(-10, min(10, int(rate)))
        self.volume = max(0, min(100, int(volume)))
        self.process = None
        self.metrics = {}

    def _start(self):
        path = model_path(self.model)
        script = Path(__file__).with_name("piper_worker.py")
        self.replies = queue.Queue()
        self.process = subprocess.Popen(
            [str(interpreter()), "-I", "-u", str(script), str(path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.reader = threading.Thread(target=_read_replies,
                                       args=(self.process.stdout, self.replies), daemon=True)
        self.reader.start()

    def close(self):
        process, self.process = self.process, None
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=3)
            process.stdin.close()
            self.reader.join(timeout=1)
            process.stdout.close()

    def _exchange(self, payload, cancel, timeout):
        self.process.stdin.write(payload + b"\n")
        self.process.stdin.flush()
        deadline = time.monotonic() + timeout
        while not cancel.is_set():
            try:
                response = self.replies.get(timeout=.05)
            except queue.Empty:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Piper no responde")
                continue
            if not isinstance(response, dict):
                raise RuntimeError("El proceso de Piper se detuvo")
            return response
        return None

    def speak(self, text, cancel, expired=None):
        """Strict preview. Live speech alone may fall back to Windows."""
        self.metrics = dict(engine="piper", model=self.model)
        if self.obs is not None and not self.obs.connected():
            raise RuntimeError("Activa el narrador y conecta la fuente /audio en OBS.")
        while not cancel.is_set():
            if _AUDIO_LOCK.acquire(timeout=.05):
                try:
                    return self._speak_locked(text, cancel, expired)
                finally:
                    _AUDIO_LOCK.release()

    def _speak_locked(self, text, cancel, expired):
        started = time.perf_counter()
        playing = False
        completed = False
        try:
            if cancel.is_set():
                return
            self.metrics["cold_start"] = self.process is None
            if self.process is None:
                self._start()
            data = dict(text=text, rate=self.rate, volume=self.volume, wav=True)
            if self.speaker is not None:
                data["speaker_id"] = self.metrics["speaker_id"] = self.speaker
            ready = self._exchange(json.dumps(data).encode("ascii"), cancel, 15)
            if cancel.is_set():
                return
            if ready.get("state") != "ready":
                raise RuntimeError(ready.get("error", "Error de síntesis"))
            self.metrics.update(synthesis_ms=ready["synthesis_ms"], audio_ms=ready["audio_ms"],
                                ready_ms=round((time.perf_counter()-started)*1000, 1))
            if expired and expired():
                cancel.set()
                return
            wav = base64.b64decode(ready["wav"], validate=True)
            playing = True
            output = self.obs if self.obs is not None else application_audio
            output.play(wav, cancel)
            completed = True
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            if playing:
                raise
            raise PiperUnavailable(f"Piper no disponible ({exc}). Revisa la instalación y la voz.") from exc
        finally:
            if not completed:
                self.close()

    def speak_live(self, text, cancel, expired):
        try:
            self.speak(text, cancel, expired)
        except PiperUnavailable as exc:
            self.metrics.update(fallback=type(exc.__cause__).__name__)
            if expired():
                cancel.set()
            if not cancel.is_set():
                self.metrics.update(engine="windows")
                WindowsVoice("", self.rate, self.volume, obs=self.obs).speak(text, cancel)


# --- Risan Apps -------------------------------------------------------------
LEGACY_PREFIX = "Neural · "  # nombres guardados por la versión Risan anterior


def legacy_name(name):
    """Convierte 'Neural · modelo' (Risan anterior) al nombre Piper equivalente."""
    name = str(name or "")
    if not name.startswith(LEGACY_PREFIX):
        return name
    model = name[len(LEGACY_PREFIX):]
    if model == SHARVARD + " #0":
        return PREFIX + SHARVARD + " (masculina)"
    if model == SHARVARD + " #1":
        return PREFIX + SHARVARD + " (femenina)"
    return PREFIX + model


def voice_for_language(name="", language="es"):
    """Voz elegida, o en automático la más natural del idioma del narrador.

    Español: la primera voz Piper en español si está instalada; si no, Windows.
    Otro idioma: la primera voz instalada de ese idioma (Piper o Windows).
    """
    name = legacy_name(name)
    if name:
        return name
    language = str(language or "es").lower()
    try:
        if language == "es":
            voices = neural_voices()
        else:
            voices = installed_voices()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return ""
    for voice in voices:
        if str(voice.get("culture", "")).lower().startswith(language):
            return voice["name"]
    return ""
