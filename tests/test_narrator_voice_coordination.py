import threading
from unittest.mock import patch
from narrador_lmu.windows_voice import WindowsVoice
from narrador_lmu.voice_controls import VoiceControls


def test_cancelled_wait_for_audio_lock():
    cancel = threading.Event()
    entered = threading.Event()
    def work():
        entered.set()
        WindowsVoice().speak("test", cancel)
    with patch("narrador_lmu.windows_voice._AUDIO_LOCK") as lock, patch.object(WindowsVoice, "_speak_locked") as speak:
        lock.acquire.side_effect = lambda **kwargs: cancel.wait(.01) and False
        worker = threading.Thread(target=work)
        worker.start()
        try:
            assert entered.wait(1)
            cancel.set()
            worker.join(2)
            assert not worker.is_alive()
            speak.assert_not_called()
        finally:
            cancel.set()
            worker.join(2)


def test_preview_rejected_in_automatic_voice_mode(tmp_path):
    controls = VoiceControls(tmp_path / "voice.json")
    try:
        assert controls.configure(mode="both")
        assert not controls.preview()
        assert controls.snapshot()["state"] == "idle"
    finally:
        assert controls.close()
