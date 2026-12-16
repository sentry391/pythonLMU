from types import SimpleNamespace
from unittest.mock import Mock
from narrador_lmu.live_voice import LiveVoice
from narrador_lmu.narrador import voice_output_state
from narrador_lmu.voice_preferences import VoicePreferences


def test_voice_only_waits_for_confirmed_playback_and_recovers():
    prefs = VoicePreferences("voice")
    queue = Mock()
    queue.snapshot.return_value = {"error": None, "counts": {"completed": 0}}
    voice = LiveVoice(lambda: prefs, engine=Mock(), queue_factory=Mock(return_value=queue))
    server = SimpleNamespace(voice_preferences=lambda: prefs, live_voice=voice)
    assert voice_output_state(server)["output_mode"] == "text"
    voice.observe(1, {"status": "waiting"})
    assert voice_output_state(server)["voice_health"] == "starting"
    queue.snapshot.return_value = {"error": None, "counts": {"completed": 1}}
    assert voice_output_state(server)["output_mode"] == "voice"
    queue.snapshot.return_value = {"error": "RuntimeError", "counts": {"completed": 1}}
    state = voice_output_state(server)
    assert state["requested_output_mode"] == "voice"
    assert state["output_mode"] == "text"
    assert state["voice_health"] == "failed"
    queue.snapshot.return_value = {"error": None, "counts": {"completed": 2}}
    assert voice_output_state(server)["output_mode"] == "voice"


def test_voice_preferences_error_keeps_text_visible():
    server = SimpleNamespace(voice_preferences=Mock(side_effect=RuntimeError))
    assert voice_output_state(server)["output_mode"] == "text"
    assert voice_output_state(server)["voice_health"] == "failed"
