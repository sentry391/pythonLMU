import os
import subprocess
import sys
from pathlib import Path


def test_settings_import_isolated():
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root / "src")
    code = (
        "import sys; "
        "from services import SettingsService; "
        "assert SettingsService is not None; "
        "assert 'services.telemetry_data_service' not in sys.modules; "
        "assert not any(k.endswith('lmu_sdk') for k in sys.modules)"
    )
    subprocess.run([sys.executable, "-c", code], cwd=root,
                   env=env, check=True, timeout=20)
