"""Read only final published editorial stories, never raw simulator data."""
import hashlib
import json
import re


# Match the exact visual lap format and explicit time units, not arbitrary
# decimal numbers, car identifiers or the session clock.
_LAP = re.compile(r"(?<![\w:])(\d{1,4}):([0-5]\d)[,.](\d{3})(?![\w\d:])")
_DURATION = re.compile(r"(?<![\w:.,])(\d{1,7})(?:[,.](\d{1,3}))?[ \u00a0]+(ms|s)(?!\w)")


# Known simulator category identifiers. Preserve championship distinctions
# but never ask the speech engine to read the technical separator.
_CATEGORY_ALIAS = re.compile(r"(?<!\w)(LMP[123]|LMGT3|GT3|GTE|Hypercar)_(ELMS|WEC|IMSA)(?!\w)", re.IGNORECASE)


def _spoken_category(match):
    category, series = match.groups()
    category = "Hypercar" if category.casefold() == "hypercar" else category.upper()
    return f"{category} de {series.upper()}"


def _spoken_duration(milliseconds):
    minutes, rest = divmod(milliseconds, 60000)
    seconds, millis = divmod(rest, 1000)
    parts = []
    for value, singular, plural in ((minutes, "minuto", "minutos"),
                                    (seconds, "segundo", "segundos"),
                                    (millis, "milisegundo", "milisegundos")):
        if value == 1:
            parts.append("un " + singular)
        elif value:
            parts.append(f"{value} {plural}")
    if not parts:
        return "cero segundos"
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " y " + parts[-1]


def spoken_story(text):
    """Expand sporting time notation and known class identifiers for speech."""
    def lap(match):
        minutes, seconds, millis = map(int, match.groups())
        return _spoken_duration(minutes * 60000 + seconds * 1000 + millis)

    def duration(match):
        whole, fraction, unit = match.groups()
        if unit == "ms":
            if fraction:
                # Preserve a fractional millisecond rather than round it.
                return whole + "," + fraction + " milisegundos"
            return _spoken_duration(int(whole)) if int(whole) else "cero milisegundos"
        return _spoken_duration(int(whole) * 1000 + int((fraction or "").ljust(3, "0")))

    text = _CATEGORY_ALIAS.sub(_spoken_category, text)
    return _DURATION.sub(duration, _LAP.sub(lap, text))


PRIORITIES = {
    'INCIDENTE REGISTRADO': 100,
    'CAMBIO DE LIDERATO': 80,
    'CAMBIO DE POSICIÓN': 70,
    'EVOLUCIÓN TRAS INCIDENTE': 65,
    'BOXES TRAS INCIDENTE': 65,
    'REGRESO A PISTA TRAS INCIDENTE': 65,
    'MEJOR VUELTA DE CATEGORÍA': 60,
    'MEJORA EN CLASIFICACIÓN': 50,
    'MEJOR VUELTA PERSONAL': 40,
    'PRIMER TIEMPO REGISTRADO': 30,
    'ESTRATEGIA ENERGÉTICA': 30,
}


class VoiceEditorial:
    """Optional adapter. A session or replay transition cancels old speech."""
    def __init__(self, queue):
        self.queue = queue
        self.context = None

    def observe(self, identity, data):
        if not isinstance(data, dict):
            self.reset()
            return False
        status = data.get('status')
        if status not in ('live', 'replay'):
            self.reset()
            return False
        context = (identity, status)
        if context != self.context:
            self.queue.clear()
            self.context = context
        text = data.get('story')
        if not isinstance(text, str) or not text.strip():
            self.queue.retain_pending(None)
            return False
        title = data.get('title')
        if status == 'replay':
            priority = 100
        else:
            priority = PRIORITIES.get(title)
            # Do not vocalize constantly changing generic telemetry.
            if priority is None:
                self.queue.retain_pending(None)
                return False
        signature = (status, title, data.get('name'), data.get('category'),
                     data.get('incident_id'), data.get('metric'), data.get('replay_kind'))
        key = hashlib.sha256(json.dumps(signature, ensure_ascii=False).encode('utf-8')).hexdigest()
        self.queue.retain_pending(key)
        # Incident/replay overrides may reuse a live story dictionary.
        # Only the matching live personal-best headline can use this variant.
        variant = data.get("voice_story")
        if status == "live" and title == "MEJOR VUELTA PERSONAL" and isinstance(variant, str) and variant.strip():
            text = variant
        return self.queue.submit(key, spoken_story(text), priority=priority, ttl=12)

    def reset(self):
        if self.context is not None:
            self.queue.clear()
        self.context = None
