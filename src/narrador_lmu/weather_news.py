"""Observed LMU weather. Missing measurements are unknown, never dry by default."""
import math

RAIN = ('Sin lluvia', 'Llovizna', 'Lluvia', 'Lluvia fuerte')


def valid(value, low, high):
    return type(value) in (int, float) and math.isfinite(value) and low <= value <= high


def rain_level(value):
    if valid(value, 0, 1):
        return 0 if value < .05 else 1 if value < .30 else 2 if value < .70 else 3


def readings(session):
    result = {}
    rain = session.get('raining')
    level = rain_level(rain)
    if level is not None:
        result.update(rain=RAIN[level], intensity=round(rain, 3))
    for src, name, maximum in (('ambientTemp', 'air', 60), ('trackTemp', 'track', 90)):
        value = session.get(src)
        if valid(value, -30, maximum):
            result[name] = round(value, 1)
    wet = session.get('averagePathWetness', session.get('pathWetness'))
    if valid(wet, 0, 1):
        result['wetness'] = round(wet * 100)
        low, high = session.get('minPathWetness'), session.get('maxPathWetness')
        if valid(low, 0, wet) and valid(high, wet, 1):
            result.update(driest=round(low*100), wettest=round(high*100))
    speed = session.get('windKmh')
    if valid(speed, 0, 250):
        result['wind'] = round(speed)
    return result


def degrees(temp):
    return 'un grado' if round(temp) == 1 else f'{round(temp)} grados'


def conditions(report, level):
    parts = []
    if level:
        parts.append(('Cae una ligera llovizna.', 'Llueve en el circuito.', 'Llueve con fuerza.')[level-1])
    if 'air' in report and 'track' in report:
        parts.append(f"Tenemos {degrees(report['air'])} de ambiente y {degrees(report['track'])} en pista.")
    elif 'track' in report:
        parts.append(f"El asfalto está a {degrees(report['track'])}.")
    if report.get('wetness', 0) > 0:
        parts.append(f"La humedad media de la trazada es del {report['wetness']} por ciento.")
    if report.get('wind', 0) >= 10 and len(parts) < 2:
        parts.append(f"El viento sopla a {report['wind']} kilómetros por hora.")
    return ' '.join(parts)


class WeatherNews:
    def __init__(self):
        self.reset()

    def reset(self):
        self.key = self.last = self.level = self.pending = self.change = None
        self.baseline = {}
        self.trends = {}

    def _rain(self, level, now):
        if level is None:
            self.level = self.pending = self.change = None
        elif level == self.level:
            self.pending = None
        elif self.pending is None or self.pending[0] != level:
            self.pending = level, now
            self.change = None
        elif now-self.pending[1] >= 10:
            old, self.level, self.pending = self.level, level, None
            if old is not None:
                self.change = old, now

    def _trend(self, name, report, now, delta, interval):
        value = report.get(name)
        if value is None:
            self.baseline.pop(name, None)
            self.trends.pop(name, None)
            return
        start, at = self.baseline.setdefault(name, (value, now))
        if now-at >= interval and abs(value-start) >= delta:
            self.trends[name] = start, now, value > start
            self.baseline[name] = value, now
        if name in self.trends:
            before, since, rising = self.trends[name]
            if now-since > 60 or (value-before if rising else before-value) < delta*.75:
                del self.trends[name]
            elif now > since:
                report[name+'Trend'] = 'up' if rising else 'down'

    def observe(self, session, green):
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        now = session['currentEventTime']
        report = readings(session)
        if self.key != key or self.last is None or not 0 < now-self.last <= 8 or not green:
            self.reset()
        self.key, self.last = key, now
        if green:
            self._rain(rain_level(session.get('raining')), now)
            self._trend('wetness', report, now, 8, 30)
            self._trend('track', report, now, 3, 120)
        return report

    def headline(self, report, track):
        if self.change is None:
            return
        old, at = self.change
        if self.last-at > 18:
            return
        if self.level == 0:
            line = f'Ha dejado de llover en {track}.'
        elif old == 0:
            line = (f'Empieza a lloviznar en {track}.', f'Empieza a llover en {track}.',
                    f'Empieza a llover con fuerza en {track}.')[self.level-1]
        elif self.level > old:
            line = 'Se intensifica la lluvia.' if self.level == 2 else 'La lluvia arrecia. Llueve con fuerza.'
        else:
            line = 'La lluvia pierde intensidad.' if self.level == 2 else 'La lluvia afloja y queda una ligera llovizna.'
        wet = report.get('wetness')
        if wet:
            line += (f' La trazada todavía registra un {wet} por ciento de humedad.' if not self.level
                     else f' La humedad media de la trazada es del {wet} por ciento.')
        return dict(title='CAMBIO METEOROLÓGICO', story=line, name=track, category='', rank='',
                    vehicle='', ve='—', fuel='—', metric=RAIN[self.level].upper(),
                    detail=f'Humedad de trazada · {wet} %' if wet is not None else 'Precipitación',
                    _bulletin_at=at, _subject_slot=None, secondary=None)

    def reports(self, report):
        if self.pending or (self.change and self.last-self.change[1] <= 65):
            return
        if 'wetnessTrend' in report:
            line = 'Aumenta la humedad de la trazada.' if report['wetnessTrend']=='up' else 'La trazada se está secando.'
            previous, at, _ = self.trends['wetness']
            yield ('wet', (at,), line + f" La humedad media ha pasado del {previous} al {report['wetness']} por ciento.", 28)
        if 'trackTrend' in report:
            start, at, rising = self.trends['track']
            verb = 'sube' if rising else 'baja'
            yield ('temperature', (at,), f"La temperatura del asfalto {verb} de {round(start)} a {degrees(report['track'])}.", 32)
        if report.get('wettest', 0) - report.get('driest', 0) >= 25:
            low, high = report['driest'], report['wettest']
            yield ('patches', (low//20, high//20), f'Hay diferencias de humedad a lo largo de la trazada. '
                   f'Los valores van del {low} al {high} por ciento.', 35)
        text = conditions(report, self.level)
        if text:
            key = (self.level, *(round(report[n]/step) if n in report else None
                                 for n, step in (('air', 5), ('track', 5), ('wetness', 20), ('wind', 15))))
            yield ('weather', key, text, 39)
