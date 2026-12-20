"""Install the optional voice with the same profile mapping used for playback."""
import json
import os
from pathlib import Path
import subprocess
import sys

MODEL = "es_ES-davefx-medium"
PACKAGE = "piper-tts==1.9.2"


def profile():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PythonLMU"


def piper_home():
    # A Store Python can see a different directory from the parent cmd.exe.
    return (profile() / "piper").resolve()


def interpreter():
    # Resolve the actual file too. CreateProcess may not see virtualized paths.
    return (piper_home() / "venv" / "Scripts" / "python.exe").resolve()


def install():
    import venv
    report = dict(schema="pythonlmu.piper.install.v1", package=PACKAGE,
                  model=MODEL, ok=False, step="profile")
    log = profile() / "logs" / "piper_install.json"
    try:
        requested = profile() / "piper"
        requested.mkdir(parents=True, exist_ok=True)
        home = piper_home()
        report["redirected"] = home != requested
        print("Carpeta de Piper:", home, flush=True)
        report["step"] = "venv"
        venv.create(home / "venv", with_pip=True, clear=False, symlinks=False)
        report["step"] = "interpreter"
        python = interpreter()
        if not python.is_file():
            raise FileNotFoundError(f"No se encuentra el intérprete de Piper en {python}")
        voices = home / "voices"
        worker = Path(__file__).with_name("piper_worker.py")
        for stage, args in (
            ("install", ["-m", "pip", "install", "--only-binary=:all:", PACKAGE]),
            ("dependencies", ["-m", "pip", "check"]),
            ("download", ["-m", "piper_tts.download_voices", "--data-dir", str(voices), MODEL]),
            ("synthesis", [str(worker), str(voices / (MODEL + ".onnx")), "--check"]),
        ):
            report["step"] = stage
            subprocess.run([str(python), "-I", *args], check=True)
        report.update(ok=True, step="complete")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        report["error"] = type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            report["exit_code"] = exc.returncode
        print(f"Error en {report['step']}: {exc}", file=sys.stderr)
        return 1
    finally:
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print("Diagnóstico:", log.resolve())
        except OSError as exc:
            print(f"No se pudo guardar el diagnóstico: {exc}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(install())
