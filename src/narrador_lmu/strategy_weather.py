"""Rain probabilities and conservative strategy cues for the live narrator."""
import math
import re

from .session_commentary import Note, driver
from .sporting_memory import identity
from .risan_news import strategy_window
from .weather_news import valid


def next_rain(session):
    """Time to a forecast sample, never an interpolation of the first raindrop."""
    values = session.get('rainChances')
    if not isinstance(values, (tuple, list)) or len(values) != 5:
        return
    now = session.get('currentEventTime')
    start, end = session.get('startEventTime'), session.get('endEventTime')
    if (valid(now, 0, 1e7) and valid(start, 0, now) and valid(end, now, start + 172800)
            and end > now):
        duration, left = end-start, end-now
    else:
        duration, left = session.get('maxTime'), session.get('remaining')
        if not valid(duration, 1, 172800) or not valid(left, 1, duration):
            return
    for i, chance in enumerate(values[1:], 1):
        seconds = left - duration*(4-i)/4
        if seconds > 0 and valid(chance, 50, 100):
            return dict(point=i*25, chance=round(chance), minutes=math.ceil(seconds/60))


def tyre_family(car):
    def family(value):
        if value in ('soft', 'medium', 'hard', 'slick', 'slicks', 'dry'):
            return 'dry'
        if value in ('wet', 'wets', 'rain'):
            return 'wet'

    front, rear, actual = (str(car.get(k) or '').strip().lower()
                           for k in ('frontCompound', 'rearCompound', 'tyreCompound'))
    if not front and not rear:
        return family(actual)
    result = family(front)
    if result and result == family(rear) and (not actual or family(actual) == result):
        return result


def assessment(car, rain, wet, soon):
    if car.get('forcedPitStop') is True:
        return 'forced'
    family = tyre_family(car)
    if family == 'dry':
        if wet is not None and (wet >= .55 or (wet >= .30 and rain is not None and rain >= .30)):
            return 'slicks'
        if soon:
            return 'watch'
    if family == 'wet' and wet is not None and wet <= .03 and rain is not None and rain < .05 and not soon:
        return 'wets'


def spoken(car):
    return f"el número {car['number']} de {car['name']}" if car['number'] else car['name']


def strategy_note(kind, cars, episode):
    """One short update per topic, naming the camera target or a clearly labelled group."""
    focused = cars[0]['focused']
    examples = cars[:1 if focused else 2]
    who = ' y '.join(map(spoken, examples))
    plural = len(examples) > 1
    if kind == 'forced':
        verb = 'tienen' if plural else 'tiene'
        line = f'{who} {verb} una parada obligatoria pendiente.'
        if not focused:
            line = 'Repasamos las paradas. ' + line[0].upper() + line[1:]
        return Note('required_stop', tuple(c['slot'] for c in examples),
                    (line[0].upper() + line[1:],), 6, 90, not focused)

    # A cut to another affected car must not restart the same advice.
    verb = 'siguen' if plural else 'sigue'
    if kind == 'slicks':
        detail = 'con neumáticos de seco sobre la trazada mojada'
        option = 'Podría ser el momento de pasar por boxes y montar gomas de lluvia.'
    else:
        detail = 'con neumáticos de lluvia y la trazada está prácticamente seca'
        option = 'Ya cabe plantearse una parada para montar neumáticos de seco.'
    subject = who[0].upper() + who[1:] if focused else f'En el grupo, {who}'
    line = f'{subject} {verb} {detail}. {option}'
    return Note('tyre_strategy', (kind, episode, len(cars) <= 3), (line,), 12, 180, True)


class WeatherStrategy:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last = self.key = None
        self.since = {}
        self.episodes = {}
        self.shot = None

    def observe(self, session, cars, camera, active, running, report, energy=None):
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if not running or key != self.key or self.last is None or not 0 < now-self.last <= 8:
            self.reset()
        if not running:
            return ()
        self.key, self.last = key, now
        shot = identity(camera) if camera else None
        stable = shot is not None and shot == self.shot
        self.shot = shot
        rain, wet = session.get('raining'), session.get('averagePathWetness')
        rain = rain if valid(rain, 0, 1) else None
        wet = wet if valid(wet, 0, 1) else None
        forecast = next_rain(session) if rain is not None and rain < .05 else None
        if forecast:
            report['forecast'] = forecast
        soon = bool(forecast and forecast['minutes'] <= 15)
        current = {}
        buckets = {k: [] for k in ('forced', 'slicks', 'wets', 'watch')}
        for c in cars:
            if not active(c) or c.get('underYellow'):
                continue
            if str(c.get('pitState') or '').strip().upper() not in ('', '0', 'NONE', 'PIT_NONE'):
                continue
            name = driver(c)
            if not name or re.fullmatch(r'slot\s*\d+', name, re.I):
                continue
            kind = assessment(c, rain, wet, soon)
            if not kind:
                continue
            token = identity(c), kind
            start = current[token] = self.since.get(token, now)
            if now <= start or now-start < {'slicks': 15, 'wets': 45}.get(kind, 0):
                continue
            number = str(c.get('carNumber') or '').strip().lstrip('#')
            buckets[kind].append(dict(kind=kind, slot=c['slot'], name=name, focused=c is camera,
                                      number=number if re.fullmatch(r'[0-9]{1,4}', number) else '',
                                      category=c['cls'], rank=c['rank']))
        self.since = current
        notes, listed = [], []
        for kind, group in buckets.items():
            if group:
                group.sort(key=lambda c: (not c['focused'], c['rank'], c['slot']))
                listed.extend(group)
                if kind != 'watch':
                    episode = self.episodes.setdefault(kind, now)
                    notes.append(strategy_note(kind, group, episode))
            else:
                self.episodes.pop(kind, None)
        if listed:
            report['tyres'] = listed
        if soon:
            minutes = forecast['minutes']
            when = 'el próximo minuto' if minutes == 1 else f'dentro de unos {minutes} minutos'
            line = f"Para {when}, la previsión da un {forecast['chance']} por ciento de probabilidad de lluvia."
            watch = buckets['watch']
            laps = None
            if energy and stable and watch and watch[0]['focused']:
                track = energy.tracks.get(energy.identity(camera))
                laps = strategy_window(track, minutes)
            if laps:
                watch[0]['energyLaps'] = laps
                who = spoken(watch[0])
                subject = 'Al ' + who[3:] if watch[0]['number'] else 'A ' + who
                line += (f' {subject} le quedan unas {laps} vueltas de energía.'
                         ' Si llueve entonces, podría aprovechar la parada para cambiar neumáticos.')
            elif watch:
                who = ' y '.join(map(spoken, watch[:2]))
                verb = 'Siguen' if len(watch) > 1 else 'Sigue'
                line += f' {verb} con neumáticos de seco {who}.'
            notes.append(Note('rain_outlook', (forecast['point'], minutes <= 5, forecast['chance']),
                              (line,), 10, 240, True))
        return tuple(notes)
