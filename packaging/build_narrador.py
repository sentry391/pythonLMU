"""Build the frozen NarradorLMU 0.15 without changing its published source."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from urllib.request import build_opener, ProxyHandler, Request
import zipfile

EXPECTED = {
    "narrador.py": "a5871f348a02b2a83c8ddb1d64e35c2b182c16f26aeef35fe6d8430d07933dee",
    "banner.html": "608641470b3d7ac45b7a6ea52c92e70de0d019d1c335369914d18283dee4a3e8",
    "bridge.py": "213a4c1fb64ab509a7a4f2851879a90f30429522cd7ea978fa32de1479274b3d",
    "energy_news.py": "4b81f89a6cc1460b5d650f9c7967d0af977ef0c8bfc2578759ef0a9d11f5f923",
    "pace_news.py": "cc482bdd95250e381ba1595a2f94248759af0d77dde35f3368e0017303931913",
    "pit_news.py": "743001e5622530c264c4fe16583b601bfa83f366a4d5b7566eeb0c92b7dedb8c",
    "position_news.py": "b7022bdb7948cf4c761432f4dbd1a22bc50edb3c40aecce923ce79a71f378441",
    "secondary_news.py": "3cfe54d7488bc363ee9da3a233fe53a908702ae7c836fa110cff4d8c54232e89",
    "sporting_memory.py": "62ef8706c1e8bd9fea2a37e29d85aef1eb99dd1aa05f590e11a618e0c88b8841",
    "timed_news.py": "7c63c0c5b418fbca8c8deac7d9547132ae0d3ba2cb0901755211da79207ba8bf",
    "README.txt": "f902f639fa199e302b56ef7f50420313b89da5e3525e58156ac6548292d5b461",
    "abrir_configuracion_edge.bat": "62f824358f1c8364f9ea126c5533d8ea4ae45e90168d2e42f3f61eae67dff310",
    "test_bridge.py": "7f45d9840891cea7640da15a70ede81f812bc33e5fa0a87090578bf26c58cc55",
    "test_editorial_rotation.py": "19308992ce9bc96b1008061a8c543ebff81183b8f4babd218c339770cbd4c8f2",
    "test_energy_news.py": "3c1a17069b4a0b41dfefe9bbd779de90c5930f078b23f4b35b90ad159755d2ad",
    "test_narrador.py": "4d493533c656077838092ee6f376fd45264c83a82ab6602aab95cdceee970b9e",
    "test_pace_news.py": "6ba6413d393ec14c3ff7fd7ade34d110e9c7141ae65a35d528789e43c0edae83",
    "test_pit_news.py": "22c3c4de4b5a75c530b58ceb7dafc32d6fa8fd23fb6e45f09aca4eec4beae26f",
    "test_position_news.py": "9e09ea5ea8abf7fc898d454a39cd6ceafdaf187fa6b51f338d526bf2e5c2a70a",
    "test_race_summary.py": "d99c0f97bda068b3fa72b5969c08a0874544777777fb6cac822e79abd5e35390",
    "test_replay_banner.py": "0bb68708085a5ddb87c893be25df893bf333e8e252d9fe4de77578395e0fa18a",
    "test_secondary_news.py": "0d519cae7ac6818b7b558e8c29438314ae81a2e2adc4e5d2c6b162f05b350d3f",
    "test_sporting_memory.py": "1afcd6f0b7aa2fb9a86bbfbba09ea1bc503b60ebecafd887e1da7b3b063e96a5",
    "test_story_director.py": "484d2ea25f793f6b173b3e2d2f7e767fc35d1b4b0f6a89aa7de62dc435904831",
    "test_timed_news.py": "0a9e212713bf933b7dc61c16a3820536cadf95933ce877646f4fc2d34519f5e1",
}
ENTRY = '''import multiprocessing
from pathlib import Path
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    import narrador
    root = Path(sys.executable).resolve().parent
    narrador.ROOT = root
    narrador.SETTINGS = root / "settings.json"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    narrador.main()
'''


def find_source(archive, depth=0):
    """Read only allowlisted files; never extract arbitrary archive paths."""
    infos = {i.filename: i for i in archive.infolist()}
    for name in infos:
        if PurePosixPath(name).name != "narrador.py":
            continue
        prefix = name[:-len("narrador.py")]
        if not all(prefix + key in infos for key in EXPECTED):
            continue
        result = {}
        for key, digest in EXPECTED.items():
            entry = infos[prefix + key]
            if entry.file_size > 256_000:
                break
            data = archive.read(entry)
            if hashlib.sha256(data).hexdigest() != digest:
                break
            result[key] = data
        if len(result) == len(EXPECTED):
            return result
    if depth < 2:
        for entry in infos.values():
            if entry.filename.lower().endswith(".zip") and entry.file_size <= 32_000_000:
                try:
                    with zipfile.ZipFile(io.BytesIO(archive.read(entry))) as nested:
                        result = find_source(nested, depth + 1)
                        if result:
                            return result
                except zipfile.BadZipFile:
                    continue
    return None


def smoke(dist):
    opener = build_opener(ProxyHandler({}))
    base = "http://127.0.0.1:8765"
    exe = dist / "NarradorLMU.exe"
    settings = dist / "settings.json"
    assert not settings.exists()
    # Do not accidentally test another already-running narrator.
    try:
        with opener.open(base + "/api/state", timeout=1):
            pass
    except OSError:
        pass
    else:
        raise RuntimeError("Port 8765 already serves an HTTP endpoint")
    proc = subprocess.Popen([str(exe)], cwd=tempfile.gettempdir())
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError("Frozen narrator stopped early")
            try:
                with opener.open(base + "/api/state", timeout=1) as response:
                    state = json.load(response)
                if state["source"] == "demo" and state["status"] != "waiting":
                    break
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(.5)
        else:
            raise RuntimeError("Frozen DEMO did not become ready")
        with opener.open(base + "/overlay", timeout=3) as response:
            assert response.read() == (dist / "banner.html").read_bytes()
        request = Request(base + "/api/settings", data=b'{"height":30}', headers={
            "Origin": base, "Content-Type": "application/json"}, method="POST")
        with opener.open(request, timeout=3) as response:
            assert json.load(response)["height"] == 30
        assert json.loads(settings.read_text(encoding="utf-8"))["height"] == 30
        with opener.open(base + "/api/state", timeout=3) as response:
            assert json.load(response)["settings"]["height"] == 30
        print("Frozen DEMO, HTTP overlay, settings persistence OK")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        settings.unlink(missing_ok=True)
        (dist / "settings.tmp").unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    with zipfile.ZipFile(args.archive) as archive:
        source = find_source(archive)
    if source is None:
        raise SystemExit("Exact NarradorLMU 0.15 source not found; supply original NarradorLMU-0.15.zip")
    output = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="NarradorLMU build ") as tmp:
        root = Path(tmp)
        for name, data in source.items():
            (root / name).write_bytes(data)
        subprocess.run([sys.executable, "-m", "unittest", "discover", "-v"], cwd=root, check=True)
        if args.verify_only:
            return
        if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or struct.calcsize("P") != 8:
            raise SystemExit("Build requires Windows / Python 3.12 x64")
        (root / "portable_entry.py").write_text(ENTRY, encoding="utf-8")
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                        "--onedir", "--console", "--noupx", "--name", "NarradorLMU",
                        "--paths", str(root), "portable_entry.py"], cwd=root, check=True)
        dist = root / "dist" / "NarradorLMU"
        for name in ("banner.html", "README.txt", "abrir_configuracion_edge.bat"):
            shutil.copy2(root / name, dist)
        launches = {"start_bridge": "--bridge", "start_live": "--live", "start_demo": ""}
        for mode in ("energy", "memory", "pace", "replay", "strategy", "qualifying", "practice"):
            launches["start_demo_" + ("timed" if mode == "qualifying" else mode)] = "--demo-session " + mode
        for name, options in launches.items():
            (dist / (name + ".bat")).write_text(
                '@echo off\ncd /d "%~dp0"\nNarradorLMU.exe ' + options + ' %*\npause\n',
                encoding="ascii")
        (dist / "PORTABLE.txt").write_text(
            "NarradorLMU 0.15 portable (test candidate)\n"
            "Extract all files to a writable folder; keep _internal and banner.html.\n"
            "No separate Python installation is needed. Copy your previous settings.json if desired.\n"
            "Start start_demo.bat for DEMO or start_bridge.bat with PythonLMU.\n"
            "OBS URL: http://127.0.0.1:8765/overlay\n"
            "Unsigned test build; review licenses and verify in Windows before publishing.\n",
            encoding="utf-8")
        subprocess.run([sys.executable, "-m", "pip", "freeze"], stdout=(dist / "build-environment.txt").open("w"), check=True)
        # Python and PyInstaller licenses are build-time redistribution review inputs.
        import importlib.metadata
        notice = dist / "third-party-notices"
        notice.mkdir()
        python_license = Path(sys.base_prefix) / "LICENSE.txt"
        if python_license.is_file():
            shutil.copy2(python_license, notice / "Python-LICENSE.txt")
        for package in ("pyinstaller", "altgraph", "pyinstaller-hooks-contrib"):
            meta = importlib.metadata.distribution(package)
            for item in meta.files or ():
                if ".dist-info" in str(item) and item.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                    shutil.copy2(meta.locate_file(item), notice / (package + "-" + item.name))
        smoke(dist)
        stem = output / "NarradorLMU-0.15-portable-windows-x64"
        zip_path = Path(shutil.make_archive(str(stem), "zip", root_dir=dist.parent, base_dir=dist.name))
        digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        zip_path.with_suffix(".zip.sha256").write_text(digest + "  " + zip_path.name + "\n", encoding="ascii")


if __name__ == "__main__":
    main()
