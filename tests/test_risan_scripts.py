"""Pruebas de las funciones de la version Risan Apps (tests/risan/check_*.py).

Cada comprobacion es un script independiente que recibe la ruta de src/ y
termina con codigo 0 si todo va bien. Aqui se ejecutan todas con pytest.
"""
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = sorted((ROOT / "tests" / "risan").glob("check_*.py"))


@pytest.mark.timeout(240)
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.stem)
def test_risan_check(script):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")  # la consola de Windows no es UTF-8
    result = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), str(ROOT / "src")],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=230, cwd=str(ROOT), env=env)
    assert result.returncode == 0, (result.stdout[-3000:] + "\n" + result.stderr[-3000:])
