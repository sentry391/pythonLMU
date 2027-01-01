import sys, json
sys.path.insert(0, sys.argv[1])
from narrador_lmu.idioma import localize, translate_story, looks_spanish, TITLES
from narrador_lmu.voice_editorial import VoiceEditorial, spoken_story
from narrador_lmu.voice_preferences import VoicePreferences
from narrador_lmu import narrador as N
samples = [
 "A. Fuoco marca el mejor tiempo de Hypercar: 3:27,412. Supera el segundo mejor tiempo de la categoría por 0,24 s.",
 "K. Estre pasa de P5 a P2 de Hypercar con 3:27,655. Está a 0,24 s del mejor tiempo de su categoría.",
 "K. Estre marca 3:27,655 en Hypercar. Mejora en 0,31 s. Encadena 3 vueltas de mejora personal, con una ganancia total de 1,02 s.",
 "K. Estre, de la categoría Hypercar, marca un tiempo de 3:27,655, mejorando su marca anterior en 312 ms.",
 "M. Serra registra su primer tiempo en GT3: 3:58,770.",
 "K. Estre pasa a liderar Hypercar, por delante de A. Fuoco (P2). En los segundos anteriores ya había recortado distancia con este rival. Es el intercambio de posiciones número 3 entre ambos desde el seguimiento.",
 "S. Buemi ocupa ahora la P3 de Hypercar, por delante de E. Bamber (P4).",
 "Oscar Risan (P4 de Hypercar) dispone de 12% de VE; autonomía estimada: 1,6 vueltas al consumo reciente.",
 "K. Estre mantiene la P1 de Hypercar tras el cambio de posición y amplía su ventaja sobre A. Fuoco hasta 1,20 s.",
 "A. Fuoco (P2) recorta distancias con K. Estre (P1); ahora está a 0,41 s.",
 "A. Fuoco (P2) rueda a 0,41 s de K. Estre (P1).",
 "R. Rast ocupa la P1 de LMP2. Su mejor vuelta es 3:35,120.",
 "R. Rast ocupa la P1 de LMP2, P6 de la general.",
 "Supera el mejor tiempo de J. Kubica por 0,28 s.", "Está a 0,28 s del mejor tiempo de R. Rast.",
 "Se ha registrado un contacto de J. Calado con nuevos daños físicos.",
 "Se ha registrado un accidente de J. Calado. Clasificación del detector: grave.",
 "Repetición del incidente registrado de J. Calado.", "Repetición de un incidente registrado.",
 "La retransmisión muestra imágenes anteriores de la sesión.",
 "J. Calado ha entrado en boxes tras el incidente registrado.",
 "J. Calado ha regresado a pista tras su visita a boxes posterior al incidente; ocupa P7 de Hypercar.",
 "J. Calado ha pasado de P3 a P7 de Hypercar desde el incidente registrado.",
 "Empieza a llover en Spa: lluvia. La pista está un 30% mojada.", "Deja de llover en Spa. La pista está un 10% mojada.",
 "La lluvia aumenta en Spa: lluvia fuerte. La pista está un 70% mojada.",
 "S. Buemi, P3 de Hypercar, entra en boxes.", "S. Buemi sale de boxes y es P5 de Hypercar.",
 "Incidente entre el Porsche 963 número 6 de K. Estre y el coche número 50 de A. Fuoco.",
 "Repetición del incidente entre K. Estre, A. Fuoco y S. Buemi.",
]
bad = 0
for s in samples:
    en = translate_story(s, "X", "Y")
    flag = looks_spanish(en) or en in ("X, Y.", "Race update.")
    bad += flag
    print(("FALLA  " if flag else "ok     ") + en)
assert bad == 0, f"{bad} frases sin traducir"
# historias reales del narrador (modo demo) en ingles
d = N.StoryDirector()
data = N.build_story(dict(N.DEMO_SESSION, currentEventTime=5100), [dict(c) for c in N.DEMO_CARS], d)
en = localize(data, "en")
print("REAL:", data["title"], "->", en["title"], "|", en["story"], "|", en["detail"], "|", en["session"])
assert not looks_spanish(en["story"]) and en["title_key"] == data["title"]
assert localize(data, "es") is data
# La misma ruta editorial que usa la retransmisión, sin un segundo generador.
d = N.StoryDirector()
d.begin_live(("risan", 1))
sess = dict(session="RACE", trackName="Spa", startEventTime=0, gamePhase=5, raining=0.0)
cars = [dict(slotId=i, driverName=name, carClass="Hypercar", position=i, pitting=False,
             focus=i==2, inGarageStall=False, lapsCompleted=5) for i, name in enumerate(("Ana", "Luis"), 1)]
out = set()
for t in range(0, 160, 2):
    sess["currentEventTime"] = t
    if t >= 100:
        sess.update(raining=0.5, averagePathWetness=0.25)
    cars[1]["pitting"] = 80 <= t < 140
    o = N.build_story(sess, cars, d)
    N.mark_scope(o)
    if o["title"] in ("ENTRADA EN BOXES", "SALIDA DE BOXES"):
        assert o["name"] == "Luis" and o["scope"] == "focus"
    if o["title"] == "CAMBIO METEOROLÓGICO":
        assert o["weather"]["wetness"] == 25 and o["scope"] == "general"
    out.add(o["title"])
assert {"ENTRADA EN BOXES", "SALIDA DE BOXES", "CAMBIO METEOROLÓGICO"} <= out, out
assert "PARADA EN BOXES" not in out
# voz: prioridad por clave interna y texto en ingles
sent = []
class Q:
    def clear(self): pass
    def retain_pending(self, k): pass
    def submit(self, key, text, priority, ttl, confirmed=False, **k): sent.append((text, priority)); return True
ve = VoiceEditorial(Q())
ve.observe("id", dict(status="live", title="CAMBIO DE LIDERATO", story="K. Estre pasa a liderar Hypercar, por delante de A. Fuoco (P2).", name="K. Estre", category="Hypercar", lang="en"))
ve.observe("id", dict(status="live", title="MEJOR VUELTA DE CATEGORÍA", story="A. Fuoco marca el mejor tiempo de Hypercar: 3:27,412.", name="A", category="H"))
print("voz:", sent); assert sent[0][1] == 80 and "takes the lead" in sent[0][0] and "minutos" in sent[1][0]
print(spoken_story("A. Fuoco sets the fastest lap in Hypercar_WEC: 3:27.412.", "en"))
# preferencias antiguas sin idioma siguen funcionando
print(VoicePreferences.from_dict({"mode": "voice", "voice": "x"}), VoicePreferences.from_dict({"language": "en"}).language)
print("OK narrador")
