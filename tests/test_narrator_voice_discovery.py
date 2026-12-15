import json
from unittest.mock import patch
from types import SimpleNamespace
import pytest
from narrador_lmu.windows_voice import WindowsVoice


def test_spanish_voices_first():
    rows = [{"name": "English", "culture": "en-US"},
            {"name": "Español", "culture": "es-ES"},
            {"name": "invalid"}]
    result = SimpleNamespace(stdout=json.dumps(rows).encode("utf-8"))
    with patch.object(WindowsVoice, "executable", return_value="powershell.exe"), patch(
        "narrador_lmu.windows_voice.subprocess.run", return_value=result
    ) as run:
        voices = WindowsVoice.installed_voices()
        assert [v["culture"] for v in voices] == ["es-ES", "en-US"]
        assert run.call_args.kwargs["timeout"] == 10


def test_invalid_voice_response():
    with patch.object(WindowsVoice, "executable", return_value="powershell.exe"), patch(
        "narrador_lmu.windows_voice.subprocess.run",
        return_value=SimpleNamespace(stdout=b"{}")
    ):
        with pytest.raises(ValueError):
            WindowsVoice.installed_voices()
