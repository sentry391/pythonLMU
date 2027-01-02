"""Version en ingles del narrador - Risan Apps.

La logica del narrador sigue funcionando en español (los titulos se usan como
claves internas). Esta capa solo traduce lo que se publica: titulos, frases,
etiquetas y la frase para la voz. Si alguna frase no tiene traduccion se
sustituye por una frase generica en ingles, para no mezclar idiomas.
"""
import re

TITLES = {
    'BOXES TRAS INCIDENTE': 'PIT STOP AFTER INCIDENT',
    'CAMBIO DE LIDERATO': 'NEW LEADER',
    'CAMBIO DE POSICIÓN': 'POSITION CHANGE',
    'DIFERENCIA AL MEJOR': 'GAP TO THE BEST',
    'EN BOXES': 'IN THE PITS',
    'EN PISTA': 'ON TRACK',
    'ENERGÍA VIRTUAL': 'VIRTUAL ENERGY',
    'ENTRADA EN BOXES': 'PIT ENTRY',
    'ESTRATEGIA ENERGÉTICA': 'ENERGY STRATEGY',
    'EVOLUCIÓN DE LA LUCHA': 'BATTLE UPDATE',
    'EVOLUCIÓN DEL LIDERATO': 'LEAD CHANGES',
    'EVOLUCIÓN TRAS INCIDENTE': 'AFTER THE INCIDENT',
    'IMÁGENES EN REPETICIÓN': 'REPLAY',
    'INCIDENTE REGISTRADO': 'INCIDENT',
    'INFORMACIÓN DE SESIÓN': 'SESSION INFO',
    'LIDERATO OBSERVADO': 'TIME IN THE LEAD',
    'LUCHA POR EL LIDERATO': 'BATTLE FOR THE LEAD',
    'LÍDER DE CATEGORÍA': 'CLASS LEADER',
    'MAYOR PROGRESO DE CATEGORÍA': 'BIGGEST CLASS GAINER',
    'MEJOR TIEMPO DE CATEGORÍA': 'CLASS BEST TIME',
    'MEJOR VUELTA DE CATEGORÍA': 'CLASS FASTEST LAP',
    'MEJOR VUELTA PERSONAL': 'PERSONAL BEST',
    'MEJORA EN CLASIFICACIÓN': 'MOVES UP',
    'PRIMER TIEMPO REGISTRADO': 'FIRST TIME SET',
    'PROGRESO EN CATEGORÍA': 'CLASS PROGRESS',
    'RECORTA DISTANCIAS': 'CLOSING IN',
    'REGRESO A PISTA': 'BACK ON TRACK',
    'REGRESO A PISTA TRAS INCIDENTE': 'BACK ON TRACK AFTER INCIDENT',
    'RITMO COMPARADO': 'PACE COMPARISON',
    'SITUACIÓN DE CARRERA': 'RACE SITUATION',
    'STINT OBSERVADO': 'STINT',
    'TIEMPOS DE SESIÓN': 'SESSION TIMES',
    'VENTAJA DE CATEGORÍA': 'CLASS LEAD',
    'VISITAS A BOXES': 'PIT VISITS',
    'VUELTAS COMPLETADAS': 'LAPS COMPLETED',
    # Risan
    'CAMBIO METEOROLÓGICO': 'WEATHER CHANGE',
    'PARADA EN BOXES': 'PIT STOP',
    'SALIDA DE BOXES': 'PIT EXIT',
}

SESSIONS = {'CARRERA': 'RACE', 'CLASIFICACIÓN': 'QUALIFYING', 'ENTRENAMIENTOS': 'PRACTICE',
            'REPETICIÓN': 'REPLAY'}

N = r"(?P<{}>.+?)"


def _p(pattern):
    """'{name} marca {metric}' -> regex con grupos con nombre."""
    out, pos = "", 0
    for m in re.finditer(r"\{(\w+)\}", pattern):
        out += re.escape(pattern[pos:m.start()]) + N.format(m.group(1))
        pos = m.end()
    return re.compile(out + re.escape(pattern[pos:]))


# (frase en español con {huecos}, frase en ingles). Se aplican de mas larga a mas corta.
_SENTENCE_LIST = [
    ('{name} marca el mejor tiempo de {cls}: {metric}.', '{name} sets the fastest lap in {cls}: {metric}.'),
    ('{name} pasa de P{a} a P{b} de {cls} con {metric}.', '{name} moves from P{a} to P{b} in {cls} with {metric}.'),
    ('{name} marca {metric} en {cls}. Mejora en {gain}.', '{name} sets {metric} in {cls}, {gain} quicker than before.'),
    ('{name}, de la categoría {cls}, marca un tiempo de {metric}, mejorando su marca anterior en {ms} ms.',
     '{name}, in {cls}, sets a time of {metric}, improving on the previous best by {ms} milliseconds.'),
    ('{name} registra su primer tiempo en {cls}: {metric}.', '{name} sets a first time in {cls}: {metric}.'),
    ('Supera el segundo mejor tiempo de la categoría por {gap}.', 'That beats the second best time in the class by {gap}.'),
    ('Encadena {n} vueltas de mejora personal, con una ganancia total de {gap}.',
     '{n} improving laps in a row, {gap} quicker in total.'),
    ('Está a {gap} del mejor tiempo de su categoría.', '{gap} off the best time in the class.'),
    ('{name} pasa a liderar {cls}, por delante de {rival} (P2).', '{name} takes the lead in {cls}, ahead of {rival} (P2).'),
    ('{name} ocupa ahora la P{rank} de {cls}, por delante de {rival} (P{r2}).',
     '{name} is now P{rank} in {cls}, ahead of {rival} (P{r2}).'),
    ('En los segundos anteriores ya había recortado distancia con este rival.', 'The gap to this rival had been closing just before.'),
    ('Es el intercambio de posiciones número {n} entre ambos desde el seguimiento.',
     'That is position swap number {n} between them.'),
    ('{name} (P{rank} de {cls}) dispone de {metric} de VE; autonomía estimada: {laps} vueltas al consumo reciente.',
     '{name} (P{rank} in {cls}) has {metric} virtual energy left; about {laps} laps at the recent rate.'),
    ('{name} mantiene la P{rank} de {cls} tras el cambio de posición y amplía su ventaja sobre {rival} hasta {gap}.',
     '{name} keeps P{rank} in {cls} after the pass and extends the gap to {rival} to {gap}.'),
    ('{b} (P{rb}) recorta distancias con {a} (P{ra}); ahora está a {gap}.',
     '{b} (P{rb}) is closing in on {a} (P{ra}); the gap is now {gap}.'),
    ('{b} (P{rb}) rueda a {gap} de {a} (P{ra}).', '{b} (P{rb}) is {gap} behind {a} (P{ra}).'),
    ('{name} ocupa la P{rank} de {cls}. Su mejor vuelta es {metric}.', '{name} is P{rank} in {cls}. Best lap: {metric}.'),
    ('Supera el mejor tiempo de {rival} por {gap}.', '{gap} quicker than {rival}.'),
    ('Está a {gap} del mejor tiempo de {rival}.', '{gap} slower than {rival}.'),
    ('{name} ocupa la P{rank} de {cls}, P{pos} de la general.', '{name} is P{rank} in {cls}, P{pos} overall.'),
    ('Se ha registrado un contacto de {name} con nuevos daños físicos.', 'Contact for {name}, with fresh damage.'),
    ('Se ha registrado un accidente de {name}. Clasificación del detector: {sev}.', 'Accident for {name}. Severity: {sev}.'),
    ('Repetición del incidente registrado de {name}.', 'Replay of the incident involving {name}.'),
    ('{name} ha entrado en boxes tras el incidente registrado.', '{name} has pitted after the incident.'),
    ('{name} ha regresado a pista tras su visita a boxes posterior al incidente; ocupa P{rank} de {cls}.',
     '{name} is back on track after pitting following the incident, P{rank} in {cls}.'),
    ('{name} ha pasado de P{a} a P{b} de {cls} desde el incidente registrado.',
     '{name} has gone from P{a} to P{b} in {cls} since the incident.'),
    # beta 10: variantes de tiempos, avisos de lucha y repeticiones habladas
    ('Nueva mejor vuelta de {name} en {cls}: {metric}. Recorta {ms} ms.',
     'New best lap for {name} in {cls}: {metric}, {ms} milliseconds quicker.'),
    ('Nueva referencia en {cls}: {name} con {metric}.', 'New benchmark in {cls}: {name} with {metric}.'),
    ('Primer tiempo de {name} en {cls}: {metric}.', 'First time for {name} in {cls}: {metric}.'),
    ('{name} baja su marca en {cls} a {metric}. Mejora {ms} ms.',
     '{name} lowers the mark in {cls} to {metric}, {ms} milliseconds quicker.'),
    ('{name} mejora en {cls}: {metric}. Gana {ms} ms.', '{name} improves in {cls}: {metric}, {ms} milliseconds quicker.'),
    ('Ventaja de {gap} sobre el segundo.', '{gap} clear of second place.'),
    ('En {cls}, {chaser} recorta distancias con {leader}.', 'In {cls}, {chaser} is closing in on {leader}.'),
    ('En {cls}, {leader} y {chaser} se disputan la posición {rank}.', 'In {cls}, {leader} and {chaser} are fighting for position {rank}.'),
    ('{chaser} presiona a {leader} por el liderato de {cls}.', '{chaser} is pressing {leader} for the lead in {cls}.'),
    ('Accidente de {name}.', 'Accident for {name}.'),
    ('Contacto con daños de {name}.', 'Contact with damage for {name}.'),
    ('Repetición del incidente de {name}.', 'Replay of the incident involving {name}.'),
    # pythonLMU: meteorología (WeatherNews) y boxes del Top 3
    ('Empieza a lloviznar en {track}.', 'Light rain is starting to fall at {track}.'),
    ('Empieza a llover con fuerza en {track}.', 'Heavy rain is starting to fall at {track}.'),
    ('Empieza a llover en {track}.', 'Rain is starting to fall at {track}.'),
    ('Ha dejado de llover en {track}.', 'The rain has stopped at {track}.'),
    ('Se intensifica la lluvia.', 'The rain is getting heavier.'),
    ('La lluvia arrecia. Llueve con fuerza.', 'The rain is pouring down now.'),
    ('La lluvia pierde intensidad.', 'The rain is easing.'),
    ('La lluvia afloja y queda una ligera llovizna.', 'The rain eases to a light drizzle.'),
    ('La trazada todavía registra un {wet} por ciento de humedad.', 'The racing line is still {wet} percent wet.'),
    ('La humedad media de la trazada es del {wet} por ciento.', 'The racing line is {wet} percent wet on average.'),
    ('{name} entra en boxes. Ocupa el puesto {rank} de {cls}.', '{name} comes into the pits from P{rank} in {cls}.'),
    ('{name} vuelve a pista en el puesto {rank} de {cls}.', '{name} rejoins in P{rank} of {cls}.'),
    ('Sale de boxes {name}. Ocupa la posición {rank} en {cls}.', '{name} leaves the pits in P{rank} of {cls}.'),
    ('Es el primer cambio a neumáticos de lluvia que vemos en su categoría.',
     'This is the first switch to wet tyres we have seen in this class.'),
    ('Es el primer cambio a neumáticos de seco que vemos en su categoría.',
     'This is the first switch to slicks we have seen in this class.'),
    ('Ahora monta neumáticos blandos.', 'Now on soft tyres.'),
    ('Ahora monta neumáticos medios.', 'Now on medium tyres.'),
    ('Ahora monta neumáticos duros.', 'Now on hard tyres.'),
    ('Ahora monta neumáticos de lluvia.', 'Now on wet tyres.'),
    ('Ahora monta neumáticos intermedios.', 'Now on intermediate tyres.'),
    ('Ahora monta neumáticos lisos.', 'Now on slick tyres.'),
    ('La última parada ha durado {ms} ms.', 'The stop took {ms} milliseconds.'),
    # Risan: lluvia y boxes
    ('Empieza a llover en {track}: {level}. La pista está un {wet} mojada.',
     'Rain is falling at {track}: {level}. The track is {wet} wet.'),
    ('La lluvia aumenta en {track}: {level}. La pista está un {wet} mojada.',
     'The rain is getting heavier at {track}: {level}. The track is {wet} wet.'),
    ('La lluvia afloja en {track}: {level}. La pista está un {wet} mojada.',
     'The rain is easing at {track}: {level}. The track is {wet} wet.'),
    ('Deja de llover en {track}. La pista está un {wet} mojada.', 'The rain has stopped at {track}. The track is {wet} wet.'),
    ('{name}, P{rank} de {cls}, entra en boxes.', '{name}, P{rank} in {cls}, comes into the pits.'),
    ('{name} sale de boxes y es P{rank} de {cls}.', '{name} rejoins from the pits in P{rank} of {cls}.'),
]
# Primero las frases con mas texto fijo (las mas especificas).
SENTENCES = sorted(((_p(es), en) for es, en in _SENTENCE_LIST),
                   key=lambda p: -len(re.sub(r"\(\?P<\w+>\.\+\?\)", "", p[0].pattern)))

FIXED = {
    'Repetición de un incidente registrado.': 'Replay of an incident.',
    'La retransmisión muestra imágenes anteriores de la sesión.': 'Showing earlier footage from the session.',
    # detalles y metricas
    'Vuelta completada': 'Lap completed', 'Nueva posición de categoría': 'New class position',
    'Energía virtual restante': 'Virtual energy left', 'Mejor vuelta': 'Best lap',
    'Posición de categoría': 'Class position', 'Gravedad estimada': 'Estimated severity',
    'Clasificación del detector': 'Detector severity', 'Tiempo del incidente en sesión': 'Incident time',
    'Estado confirmado por LMU': 'Confirmed by LMU', 'Clasificación de categoría': 'Class position',
    'Estado actual comunicado por LMU': 'Current status from LMU', 'VE restante · sin estimar parada': 'Energy left',
    'Posición actual de categoría': 'Current class position', 'Respecto al mejor tiempo de categoría': 'To the class best',
    'Mejor tiempo registrado en la sesión': 'Best time this session', 'Total en esta sesión': 'This session',
    'Entrada observada y confirmada': 'Confirmed pit entry', 'Regreso a pista confirmado': 'Confirmed rejoin',
    'Entradas confirmadas desde seguimiento': 'Confirmed pit entries', 'Cambios confirmados desde el seguimiento': 'Confirmed changes',
    'Desde la confirmación como P1': 'Since taking P1', 'Contacto con daños · gravedad estimada': 'Contact with damage',
    'Incidente registrado': 'Incident', 'Pista mojada': 'Track wetness', 'Entrada en boxes': 'Pit entry',
    'Salida de boxes': 'Pit exit', 'Repetición': 'Replay',
    'Combustible restante · sin estimar parada': 'Fuel left',
    'BOXES': 'PITS', 'EN PISTA': 'ON TRACK', 'Daños': 'Damage',
    'Leve': 'Light', 'Moderado': 'Moderate', 'Grave': 'Severe', 'Muy grave': 'Very severe',
    'leve': 'light', 'moderado': 'moderate', 'grave': 'severe', 'muy grave': 'very severe',
    'llovizna': 'light rain', 'lluvia': 'rain', 'lluvia fuerte': 'heavy rain', 'seco': 'dry',
}

SHORT = [(_p(es), en) for es, en in [
    ('Ventaja sobre {x}', 'Gap to {x}'), ('Diferencia con {x}', 'Gap to {x}'), ('Sobre {x} (P2)', 'Over {x} (P2)'),
    ('Más rápido que {x} · mediana de 3 vueltas', 'Quicker than {x} · 3-lap median'),
    ('A {gap} de {x} · en {s} s', '{gap} behind {x} · over {s} s'),
    ('P{a} → P{b} desde el seguimiento', 'P{a} → P{b} since tracking began'),
    ('VE actual: {x} %', 'Energy now: {x} %'), ('Combustible actual: {x} %', 'Fuel now: {x} %'),
    ('Completas · {t} desde regreso confirmado', 'Completed · {t} since rejoining'),
    ('+{n} plazas', '+{n} places'), ('{n} vueltas', '{n} laps'), ('{n} vuelta', '{n} lap'),
    ('Accidente · {x}', 'Accident · {x}'), ('LUCHA POR LA POSICIÓN {n}', 'BATTLE FOR P{n}'),
]]

_DECIMAL = re.compile(r"(?<=\d),(?=\d)")
_SPANISH = re.compile(r"\b(de|del|la|el|por|con|tras|está|ocupa|marca|vuelta|vueltas|sobre|desde|entra|sale|pista|mejor|categoría)\b", re.I)


def _numbers(text):
    return _DECIMAL.sub(".", text)


def _short(text):
    if not isinstance(text, str) or not text:
        return text
    if text in FIXED:
        return _numbers(FIXED[text])
    for rx, en in SHORT:
        m = rx.fullmatch(text)
        if m:
            return _numbers(en.format(**{k: tr_value(v) for k, v in m.groupdict().items()}))
    return _numbers(text)


def tr_value(v):
    return FIXED.get(v, FIXED.get(v.lower(), v)) if isinstance(v, str) else v


def _ends(text):
    """Posibles finales de frase: un punto seguido de espacio, o el final."""
    ends = [m.end() for m in re.finditer(r"\.(?= )", text)]
    return ends + [len(text)]


def _parse(text, memo):
    """Divide el texto en frases conocidas. Prueba todas las divisiones posibles
    (los nombres como 'R. Rast' tambien llevan punto) y devuelve la primera
    en la que todas las partes son frases conocidas."""
    if not text:
        return []
    if text in memo:
        return memo[text]
    memo[text] = None
    for end in _ends(text):
        piece, rest = text[:end], text[end:].lstrip()
        translated = None
        if piece in FIXED:
            translated = FIXED[piece]
        else:
            for rx, en in SENTENCES:
                m = rx.fullmatch(piece)
                if m:
                    translated = en.format(**{k: tr_value(v) for k, v in m.groupdict().items()})
                    break
        if translated is None:
            continue
        tail = _parse(rest, memo)
        if tail is not None:
            memo[text] = [translated] + tail
            return memo[text]
    return None


_COLLISION = re.compile(r"^(Repetición del incidente|Incidente) entre (.+)\.$")
_CAR = re.compile(r"\bel (coche|.+?)(?: número (\S+))? de ")


def _collision(text):
    """Avisos de colisión de pythonLMU ('Incidente entre el ... número 6 de X y ...')."""
    m = _COLLISION.match(text)
    if not m:
        return None
    def car(c):
        label = "car" if c.group(1) == "coche" else "the " + c.group(1)
        if c.group(2):
            label = ("car" if c.group(1) == "coche" else label) + " #" + c.group(2)
        return label + " of "
    names = m.group(2).split(", ")
    last = names.pop().rsplit(" y ", 1)
    names += last
    cars = [_CAR.sub(car, n) for n in names]
    joined = ", ".join(cars[:-1]) + " and " + cars[-1] if len(cars) > 1 else cars[0]
    head = "Replay of the incident between" if m.group(1).startswith("Repetición") else "Incident between"
    return f"{head} {joined}."


def translate_story(text, name="", cls=""):
    """Traduce una o varias frases. Si no se reconoce, se usa una frase generica
    en ingles para no mezclar idiomas."""
    if not isinstance(text, str) or not text.strip():
        return text
    collision = _collision(text.strip())
    if collision:
        return collision
    parts = _parse(text.strip(), {})
    if parts is None:
        # Traduce lo que se reconozca desde el principio y omite el resto.
        text = text.strip()
        for end in reversed(_ends(text)):
            parts = _parse(text[:end], {})
            if parts:
                break
    if not parts:
        parts = [f"{name}, {cls}." if name else "Race update."]
    return _numbers(" ".join(parts))


def localize(data, lang):
    """Devuelve una copia publicada en el idioma elegido; en español no cambia nada."""
    if lang != "en" or not isinstance(data, dict):
        return data
    out = dict(data)
    out["lang"] = "en"
    title = data.get("title")
    if isinstance(title, str):
        out["title_key"] = title
        out["title"] = TITLES.get(title) or _short(title)
    name, cls = data.get("name", ""), data.get("category", "")
    for key in ("story", "voice_story"):
        if isinstance(data.get(key), str):
            out[key] = translate_story(data[key], name, cls)
    for key in ("metric", "detail", "replay_context"):
        if isinstance(data.get(key), str):
            out[key] = _short(data[key])
    if isinstance(data.get("session"), str):
        out["session"] = SESSIONS.get(data["session"], data["session"])
    if data.get("name") == "Repetición":
        out["name"] = "Replay"
    sec = data.get("secondary")
    if isinstance(sec, dict):
        sec = dict(sec)
        if isinstance(sec.get("title"), str):
            sec["title"] = TITLES.get(sec["title"]) or _short(sec["title"])
        for key in ("metric", "detail"):
            if isinstance(sec.get(key), str):
                sec[key] = _short(sec[key])
        out["secondary"] = sec
    return out


def looks_spanish(text):
    return bool(_SPANISH.search(text or ""))
