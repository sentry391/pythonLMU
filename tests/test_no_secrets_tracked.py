"""La clave del Stream Deck y los datos de cada instalación no pueden ir en el repositorio
(git archive los metería en el ZIP de la beta)."""
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PRIVATE = ("config/stream_deck_clave.txt", "config/campeonato.json")


def test_installation_secrets_are_not_tracked():
    try:
        tracked = subprocess.run(["git", "ls-files", *PRIVATE], cwd=ROOT, capture_output=True,
                                 text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("sin git")
    assert tracked == [], f"Archivos privados en el repositorio: {tracked}"
