"""Voz neural offline (Piper) para el narrador - Risan Apps.

Motor compatible con WindowsVoice: __init__(voice, rate, volume),
installed_voices() y speak(text, cancel). Las voces neurales se guardan en
la carpeta voices/ del proyecto (las descarga instalar_voz_neural.bat).

HybridVoice elige el motor segun el nombre de la voz:
  "Neural · <modelo>"        -> Piper
  "Neural · <modelo> #<n>"   -> Piper, locutor n (modelos con varios locutores)
  cualquier otro nombre      -> voz de Windows (System.Speech)
Con la voz vacia usa la primera voz neural instalada y, si no hay ninguna,
la voz de Windows en español, como antes.
"""
import array
import json
import os
import tempfile
import threading
import time
import wave
from pathlib import Path

from .windows_voice import WindowsVoice, _AUDIO_LOCK

PREFIX = "Neural · "
VOICES_DIR = Path(os.environ.get(
    "RISAN_VOICES_DIR",
    Path(__file__).resolve().parents[2] / "voices"))
# Orden de preferencia cuando no se ha elegido voz.
PREFERRED = ["es_ES-davefx-medium", "es_ES-sharvard-medium", "es_MX-claude-high", "es_MX-ald-medium",
             "en_GB-alan-medium"]

_MODELS = {}
_MODELS_LOCK = threading.Lock()


def piper_available():
    try:
        import piper  # noqa: F401
        return True
    except Exception:
        return False


def _installed_models():
    if not VOICES_DIR.is_dir():
        return []
    models = []
    for onnx in sorted(VOICES_DIR.glob("*.onnx")):
        cfg = onnx.with_name(onnx.name + ".json")
        if not cfg.is_file():
            continue
        try:
            speakers = int(json.loads(cfg.read_text(encoding="utf-8")).get("num_speakers", 1) or 1)
            culture = onnx.stem.split("-")[0].replace("_", "-")
        except (OSError, ValueError):
            continue
        models.append((onnx.stem, speakers, culture))
    rank = {name: i for i, name in enumerate(PREFERRED)}
    return sorted(models, key=lambda m: (rank.get(m[0], 99), m[0]))


_LIST_CACHE = [0.0, []]


def neural_voices():
    """Lista de voces neurales; cacheada 5 s porque el panel la consulta cada frame."""
    now = time.monotonic()
    if now - _LIST_CACHE[0] < 5.0:
        return list(_LIST_CACHE[1])
    _LIST_CACHE[1] = _scan_neural_voices()
    _LIST_CACHE[0] = now
    return list(_LIST_CACHE[1])


def _scan_neural_voices():
    if not piper_available():
        return []
    voices = []
    for name, speakers, culture in _installed_models():
        if speakers > 1:
            voices += [dict(name=f"{PREFIX}{name} #{i}", culture=culture) for i in range(speakers)]
        else:
            voices.append(dict(name=PREFIX + name, culture=culture))
    return voices


def _parse(voice):
    rest = voice[len(PREFIX):]
    speaker = None
    if " #" in rest:
        rest, _, num = rest.rpartition(" #")
        speaker = int(num) if num.isdigit() else None
    return rest.strip(), speaker


def _load(model):
    with _MODELS_LOCK:
        if model not in _MODELS:
            from piper import PiperVoice
            path = VOICES_DIR / f"{model}.onnx"
            if not path.is_file():
                raise RuntimeError(f"Voz neural no instalada: {model}")
            _MODELS[model] = PiperVoice.load(str(path))
        return _MODELS[model]


class NeuralVoice:
    def __init__(self, voice="", rate=0, volume=80):
        self.voice = str(voice)
        self.rate = max(-10, min(10, int(rate)))
        self.volume = max(0, min(100, int(volume)))

    installed_voices = staticmethod(neural_voices)

    def _synthesize(self, text, path):
        model, speaker = _parse(self.voice)
        voice = _load(model)
        # rate -10..10 -> length_scale 1.4..0.6 (menor = mas rapido)
        length_scale = round(1.0 - self.rate * 0.04, 3)
        with wave.open(str(path), "wb") as wav:
            if hasattr(voice, "synthesize_wav"):  # piper-tts >= 1.3
                from piper import SynthesisConfig
                cfg = SynthesisConfig(length_scale=length_scale)
                if speaker is not None:
                    cfg.speaker_id = speaker
                voice.synthesize_wav(text, wav, syn_config=cfg)
            else:  # piper-tts 1.2
                voice.synthesize(text, wav, speaker_id=speaker, length_scale=length_scale)
        self._apply_volume(path)

    def _apply_volume(self, path):
        if self.volume >= 100:
            return
        with wave.open(str(path), "rb") as wav:
            params = wav.getparams()
            frames = wav.readframes(params.nframes)
        if params.sampwidth != 2:
            return
        samples = array.array("h", frames)
        gain = self.volume / 100.0
        for i, value in enumerate(samples):
            samples[i] = int(value * gain)
        with wave.open(str(path), "wb") as wav:
            wav.setparams(params)
            wav.writeframes(samples.tobytes())

    def speak(self, text, cancel):
        if cancel.is_set() or not str(text).strip():
            return
        fd, name = tempfile.mkstemp(prefix="risan_voz_", suffix=".wav")
        os.close(fd)
        path = Path(name)
        try:
            self._synthesize(str(text), path)
            while not cancel.is_set():
                if _AUDIO_LOCK.acquire(timeout=.05):
                    try:
                        return self._play_locked(path, cancel)
                    finally:
                        _AUDIO_LOCK.release()
        finally:
            try:
                path.unlink()
            except OSError:
                pass

    @staticmethod
    def _play_locked(path, cancel):
        if cancel.is_set():
            return
        with wave.open(str(path), "rb") as wav:
            duration = wav.getnframes() / float(wav.getframerate() or 1)
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        end = time.monotonic() + duration + 0.15
        try:
            while time.monotonic() < end:
                if cancel.wait(.05):
                    return
        finally:
            winsound.PlaySound(None, 0)


_WINDOWS_LIST = []


def _windows_voice_for(language):
    """Primera voz de Windows del idioma pedido (lista cacheada)."""
    if not _WINDOWS_LIST:
        try:
            _WINDOWS_LIST.extend(WindowsVoice.installed_voices())
        except Exception:
            return ""
    return next((v["name"] for v in _WINDOWS_LIST if v["culture"].lower().startswith(language)), "")


class HybridVoice:
    """Voz neural si esta instalada; voz de Windows en caso contrario."""

    def __init__(self, voice="", rate=0, volume=80, language="es"):
        voice = str(voice)
        if not voice:
            neural = [v for v in neural_voices() if v["culture"].lower().startswith(language)]
            if neural:
                voice = neural[0]["name"]
            elif language != "es":
                voice = _windows_voice_for(language)
        if voice.startswith(PREFIX):
            self._engine = NeuralVoice(voice, rate, volume)
        else:
            self._engine = WindowsVoice(voice, rate, volume)
        self.voice = voice

    @classmethod
    def installed_voices(cls):
        voices = list(neural_voices())
        try:
            voices += WindowsVoice.installed_voices()
        except Exception:
            if not voices:
                raise
        return voices

    def speak(self, text, cancel):
        return self._engine.speak(text, cancel)
