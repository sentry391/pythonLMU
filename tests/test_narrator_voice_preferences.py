from narrador_lmu.voice_preferences import VoicePreferences


def test_defaults_and_corrupted_file(tmp_path):
    path = tmp_path / "voice.json"
    assert VoicePreferences.load(path) == VoicePreferences()
    path.write_text("{", encoding="utf-8")
    assert VoicePreferences.load(path) == VoicePreferences()


def test_round_trip(tmp_path):
    path = tmp_path / "config" / "voice.json"
    expected = VoicePreferences("both", "Voz española", 2, 65)
    expected.save(path)
    assert VoicePreferences.load(path) == expected
    assert not path.with_suffix(".tmp").exists()


def test_invalid_preferences_are_normalized():
    result = VoicePreferences.from_dict({
        "mode": "unknown", "voice": 123, "rate": 50, "volume": -5
    })
    assert result == VoicePreferences("text", "", 10, 0)
    assert VoicePreferences.from_dict({"rate": True, "volume": "50"}) == VoicePreferences()
