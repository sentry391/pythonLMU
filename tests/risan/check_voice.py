"""Voz del narrador (Risan Apps sobre el motor Piper de pythonLMU):
nombres antiguos 'Neural · ...' y voz automática según el idioma."""
import sys, os, tempfile, json
from pathlib import Path
SRC = sys.argv[1]; sys.path.insert(0, SRC)
home = Path(tempfile.mkdtemp()); os.environ["LOCALAPPDATA"] = str(home)
from narrador_lmu import local_voice as lv
from narrador_lmu.piper_setup import piper_home, SHARVARD
assert lv.legacy_name("Neural · es_ES-davefx-medium") == "Piper: es_ES-davefx-medium"
assert lv.legacy_name("Neural · es_ES-sharvard-medium #1") == "Piper: es_ES-sharvard-medium (femenina)"
assert lv.legacy_name("Microsoft Helena Desktop") == "Microsoft Helena Desktop"
print("nombres antiguos: OK")
# Sin Piper instalado: automático en español = Windows por defecto ("")
assert lv.voice_for_language("", "es") == ""
# Con Piper instalado (interprete y modelos simulados)
py = piper_home() / "venv" / "Scripts"; py.mkdir(parents=True); (py / "python.exe").write_bytes(b"")
voices = piper_home() / "voices"; voices.mkdir(parents=True)
for m in ("es_ES-davefx-medium", SHARVARD):
    (voices / (m + ".onnx")).write_bytes(b"x"); (voices / (m + ".onnx.json")).write_text("{}")
auto = lv.voice_for_language("", "es"); print("automática en español:", auto)
assert auto.startswith("Piper: es_ES-")
lv.installed_voices = lambda: [dict(name="Piper: es_ES-davefx-medium", culture="es-ES"),
                               dict(name="Microsoft Zira Desktop", culture="en-US")]
assert lv.voice_for_language("", "en") == "Microsoft Zira Desktop"
assert lv.voice_for_language("Neural · es_ES-davefx-medium", "en") == "Piper: es_ES-davefx-medium"
print("OK voz del narrador")
