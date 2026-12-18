from unittest.mock import Mock
import pytest
from narrador_lmu.voice_editorial import VoiceEditorial, spoken_story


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


@pytest.mark.parametrize("visual,spoken", [
    ("1:16,728", "un minuto, 16 segundos y 728 milisegundos"),
    ("2:05.123", "2 minutos, 5 segundos y 123 milisegundos"),
    ("1:00,000", "un minuto"),
    ("0:01,001", "un segundo y un milisegundo"),
    ("0,35 s", "350 milisegundos"),
    ("1,25 s", "un segundo y 250 milisegundos"),
    ("1,00 s", "un segundo"),
    ("0,00 s", "cero segundos"),
    ("8 ms", "8 milisegundos"),
    ("1243 ms", "un segundo y 243 milisegundos"),
    ("2000 ms", "2 segundos"),
    ("0 ms", "cero milisegundos"),
    ("1 ms", "un milisegundo"),
    ("P16 de GT3, VE 72%, coche 728, reloj 12:34:56.", "P16 de GT3, VE 72%, coche 728, reloj 12:34:56."),
])
def test_spoken_time_units(visual, spoken):
    assert spoken_story(visual) == spoken


def test_speech_conversion_does_not_change_visual_story():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    data = dict(story(), story="Mejora en 0,35 s: 1:16,728.", metric="1:16,728")
    adapter.observe(1, data)
    assert queue.submit.call_args.args[1] == "Mejora en 350 milisegundos: un minuto, 16 segundos y 728 milisegundos."
    assert data["story"] == "Mejora en 0,35 s: 1:16,728."
    assert data["metric"] == "1:16,728"


def test_personal_best_has_distinct_spoken_time_and_improvement():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    data = dict(story(), story="Piloto marca 1:23,861 en LMP3, mejorando en 0,24 s.",
                metric="1:23,861",
                voice_story="Piloto, de la categoría LMP3, marca un tiempo de 1:23,861, mejorando su marca anterior en 243 ms.")
    adapter.observe(1, data)
    assert queue.submit.call_args.args[1] == (
        "Piloto, de la categoría LMP3, marca un tiempo de un minuto, 23 segundos y 861 milisegundos, mejorando su marca anterior en 243 milisegundos.")
    assert "0,24 s" in data["story"]
    adapter.observe(1, dict(data, status="replay", title="REPETICIÓN", story="Repetición del incidente."))
    assert queue.submit.call_args.args[1] == "Repetición del incidente."


def test_incident_override_does_not_read_old_personal_best():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    adapter.observe(1, dict(story("INCIDENTE REGISTRADO"), story="Incidente confirmado.",
                           voice_story="Tiempo anterior de 1:23,861."))
    assert queue.submit.call_args.args[1] == "Incidente confirmado."


@pytest.mark.parametrize("visual,spoken", [
    ("LMP2_ELMS", "LMP2 de ELMS"),
    ("lmp2_elms", "LMP2 de ELMS"),
    ("LMP2_WEC", "LMP2 de WEC"),
    ("GT3_ELMS y LMGT3_WEC", "GT3 de ELMS y LMGT3 de WEC"),
    ("LMP2_ELMS_2026 y piloto_1", "LMP2_ELMS_2026 y piloto_1"),
    ("GT3, LMP3 y Hypercar", "GT3, LMP3 y Hypercar"),
])
def test_spoken_category_aliases(visual, spoken):
    assert spoken_story(visual) == spoken


def test_category_alias_keeps_original_editorial_data():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    data = dict(story(), category="LMP2_ELMS",
                story="Mejor tiempo de LMP2_ELMS: 1:23,861.")
    adapter.observe(1, data)
    assert queue.submit.call_args.args[1] == "Mejor tiempo de LMP2 de ELMS: un minuto, 23 segundos y 861 milisegundos."
    assert data["category"] == "LMP2_ELMS"
    assert data["story"] == "Mejor tiempo de LMP2_ELMS: 1:23,861."



def incident_story(status, event_time=123.25, name="Piloto#2770"):
    return dict(status=status, title="INCIDENTE REGISTRADO", name=name,
                story="Aviso técnico largo.", metric="Grave", incident_event_time=event_time,
                incident_id="id-1" if status == "live" else None,
                replay_kind="incident" if status == "replay" else None)


def test_same_incident_finishes_through_replay():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    live = incident_story("live")
    adapter.observe(("bridge", 1), live)
    incident_key = queue.submit.call_args.args[0]
    assert queue.submit.call_args.args[1] == "Accidente de Piloto."
    assert live["story"] == "Aviso técnico largo."
    adapter.observe(("bridge", None), incident_story("replay"))
    queue.clear.assert_called_with(preserve_active_key=incident_key, preserve_confirmed=True)
    assert queue.submit.call_args.args[1] == "Repetición del incidente de Piloto."


@pytest.mark.parametrize("identity,event_time,name", [
    (("bridge", None), 123.26, "Piloto#2770"),
    (("other", None), 123.25, "Piloto#2770"),
    (("bridge", None), 123.25, "Piloto#1234"),
    (("bridge", None), None, "Piloto#2770"),
])
def test_unrelated_or_unconfirmed_replay_still_cancels(identity, event_time, name):
    queue = Mock()
    adapter = VoiceEditorial(queue)
    adapter.observe(("bridge", 1), incident_story("live"))
    adapter.observe(identity, incident_story("replay", event_time, name))
    if identity[0] == "bridge":
        queue.clear.assert_called_with(preserve_confirmed=True)
    else:
        queue.clear.assert_called_with()


def test_estimated_damage_is_not_announced_as_confirmed_accident():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    adapter.observe(("bridge", 1), dict(incident_story("live"), metric="Daños"))
    assert queue.submit.call_args.args[1] == "Contacto con daños de Piloto."


@pytest.mark.parametrize("title", ["PRIMER TIEMPO REGISTRADO", "MEJOR VUELTA DE CATEGORÍA"])
def test_new_timed_voice_variants_are_used_only_for_matching_live_titles(title):
    queue = Mock()
    adapter = VoiceEditorial(queue)
    data = dict(story(title), voice_story="Tiempo confirmado de 1:45,123.")
    adapter.observe(1, data)
    assert queue.submit.call_args.args[1] == "Tiempo confirmado de un minuto, 45 segundos y 123 milisegundos."
    adapter.observe(1, dict(data, title="INCIDENTE REGISTRADO", story="Incidente confirmado."))
    assert queue.submit.call_args.args[1] == "Incidente confirmado."


def test_confirmed_event_history_survives_replay_but_not_new_live_generation():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    live = story()
    adapter.observe(("bridge", 1), live)
    first = queue.submit.call_args
    assert first.kwargs["confirmed"]
    adapter.observe(("bridge", None), incident_story("replay", 100.0))
    replay = queue.submit.call_args
    assert replay.kwargs["confirmed"]
    adapter.observe(("bridge", 1), live)
    queue.clear.assert_called_with(preserve_confirmed=True)
    assert queue.submit.call_args.args[0] == first.args[0]
    adapter.observe(("bridge", None), incident_story("replay", 100.0))
    assert queue.submit.call_args.args[0] == replay.args[0]
    adapter.observe(("bridge", None), incident_story("replay", 101.0))
    assert queue.submit.call_args.args[0] != replay.args[0]
    adapter.observe(("bridge", 2), live)
    queue.clear.assert_called_with()


def test_manual_and_unconfirmed_replays_do_not_mark_durable_history():
    queue = Mock()
    adapter = VoiceEditorial(queue)
    adapter.observe(("bridge", 1), story())
    adapter.observe(("bridge", None), story("IMÁGENES EN REPETICIÓN", "replay"))
    assert not queue.submit.call_args.kwargs["confirmed"]
    adapter.observe(("bridge", None), incident_story("replay", None))
    assert not queue.submit.call_args.kwargs["confirmed"]
    adapter.reset()
    adapter.observe(("bridge", None), incident_story("replay"))
    assert not queue.submit.call_args.kwargs["confirmed"]
