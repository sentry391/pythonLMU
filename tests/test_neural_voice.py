"""Voz neural en castellano (Piper) con respaldo a la voz de Windows."""
import json
import sys
import threading
import types
import wave

import pytest

from narrador_lmu import neural_voice as nv


class FakePiperVoice:
    loaded = []

    @classmethod
    def load(cls, path):
        cls.loaded.append(path)
        return cls()

    def synthesize_wav(self, text, wav, syn_config=None):
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        wav.writeframes((b"\x10\x27" * 2205))  # 0,1 s a amplitud 10000
        self.config = syn_config


class FakeConfig:
    def __init__(self, length_scale=1.0):
        self.length_scale = length_scale
        self.speaker_id = None


@pytest.fixture
def voices(tmp_path, monkeypatch):
    piper = types.ModuleType("piper")
    piper.PiperVoice = FakePiperVoice
    piper.SynthesisConfig = FakeConfig
    monkeypatch.setitem(sys.modules, "piper", piper)
    monkeypatch.setattr(nv, "VOICES_DIR", tmp_path)
    nv._MODELS.clear()
    nv._LIST_CACHE[:] = [0.0, []]

    def install(name, speakers=1):
        (tmp_path / f"{name}.onnx").write_bytes(b"onnx")
        (tmp_path / f"{name}.onnx.json").write_text(json.dumps({"num_speakers": speakers}), encoding="utf-8")
    return install


def test_lists_castilian_voices_in_preferred_order(voices):
    voices("es_ES-sharvard-medium", speakers=2)
    voices("es_ES-davefx-medium")
    names = [v["name"] for v in nv.neural_voices()]
    assert names == ["Neural · es_ES-davefx-medium",
                     "Neural · es_ES-sharvard-medium #0",
                     "Neural · es_ES-sharvard-medium #1"]
    assert all(v["culture"] == "es-ES" for v in nv.neural_voices())


def test_model_without_config_is_ignored(voices, tmp_path):
    (tmp_path / "es_ES-roto-medium.onnx").write_bytes(b"onnx")
    assert nv.neural_voices() == []


def test_automatic_voice_prefers_neural_when_installed(voices):
    voices("es_ES-davefx-medium")
    hybrid = nv.HybridVoice("", 0, 80)
    assert hybrid.voice == "Neural · es_ES-davefx-medium"
    assert isinstance(hybrid._engine, nv.NeuralVoice)


def test_without_neural_voices_behaviour_is_unchanged(voices, monkeypatch):
    created = []
    monkeypatch.setattr(nv, "WindowsVoice", lambda *a: created.append(a) or "windows")
    assert nv.HybridVoice("", 2, 70)._engine == "windows"
    assert nv.HybridVoice("Microsoft Helena Desktop", 0, 80)._engine == "windows"
    assert created == [("", 2, 70), ("Microsoft Helena Desktop", 0, 80)]


def test_without_piper_package_no_neural_voice_is_offered(voices, monkeypatch):
    voices("es_ES-davefx-medium")
    monkeypatch.setitem(sys.modules, "piper", None)
    nv._LIST_CACHE[:] = [0.0, []]
    assert nv.neural_voices() == []


def test_synthesis_uses_speaker_rate_and_volume(voices, tmp_path):
    voices("es_ES-sharvard-medium", speakers=2)
    voice = nv.NeuralVoice("Neural · es_ES-sharvard-medium #1", rate=5, volume=50)
    out = tmp_path / "frase.wav"
    voice._synthesize("Nueva mejor vuelta.", out)
    engine = nv._MODELS["es_ES-sharvard-medium"]
    assert engine.config.speaker_id == 1
    assert engine.config.length_scale == pytest.approx(0.8)
    with wave.open(str(out), "rb") as wav:
        first = int.from_bytes(wav.readframes(1), "little", signed=True)
    assert first == 5000


def test_cancelled_or_empty_text_is_not_synthesized(voices):
    voices("es_ES-davefx-medium")
    voice = nv.NeuralVoice("Neural · es_ES-davefx-medium")
    cancel = threading.Event()
    voice.speak("   ", cancel)
    cancel.set()
    voice.speak("Hola", cancel)
    assert nv._MODELS == {}


def test_installed_voices_lists_neural_first_then_windows(voices, monkeypatch):
    voices("es_ES-davefx-medium")

    class Windows:
        @staticmethod
        def installed_voices():
            return [dict(name="Microsoft Helena Desktop", culture="es-ES")]
    monkeypatch.setattr(nv, "WindowsVoice", Windows)
    assert [v["name"] for v in nv.HybridVoice.installed_voices()] == [
        "Neural · es_ES-davefx-medium", "Microsoft Helena Desktop"]
