import json
import threading
from unittest.mock import patch, MagicMock

from narrador_lmu.windows_voice import WindowsVoice


def test_voice_settings_bounded():
    voice = WindowsVoice(rate=99, volume=-1)
    assert voice.rate == 10
    assert voice.volume == 0


def test_cancelled_request_does_not_launch_process():
    cancel = threading.Event()
    cancel.set()
    with patch("narrador_lmu.windows_voice.subprocess.Popen") as launch:
        WindowsVoice().speak("Hola", cancel)
        launch.assert_not_called()


def test_text_passed_as_json_not_command():
    text = 'María; "$(example)"'
    process = MagicMock()
    process.__enter__.return_value = process
    process.poll.return_value = 0
    process.returncode = 0
    process.communicate.return_value = (b"example WAV", None)
    cancel = threading.Event()
    with patch("narrador_lmu.application_audio.play") as play, patch.object(WindowsVoice, "executable", return_value="powershell.exe"), patch(
        "narrador_lmu.windows_voice.subprocess.Popen", return_value=process
    ) as launch:
        WindowsVoice("Voice", 1, 70).speak(text, cancel)
        play.assert_called_once_with(b"example WAV", cancel)
        payload = process.communicate.call_args.args[0]
        assert "SetOutputToDefaultAudioDevice" not in launch.call_args.args[0][-1]
        assert json.loads(payload)["text"] == text
        assert json.loads(payload)["volume"] == 70
        assert text not in launch.call_args.args[0][-1]
