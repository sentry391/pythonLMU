from unittest.mock import Mock
from narrador_lmu.voice_editorial import VoiceEditorial


def story(title="MEJOR VUELTA PERSONAL", status="live"):
    return dict(status=status, title=title, name="Piloto", category="GT3",
                story="Mejora confirmada", metric="1:40")


def test_priority_and_stable_signature():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    adapter.observe(1, story())
    first = queue.submit.call_args
    adapter.observe(1, dict(story(), clock=99))
    assert queue.submit.call_args == first
    adapter.observe(1, story("INCIDENTE REGISTRADO"))
    assert queue.submit.call_args.kwargs["priority"] == 100
    assert queue.clear.call_count == 1


def test_generic_telemetry_not_spoken():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    assert not adapter.observe(1, story("TIEMPOS DE SESIÓN"))
    queue.submit.assert_not_called()


def test_replay_and_session_changes_clear_old_speech():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    adapter.observe(1, story())
    adapter.observe(1, story("IMÁGENES EN REPETICIÓN", "replay"))
    adapter.observe(2, story())
    adapter.observe(2, {"status": "waiting"})
    assert queue.clear.call_count == 4
    assert adapter.context is None
