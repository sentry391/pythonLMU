"""Noticias Risan para el narrador: cambios de lluvia y paradas en boxes de
los primeros de cada clase. No sustituye a noticias mas importantes
(incidentes, cambios de posicion) y nunca controla el simulador."""
import math

KEEP = ('INCIDENTE REGISTRADO', 'CAMBIO DE LIDERATO', 'CAMBIO DE POSICIÓN', 'BOXES TRAS INCIDENTE',
        'REGRESO A PISTA TRAS INCIDENTE', 'EVOLUCIÓN TRAS INCIDENTE', 'MEJOR VUELTA DE CATEGORÍA',
        # titulares propios de pythonLMU (meteorología y boxes del Top 3)
        'CAMBIO METEOROLÓGICO', 'ENTRADA EN BOXES', 'SALIDA DE BOXES')
LEVELS = {0: 'seco', 1: 'llovizna', 2: 'lluvia', 3: 'lluvia fuerte'}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _level(raining):
    if not _num(raining) or raining < .05:
        return 0
    return 1 if raining < .3 else 2 if raining < .7 else 3


def _clean(v):
    return ' '.join(v.split())[:100] if isinstance(v, str) else ''


class RisanNews:
    HOLD = 12.0

    def __init__(self, top=3):
        self.top = top
        self.reset()

    def reset(self):
        self.key = None
        self.level = None
        self.candidate = None
        self.since = None
        self.pitting = {}
        self.current = None      # (hasta, dict)
        self.started = None

    def apply(self, data, session, cars, weather_news=None):
        try:
            return self._apply(data, session, cars, weather_news)
        except Exception:
            return data

    def _apply(self, data, session, cars, weather_news=None):
        now = session.get('currentEventTime')
        if not _num(now):
            return data
        key = (session.get('session'), session.get('trackName'), session.get('startEventTime'))
        if key != self.key or (self.started is not None and now < self.started):
            self.reset()
            self.key, self.started = key, now
        his_headline = data.get('title') == 'CAMBIO METEOROLÓGICO'
        rain = self._rain(session, now)
        if his_headline:
            rain = None  # pythonLMU (WeatherNews) ya lo está contando
            if self.current and self.current[1].get('title') == 'CAMBIO METEOROLÓGICO':
                self.current = None
        elif rain and weather_news is not None:
            weather_news.change = None  # lo cuenta Risan: que pythonLMU no lo repita
        news = rain or self._pits(session, cars, now)
        if (data.get('title') in ('ENTRADA EN BOXES', 'SALIDA DE BOXES') and self.current
                and self.current[1].get('name') == data.get('name')):
            self.current = None  # la misma parada ya la cuenta pythonLMU
        if news:
            self.current = (now + self.HOLD, news)
        if self.current and now > self.current[0]:
            self.current = None
        if not self.current or data.get('title') in KEEP or data.get('status') not in ('live', None):
            return data
        return dict(data, secondary=None, ve='—', **self.current[1])

    # ------------------------------------------------------------ lluvia
    def _rain(self, session, now):
        if 'raining' not in session:
            return None
        level = _level(session.get('raining'))
        if self.level is None:
            self.level = level
            return None
        if level == self.level:
            self.candidate = None
            return None
        if level != self.candidate:
            self.candidate, self.since = level, now
            return None
        if now - self.since < 10:
            return None
        old, self.level, self.candidate = self.level, level, None
        track = _clean(session.get('trackName')) or 'el circuito'
        wet = session.get('pathWetness', session.get('averagePathWetness'))
        wet_text = f'{max(0, min(100, round(wet * 100)))}%' if _num(wet) else '0%'
        if level == 0:
            story = f'Deja de llover en {track}. La pista está un {wet_text} mojada.'
        elif old == 0:
            story = f'Empieza a llover en {track}: {LEVELS[level]}. La pista está un {wet_text} mojada.'
        elif level > old:
            story = f'La lluvia aumenta en {track}: {LEVELS[level]}. La pista está un {wet_text} mojada.'
        else:
            story = f'La lluvia afloja en {track}: {LEVELS[level]}. La pista está un {wet_text} mojada.'
        return dict(title='CAMBIO METEOROLÓGICO', story=story, name=track, category='',
                    rank='', vehicle='', metric=wet_text, detail='Pista mojada')

    # ------------------------------------------------------------ boxes
    def _pits(self, session, cars, now):
        started = self.started if self.started is not None else now
        if session.get('gamePhase') != 5 or now - started < 60:
            # Sin noticias de boxes en la salida ni con la carrera parada.
            self.pitting = {c.get('slotId'): bool(c.get('pitting')) for c in cars}
            return None
        groups = {}
        for c in cars:
            groups.setdefault(c.get('carClass'), []).append(c)
        news = None
        for cls, group in groups.items():
            group = sorted(group, key=lambda c: c.get('position') if _num(c.get('position')) else 999)
            for rank, c in enumerate(group, 1):
                slot = c.get('slotId')
                pit = bool(c.get('pitting')) and not c.get('inGarageStall') and not c.get('disconnected')
                was = self.pitting.get(slot)
                self.pitting[slot] = pit
                if was is None or pit == was or rank > self.top or news is not None:
                    continue
                name = _clean(c.get('driverName'))
                if pit:
                    news = dict(title='PARADA EN BOXES', story=f'{name}, P{rank} de {cls}, entra en boxes.',
                                name=name, category=_clean(cls), rank=f'P{rank}',
                                vehicle=_clean(c.get('vehicleName')), metric='BOXES', detail='Entrada en boxes')
                else:
                    news = dict(title='SALIDA DE BOXES', story=f'{name} sale de boxes y es P{rank} de {cls}.',
                                name=name, category=_clean(cls), rank=f'P{rank}',
                                vehicle=_clean(c.get('vehicleName')), metric='EN PISTA', detail='Salida de boxes')
        return news
