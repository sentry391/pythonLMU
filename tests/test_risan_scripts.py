"""Pruebas de las funciones de la version Risan Apps (tests/risan/check_*.py).

Cada comprobacion es un script independiente que recibe la ruta de src/ y
termina con codigo 0 si todo va bien. Aqui se ejecutan todas con pytest.
"""
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = sorted((ROOT / "tests" / "risan").glob("check_*.py"))


@pytest.mark.timeout(240)
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.stem)
def test_risan_check(script):
    result = subprocess.run([sys.executable, "-I", str(script), str(ROOT / "src")],
                            capture_output=True, text=True, timeout=230, cwd=str(ROOT))
    assert result.returncode == 0, (result.stdout[-3000:] + "\n" + result.stderr[-3000:])
