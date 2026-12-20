"""Descarga las voces neurales en español (Piper) a la carpeta voices/.

Uso: instalar_voz_neural.bat (o python scripts/instalar_voz_neural.py)
Solo descarga archivos que falten. Fuente: huggingface.co/rhasspy/piper-voices
"""
import sys
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
VOICES = {
    "es_ES-davefx-medium": "es/es_ES/davefx/medium/",      # hombre, España
    "es_ES-sharvard-medium": "es/es_ES/sharvard/medium/",  # 2 locutores, España
    "en_GB-alan-medium": "en/en_GB/alan/medium/",          # ingles (narrador en English)
}
DEST = Path(__file__).resolve().parents[1] / "voices"


def download(url, target):
    tmp = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r   {target.name}: {done * 100 // total}%", end="", flush=True)
    tmp.replace(target)
    print(f"\r   {target.name}: listo        ")


def main():
    DEST.mkdir(exist_ok=True)
    failed = False
    for name, folder in VOICES.items():
        print(f"Voz {name}")
        for suffix in (".onnx", ".onnx.json"):
            target = DEST / f"{name}{suffix}"
            if target.is_file() and target.stat().st_size > 0:
                print(f"   {target.name}: ya instalada")
                continue
            try:
                download(BASE + folder + name + suffix, target)
            except Exception as exc:
                failed = True
                print(f"\n   ERROR descargando {target.name}: {exc}")
    try:
        import piper  # noqa: F401
    except Exception as exc:
        print(f"ERROR: el paquete piper-tts no se puede cargar: {exc}")
        return 1
    print("Voces instaladas en", DEST)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
