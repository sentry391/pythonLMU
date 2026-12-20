import sys, types, tempfile, json, wave, array, threading, os
from pathlib import Path
SRC = sys.argv[1]; sys.path.insert(0, SRC)
vdir = Path(tempfile.mkdtemp()); os.environ["RISAN_VOICES_DIR"] = str(vdir)
(vdir/"es_ES-davefx-medium.onnx").write_bytes(b"x"); (vdir/"es_ES-davefx-medium.onnx.json").write_text(json.dumps({"num_speakers":1}))
(vdir/"es_ES-sharvard-medium.onnx").write_bytes(b"x"); (vdir/"es_ES-sharvard-medium.onnx.json").write_text(json.dumps({"num_speakers":2}))
# piper stub, API 1.3 (synthesize_wav + SynthesisConfig)
piper = types.ModuleType("piper"); seen = {}
class SynthesisConfig:
    def __init__(self, length_scale=None): self.length_scale = length_scale; self.speaker_id = None
class PiperVoice:
    @staticmethod
    def load(p): seen["load"] = p; return PiperVoice()
    def synthesize_wav(self, text, wav, syn_config=None):
        seen["text"], seen["ls"], seen["spk"] = text, syn_config.length_scale, syn_config.speaker_id
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(22050)
        wav.writeframes(array.array("h", [10000] * 2205).tobytes())
piper.PiperVoice, piper.SynthesisConfig = PiperVoice, SynthesisConfig
sys.modules["piper"] = piper
from narrador_lmu import neural_voice as nv
names = [v["name"] for v in nv.neural_voices()]
print(names)
assert names[0] == "Neural · es_ES-davefx-medium" and "Neural · es_ES-sharvard-medium #1" in names
h = nv.HybridVoice("", rate=5, volume=50)
assert isinstance(h._engine, nv.NeuralVoice) and h.voice == names[0]
w = nv.HybridVoice("Microsoft Helena Desktop")
assert type(w._engine).__name__ == "WindowsVoice"
# synthesis + volume without playback
eng = nv.NeuralVoice("Neural · es_ES-sharvard-medium #1", rate=5, volume=50)
out = Path(tempfile.mkdtemp()) / "t.wav"
eng._synthesize("Fuoco lidera la carrera", out)
with wave.open(str(out)) as f: s = array.array("h", f.readframes(f.getnframes()))
print(seen["text"], "length_scale", seen["ls"], "locutor", seen["spk"], "muestra", s[0])
assert seen["ls"] == 0.8 and seen["spk"] == 1 and s[0] == 5000
# old API 1.2 fallback
del PiperVoice.synthesize_wav
def synth_old(self, text, wav, speaker_id=None, length_scale=None):
    seen["old"] = (speaker_id, length_scale); wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(22050); wav.writeframes(b"\0\0"*10)
PiperVoice.synthesize = synth_old
nv._MODELS.clear()
nv.NeuralVoice("Neural · es_ES-davefx-medium", rate=-10)._synthesize("hola", out)
print("API antigua:", seen["old"]); assert seen["old"] == (None, 1.4)
# installed_voices merges (Windows part fails on Linux -> neural only)
print(len(nv.HybridVoice.installed_voices()), "voces listadas")
# no piper -> empty, Windows fallback
del sys.modules["piper"]; nv._LIST_CACHE[0] = 0
import builtins; real = builtins.__import__
builtins.__import__ = lambda n, *a, **k: (_ for _ in ()).throw(ImportError()) if n == "piper" else real(n, *a, **k)
assert nv.neural_voices() == [] and type(nv.HybridVoice("")._engine).__name__ == "WindowsVoice"
print("OK voz")
