"""Read only final published editorial stories, never raw simulator data."""
import hashlib
import json
import math
import re
import time

from .camera_notes import QuietCommentary


# Match the exact visual lap format and explicit time units, not arbitrary
# decimal numbers, car identifiers or the session clock.
_LAP = re.compile(r"(?<![\w:])(\d{1,4}):([0-5]\d)[,.](\d{3})(?![\w\d:])")
_DURATION = re.compile(r"(?<![\w:.,])(\d{1,7})(?:[,.](\d{1,3}))?[ \u00a0]+(ms|s)(?!\w)")


# Known simulator category identifiers. Preserve championship distinctions
# but never ask the speech engine to read the technical separator.
_CATEGORY_ALIAS = re.compile(r"(?<!\w)(LMP[123]|LMGT3|GT3|GTE|Hypercar)_(ELMS|WEC|IMSA)(?!\w)", re.IGNORECASE)


_WORDS = {
    "es": dict(units=(("minuto", "minutos"), ("segundo", "segundos"), ("milisegundo", "milisegundos")),
               one="un ", zero="cero segundos", zero_ms="cero milisegundos", ms="milisegundos",
               decimal=",", join=" y ", of="de"),
    "en": dict(units=(("minute", "minutes"), ("second", "seconds"), ("millisecond", "milliseconds")),
               one="one ", zero="zero seconds", zero_ms="zero milliseconds", ms="milliseconds",
               decimal=".", join=" and ", of=""),
}


def _spoken_category(match, lang="es"):
    category, series = match.groups()
    category = "Hypercar" if category.casefold() == "hypercar" else category.upper()
    of = _WORDS.get(lang, _WORDS["es"])["of"]
    return f"{category} {of} {series.upper()}" if of else f"{category} {series.upper()}"


def _spoken_duration(milliseconds, lang="es"):
    w = _WORDS.get(lang, _WORDS["es"])
    minutes, rest = divmod(milliseconds, 60000)
    seconds, millis = divmod(rest, 1000)
    parts = []
    for value, (singular, plural) in zip((minutes, seconds, millis), w["units"]):
        if value == 1:
            parts.append(w["one"] + singular)
        elif value:
            parts.append(f"{value} {plural}")
    if not parts:
        return w["zero"]
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + w["join"] + parts[-1]


def spoken_story(text, lang="es"):
    """Expand sporting time notation and known class identifiers for speech."""
    w = _WORDS.get(lang, _WORDS["es"])

    def lap(match):
        minutes, seconds, millis = map(int, match.groups())
        return _spoken_duration(minutes * 60000 + seconds * 1000 + millis, lang)

    def duration(match):
        whole, fraction, unit = match.groups()
        if unit == "ms":
            if fraction:
                # Preserve a fractional millisecond rather than round it.
                return whole + w["decimal"] + fraction + " " + w["ms"]
            return _spoken_duration(int(whole), lang) if int(whole) else w["zero_ms"]
        return _spoken_duration(int(whole) * 1000 + int((fraction or "").ljust(3, "0")), lang)

    text = _CATEGORY_ALIAS.sub(lambda m: _spoken_category(m, lang), text)
    return _DURATION.sub(duration, _LAP.sub(lap, text))


TIMED_TITLES = frozenset(('MEJOR VUELTA PERSONAL', 'MEJOR VUELTA DE CATEGORÍA',
                          'PRIMER TIEMPO REGISTRADO', 'MEJORA EN CLASIFICACIÓN'))


PRIORITIES = {
    'INCIDENTE REGISTRADO': 100,
    'CAMBIO DE LIDERATO': 80,
    'CAMBIO DE POSICIÓN': 70,
    'CAMBIO METEOROLÓGICO': 75,
    'ENTRADA EN BOXES': 55,
    'SALIDA DE BOXES': 45,
    'EVOLUCIÓN TRAS INCIDENTE': 65,
    'BOXES TRAS INCIDENTE': 65,
    'REGRESO A PISTA TRAS INCIDENTE': 65,
    'MEJOR VUELTA DE CATEGORÍA': 60,
    'MEJORA EN CLASIFICACIÓN': 50,
    'MEJOR VUELTA PERSONAL': 40,
    'PRIMER TIEMPO REGISTRADO': 40,  # Let routine lap announcements finish.
    'ESTRATEGIA ENERGÉTICA': 30,
    # Risan
    'CAMBIO METEOROLÓGICO': 75,
    'PARADA EN BOXES': 55,
    'SALIDA DE BOXES': 45,
    'EVOLUCIÓN DE LA LUCHA': 24,
}


def _confirmed_live_identity(identity):
    return (isinstance(identity, tuple) and len(identity) == 2
            and isinstance(identity[0], str) and bool(identity[0])
            and type(identity[1]) is int and identity[1] >= 0)


def _incident_reference(identity, data):
    """Match only the same bridge instance, full driver name and raw incident time."""
    if not isinstance(identity, tuple) or len(identity) != 2 or not identity[0]:
        return None
    status = data.get('status')
    if status == 'replay' and data.get('replay_kind') != 'incident':
        return None
    if status == 'live' and (data.get('title') != 'INCIDENTE REGISTRADO' or not data.get('incident_id')):
        return None
    name = data.get('name')
    at = data.get('incident_event_time')
    if not isinstance(name, str) or not name.strip() or type(at) not in (int, float) or not math.isfinite(at) or at < 0:
        return None
    return (identity[0], name.strip().casefold(), at)


def _speech_name(text, name):
    """Strip a numeric account suffix only from the known driver name in speech."""
    if isinstance(name, str):
        spoken = re.sub(r'#\d+$', '', name).strip()
        if spoken and spoken != name:
            return text.replace(name, spoken)
    return text


def _say(text, data):
    """Frase lista para la voz; en ingles se traduce justo antes de hablar."""
    lang = data.get('lang', 'es') if isinstance(data, dict) else 'es'
    if lang == 'en':
        from .idioma import translate_story
        text = translate_story(text, data.get('name', ''), data.get('category', ''))
    return spoken_story(text, lang)


def _duel_announcement(data, variant=0):
    meta = data.get('_duel')
    if not isinstance(meta, tuple) or len(meta) != 4 or data.get('status') != 'live':
        return None
    title, token, ahead, rank = meta
    if title != data.get('title') or not isinstance(token, str) or type(rank) is not int or rank < 1:
        return None
    names = []
    for value in (ahead, data.get('_chaser') or data.get('name')):
        if not isinstance(value, str):
            return None
        name = _speech_name(value, value)
        if not name or re.fullmatch(r'slot\s*#?\s*\d+|unknown|#\d+', name, re.I):
            return None
        names.append(name)
    leader, chaser = names
    category = data.get('category')
    if leader.casefold() == chaser.casefold() or not category:
        return None
    if title == 'RECORTA DISTANCIAS':
        text = f'En {category}, {chaser} recorta distancias con {leader}.'
    elif rank == 1 and title == 'LUCHA POR EL LIDERATO':
        text = f'{chaser} presiona a {leader} por el liderato de {category}.'
    elif title == f'LUCHA POR LA POSICIÓN {rank}':
        text = f'En {category}, {leader} y {chaser} se disputan la posición {rank}.'
    else:
        return None
    if variant % 3 == 1:
        if title == 'RECORTA DISTANCIAS':
            text = f'{chaser} se acerca a {leader} en {category}.'
        elif rank == 1:
            text = f'La primera plaza de {category} está en juego. {chaser} sigue muy de cerca a {leader}.'
        else:
            text = f'{leader} defiende la posición {rank} de {category} ante {chaser}.'
    elif variant % 3 == 2:
        if title == 'RECORTA DISTANCIAS':
            text = f'En {category} se reduce el margen de {leader} sobre {chaser}.'
        elif rank == 1:
            text = f'{leader} encabeza {category}, con {chaser} a su estela.'
        else:
            text = f'Atención a la lucha por la posición {rank} en {category}. {chaser} presiona a {leader}.'
    return token, text


def elsewhere(data, count):
    if data.get('lang') == 'en':
        return 'Elsewhere on track. '
    title = data.get('title')
    if title == 'MEJOR VUELTA DE CATEGORÍA':
        choices = ('Atención al cronómetro. ', 'Mientras tanto, en la tabla de tiempos. ',
                   'Hay novedades en los tiempos. ', '')
    elif title == 'CAMBIO DE LIDERATO':
        choices = ('Cambio en cabeza. ', 'Mientras tanto, cambia el liderato. ', 'Atención a la clasificación. ')
    elif title in ('BOXES TRAS INCIDENTE', 'REGRESO A PISTA TRAS INCIDENTE'):
        choices = ('Noticias desde boxes. ', 'Hay novedades en la calle de boxes. ', 'Mientras tanto, en boxes. ')
    elif title == 'EVOLUCIÓN TRAS INCIDENTE':
        choices = ('Tras el incidente, así queda la clasificación. ', 'Hay cambios de posición. ')
    else:
        choices = ('En otro punto del circuito. ', 'Atención a lo que ha ocurrido fuera de plano. ',
                   'Nos llega un aviso de incidente. ', 'Mientras tanto, en otra zona de la pista. ')
    return choices[count % len(choices)]


class VoiceEditorial:
    """Cancel obsolete speech; allow a confirmed matching incident to finish."""
    GENERIC_REPLAY_INTERVAL = 90.0
    DUEL_INTERVAL = 15.0
    PAIR_INTERVAL = 120.0

    def __init__(self, queue, *, clock=time.monotonic):
        self.quiet = QuietCommentary()
        self.wording = {}
        self.bulletins = {}
        self.return_from_replay = None
        self.queue = queue
        self._clock = clock
        self._session = None
        self._duels = {}
        self._next_duel = 0.0
        self._generic_bridge = None
        self._generic_until = 0.0
        self._generic_handled = False
        self.context = None
        self.live_identity = None
        self.incident = None
        self.story_key = None

    def observe(self, identity, data):
        if not isinstance(data, dict):
            self.reset()
            return False
        status = data.get('status')
        if status not in ('live', 'replay'):
            self.reset()
            return False
        context = (identity, status)
        if status == 'replay' and self._session and isinstance(identity, tuple) and identity and identity[0] == self._session[0]:
            self.return_from_replay = (self._session, self._clock())
        incident = _incident_reference(identity, data)
        if context != self.context:
            self._generic_handled = False
            if status == 'live' and _confirmed_live_identity(identity):
                if self._session is not None and self._session != identity:
                    self._generic_until = 0.0
                    self._duels.clear()
                    self._next_duel = 0.0
                if self._session != identity:
                    self.wording.clear()
                    self.bulletins.clear()
                    self.return_from_replay = None
                self._session = identity
            # The replay feed has no generation: retain history only if a
            # confirmed live session immediately precedes it on the same bridge.
            keep_seen = (self.live_identity is not None and
                         ((status == 'live' and identity == self.live_identity) or
                          (status == 'replay' and isinstance(identity, tuple)
                           and len(identity) == 2 and identity[0] == self.live_identity[0])))
            # The replay feed drops its live generation. Only a precise incident
            # match across this one live-to-replay transition preserves speech.
            if (self.context is not None and self.context[1] == 'live'
                    and status == 'replay' and incident is not None
                    and incident == self.incident and self.story_key is not None):
                self.queue.clear(preserve_active_key=self.story_key, preserve_confirmed=keep_seen)
            elif keep_seen:
                self.queue.clear(preserve_confirmed=True)
            else:
                self.queue.clear()
            if status == 'live':
                self.live_identity = identity if _confirmed_live_identity(identity) else None
            elif not keep_seen:
                self.live_identity = None
            self.context = context
        self.incident = incident
        self.story_key = None
        text = data.get('story')
        if not isinstance(text, str) or not text.strip():
            self.queue.retain_pending(None)
            return False
        title = data.get('title')
        stable = self.quiet.observe(self.live_identity, data) if self.live_identity is not None else False

        def add_context():
            # Sus comentarios de contexto solo existen en español (Risan: en inglés se omiten).
            if status != 'live' or self.live_identity is None or data.get('lang', 'es') != 'es':
                return False
            def render(line):
                line = re.sub(r'#\d+\b', '', line)
                return spoken_story(line)
            now = self._clock()
            focused = stable and data.get('scope') == 'focus'
            if self.return_from_replay is not None:
                previous, at = self.return_from_replay
                if previous != self.live_identity or not 0 <= now-at <= 14:
                    self.return_from_replay = None
                elif (focused and data.get('_can_resume') and self.queue.quiet_seconds() >= 3
                      and now-self.quiet.topics.get('resume', -1e9) >= 60):
                    name = data['name']
                    place = data['rank'].lstrip('P')
                    choices = (f'Volvemos al directo con {name}, en la posición {place} de {data["category"]}.',
                               f'De nuevo en directo. Seguimos a {name}, que ocupa el puesto {place} de {data["category"]}.')
                    i = self.wording.get('resume', 0)
                    if self.queue.submit('resume-' + str(at), render(choices[i % 2]), priority=15, ttl=5):
                        self.return_from_replay = None
                        self.wording['resume'] = i+1
                        self.quiet.topics['resume'] = now
                        return True
            if focused and self.quiet.offer(data, self.queue, now, render):
                return True
            return self.quiet.offer_more(data, self.queue, now, render, stable)

        duel = _duel_announcement(data, self.wording.get('duel', 0)) if self.live_identity is not None else None
        if duel:
            token, message = duel
            key = 'duel-' + token
            self.queue.retain_pending(key)
            now = self._clock()
            self._duels = {k:v for k,v in self._duels.items() if v > now}
            if token in self._duels:
                # Do not repeat the same headline. A fresh fact may still qualify.
                self._duels[token] = now + self.PAIR_INTERVAL
                return add_context()
            if now < self._next_duel:
                return False
            accepted = self.queue.submit(key, _say(message, data), priority=25, ttl=6)
            if accepted:
                self._duels[token] = now + self.PAIR_INTERVAL
                self._next_duel = now + self.DUEL_INTERVAL
                self.wording['duel'] = self.wording.get('duel', 0) + 1
                self.return_from_replay = None
            return accepted
        if status == 'replay':
            priority = 100
        else:
            priority = PRIORITIES.get(title)
            # Do not vocalize constantly changing generic telemetry.
            if priority is None:
                self.queue.retain_pending(None)
                return title in ('SITUACIÓN DE CARRERA', 'TIEMPOS DE SESIÓN') and add_context()
        signature = (status, title, data.get('name'), data.get('category'),
                     data.get('incident_id'), data.get('metric'), data.get('replay_kind'),
                     data.get('incident_event_time'))
        bulletin = title in ('CAMBIO METEOROLÓGICO', 'ENTRADA EN BOXES', 'SALIDA DE BOXES')
        if bulletin:
            if self.live_identity is None or status != 'live' or data.get('_bulletin_at') is None:
                return False
            if title != 'CAMBIO METEOROLÓGICO' and (not stable or data.get('scope') != 'focus'):
                self.queue.retain_pending(None)
                return False
            signature += (data['_bulletin_at'], data.get('_subject_slot'))
        if title == 'EVOLUCIÓN DE LA LUCHA':
            signature = (status, title, data.get('name'), data.get('category'), data.get('detail'))
        if title in ('CAMBIO DE POSICIÓN', 'CAMBIO DE LIDERATO') and data.get('_change_at') is not None:
            signature += (data['_change_at'],)
        if status == 'replay' and incident is not None:
            signature = (status, incident)
        key = hashlib.sha256(json.dumps(signature, ensure_ascii=False).encode('utf-8')).hexdigest()
        self.story_key = key
        self.queue.retain_pending(key)
        if bulletin:
            previous, last = self.bulletins.get(title, (None, -1e9))
            if previous == key or self._clock()-last < (30 if title == 'CAMBIO METEOROLÓGICO' else 15):
                return False
        generic = status == 'replay' and data.get('replay_kind') in ('manual', 'external')
        if generic:
            # Waiting frames reset the speech queue between manual replays.
            # Keep the cooldown across those gaps and never announce mid-replay.
            bridge = identity[0] if isinstance(identity, tuple) and identity else None
            if self._generic_handled or (bridge == self._generic_bridge and self._clock() < self._generic_until):
                self._generic_handled = True
                return False
        # Incident/replay overrides may reuse a live story dictionary.
        # Only the timed headlines that build a distinct spoken variant may use it.
        variant = data.get("voice_story")
        if status == "live" and title in ("MEJOR VUELTA PERSONAL", "MEJOR VUELTA DE CATEGORÍA", "PRIMER TIEMPO REGISTRADO") and isinstance(variant, str) and variant.strip():
            text = variant
        # Group stories already contain the recorded vehicles and drivers.
        if incident is not None and not data.get('_incident_cars'):
            name = data['name']
            if status == 'replay':
                text = f'Repetición del incidente de {name}.'
            elif data.get('metric') == 'Daños':
                text = f'Contacto con daños de {name}.'
            else:
                text = f'Accidente de {name}.'
        confirmed = self.live_identity is not None and (incident is not None or
                    (status == 'live' and title in TIMED_TITLES))
        if data.get('lang', 'es') == 'en':
            # Risan Apps: narrador en ingles; sus ajustes de frase son para el español.
            line = _say(_speech_name(text, data.get('name')), data)
        else:
            line = spoken_story(_speech_name(text, data.get('name')))
        if data.get('lang', 'es') == 'es' and status == 'live' and data.get('_original_title') == title:
            line = re.sub(r'#\d+\b', '', line)
            line = re.sub(r'\bP(\d+)\b', r'posición \1', line)
            line = line.replace(' de VE', ' de energía virtual')
        remote = data.get('scope') == 'elsewhere' and data.get('lang', 'es') == 'es'
        count = self.wording.get(title, 0)
        if remote:
            line = elsewhere(data, count) + line
        accepted = self.queue.submit(key, line,
                                     priority=priority, ttl=12, confirmed=confirmed)
        if accepted and status == 'live':
            if bulletin:
                self.bulletins[title] = key, self._clock()
            self.return_from_replay = None
            if remote:
                self.wording[title] = count+1
        if generic and accepted:
            self._generic_handled = True
            self._generic_bridge = bridge
            self._generic_until = self._clock() + self.GENERIC_REPLAY_INTERVAL
        return accepted

    def reset(self):
        if self.context is not None:
            self.queue.clear()
        self.context = None
        self.live_identity = None
        self.incident = None
        self.story_key = None
