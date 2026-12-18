from unittest.mock import Mock
from narrador_lmu.live_voice import LiveVoice
from narrador_lmu.voice_preferences import VoicePreferences


def test_default_text_mode_never_creates_audio_worker():
    factory = Mock()
    engine = Mock()
    voice = LiveVoice(lambda: VoicePreferences(), engine=engine, queue_factory=factory)
    voice.observe(1, {"status": "live"})
    engine.assert_not_called()
    factory.assert_not_called()


def test_combined_mode_uses_final_story_and_stops_on_disable():
    prefs = [VoicePreferences("both")]
    queue = Mock()
    queue.snapshot.return_value = {"error": None}
    queue.close.return_value = True
    voice = LiveVoice(lambda: prefs[0], engine=Mock(), queue_factory=Mock(return_value=queue))
    voice.observe(1, dict(status="live", title="MEJOR VUELTA PERSONAL",
                          name="Piloto", story="Mejora confirmada"))
    assert queue.submit.call_args.args[1] == "Mejora confirmada"
    prefs[0] = VoicePreferences()
    voice.observe(1, {"status": "live"})
    queue.close.assert_called_once_with(timeout=0)
    assert voice.queue is None


def test_no_overlapping_workers_when_previous_worker_is_stopping():
    prefs = [VoicePreferences("both")]
    queue = Mock()
    queue.snapshot.return_value = {"error": None}
    queue.close.return_value = False
    factory = Mock(return_value=queue)
    voice = LiveVoice(lambda: prefs[0], engine=Mock(), queue_factory=factory)
    voice.observe(1, {"status": "waiting"})
    prefs[0] = VoicePreferences("both", volume=50)
    voice.observe(1, {"status": "waiting"})
    assert factory.call_count == 1


def test_rapid_mode_reversal_replaces_closed_queue():
    prefs = [VoicePreferences("both")]
    old, new = Mock(), Mock()
    old.snapshot.return_value = {"error": None, "counts": {"started": 1, "cancelled": 1}}
    new.snapshot.return_value = {"error": None}
    old.close.side_effect = [False, True]
    factory = Mock(side_effect=[old, new])
    voice = LiveVoice(lambda: prefs[0], engine=Mock(), queue_factory=factory)
    voice.observe(1, {"status": "waiting"})
    prefs[0] = VoicePreferences()
    voice.observe(1, {"status": "waiting"})
    prefs[0] = VoicePreferences("both")
    voice.observe(1, {"status": "waiting"})
    assert voice.queue is new
    assert voice.diagnostic_snapshot()["counts"]["cancelled"] == 1


def test_voice_diagnostics_include_worker_text_and_outcome():
    queue = Mock()
    started = dict(key="lap", text="un minuto y 23 segundos", sequence=1)
    finished = dict(started, outcome="completed", duration_ms=500)
    queue.snapshot.return_value = dict(error=None, last_started=started, last_finished=finished)
    voice = LiveVoice(lambda: VoicePreferences("both"), engine=Mock(),
                      queue_factory=Mock(return_value=queue))
    voice.observe(1, dict(status="live", title="MEJOR VUELTA PERSONAL",
                          name="Piloto", story="Mejora confirmada"))
    result = voice.diagnostic_snapshot()
    assert result["last_started"] == started
    assert result["last_finished"] == finished



def test_voice_diagnostics_distinguish_runtime_instances():
    first = LiveVoice(lambda: VoicePreferences())
    second = LiveVoice(lambda: VoicePreferences())
    run_id = first.diagnostic_snapshot()["run_id"]
    assert run_id == first.diagnostic_snapshot()["run_id"]
    assert run_id != second.diagnostic_snapshot()["run_id"]
