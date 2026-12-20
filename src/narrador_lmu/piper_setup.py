"""Install selected Spanish models using the same profile mapping as playback."""
import json
import os
from pathlib import Path
import subprocess
import sys

MODEL = "es_ES-davefx-medium"
SHARVARD = "es_ES-sharvard-medium"
PACKAGE = "piper-tts==1.9.2"
# Each entry represents one download, even for the two SHARVARD speakers.
CATALOG = {
    MODEL: ("DaveFX", 63),
    SHARVARD: ("SHARVARD (2 voces)", 77),
    "es_ES-carlfm-x_low": ("CarlFM", 28),
    "es_ES-mls_10246-low": ("MLS 10246", 63),
    "es_ES-mls_9972-low": ("MLS 9972", 63),
}


def profile():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PythonLMU"


def piper_home():
    # A Store Python can see a different directory from the parent cmd.exe.
    return (profile() / "piper").resolve()


def interpreter():
    # Resolve the actual file too. CreateProcess may not see virtualized paths.
    return (piper_home() / "venv" / "Scripts" / "python.exe").resolve()


def selected_models(models):
    result = tuple(dict.fromkeys(models))
    if not result or any(model not in CATALOG for model in result):
        raise ValueError("Selecciona al menos un modelo del catálogo de Piper.")
    return result


def choose():
    print("Español de España. SHARVARD incluye voz masculina y femenina.")
    for i, (name, mb) in enumerate(CATALOG.values(), 1):
        print(f"  {i}. {name} (~{mb} MB)")
    keys = list(CATALOG)
    while True:
        answer = input("Números separados por comas, T para todas, 0 para salir [1]: ").strip()
        if answer == "0":
            return ()
        if answer.lower() == "t":
            return tuple(keys)
        numbers = (answer or "1").replace(",", " ").split()
        if numbers and all(n in {str(i) for i in range(1, len(keys)+1)} for n in numbers):
            return selected_models(keys[int(n)-1] for n in numbers)
        print("Selección incorrecta. Ejemplo: 1,2")


def install(models=(MODEL,), *, background_run=None, progress=None):
    """CLI or UI worker. The UI supplies cancellable, hidden subprocesses."""
    import venv
    models = selected_models(models)
    report = dict(schema="pythonlmu.piper.install.v1", package=PACKAGE, models=models,
                  model=models[0], completed=[], ok=False, step="profile")
    log = profile() / "logs" / "piper_install.json"

    def stage(key, label):
        report["step"] = key
        if progress:
            progress(label)
        else:
            print(label, flush=True)

    def invoke(command):
        if background_run:
            background_run(command)
        else:
            subprocess.run(command, check=True)

    try:
        requested = profile() / "piper"
        requested.mkdir(parents=True, exist_ok=True)
        home = piper_home()
        report["redirected"] = home != requested
        if not background_run:
            print("Carpeta de Piper:", home, flush=True)
        stage("venv", "Preparando el entorno de Piper...")
        if background_run:
            if not interpreter().is_file() or not (home / "venv/Lib/site-packages/pip").is_dir():
                invoke([sys.executable, "-I", "-m", "venv", str(home / "venv")])
        else:
            venv.create(home / "venv", with_pip=True, clear=False, symlinks=False)
        report["step"] = "interpreter"
        python = interpreter()
        if not python.is_file():
            raise FileNotFoundError(f"No se encuentra el intérprete de Piper en {python}")
        cmd = [str(python), "-I"]
        # Avoid contacting the package index for additional voices on an existing setup.
        packages = home / "venv/Lib/site-packages"
        version = PACKAGE.split("==")[1]
        if (not background_run or not (packages / f"piper_tts-{version}.dist-info").is_dir()
                or not (packages / "piper_tts/__init__.py").is_file()):
            stage("install", "Preparando Piper...")
            invoke([*cmd, "-m", "pip", "install", "--only-binary=:all:", PACKAGE])
        stage("dependencies", "Comprobando dependencias...")
        invoke([*cmd, "-m", "pip", "check"])
        voices = home / "voices"
        worker = Path(__file__).with_name("piper_worker.py")
        for i, model in enumerate(models, 1):
            report["model"] = model
            label = f"{CATALOG[model][0]} ({i}/{len(models)})"
            stage("download", f"Descargando {label}...")
            invoke([*cmd, "-m", "piper_tts.download_voices", "--data-dir", str(voices), model])
            stage("synthesis", f"Probando {label}...")
            invoke([*cmd, str(worker), str(voices / (model + ".onnx")), "--check"])
            report["completed"].append(model)
        report.update(ok=True, step="complete")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        report["error"] = type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            report["exit_code"] = exc.returncode
        if background_run:
            raise
        print(f"Error en {report['step']}: {exc}", file=sys.stderr)
        return 1
    finally:
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(json.dumps(report, indent=2), encoding="utf-8")
            if not background_run:
                print("Diagnóstico:", log.resolve())
        except OSError as exc:
            if not background_run:
                print(f"No se pudo guardar el diagnóstico: {exc}", file=sys.stderr)


if __name__ == "__main__":
    selection = choose() if "--choose" in sys.argv else (MODEL,)
    sys.exit(install(selection) if selection else 2)
