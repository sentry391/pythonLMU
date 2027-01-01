"""Conservative VE estimates from sampled completed laps, with no simulator writes."""
import math
from collections import deque
from .risan_news import recent_consumption
from .resources import resource_fraction


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


class EnergyNews:
    def __init__(self):
        self.reset()

    def reset(self):
        self.session = self.clock = None
        self.tracks = {}
        self.current = self.since = None
        self.last_news = None

    @staticmethod
    def identity(car):
        return (car['cls'], car['slot'], car['name'], str(car.get('carId') or ''),
                str(car.get('vehicleName') or ''))

    def observe(self, session, groups, green, active, higher_priority=False):
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if (not green or self.session != key or self.clock is None
                or now < self.clock or now-self.clock > 10):
            self.reset()
        if not green:
            return None
        self.session = key
        advancing = self.clock is None or now > self.clock
        self.clock = now
        present, eligible = set(), {}
        for cars in groups.values():
            for car in cars:
                ident = self.identity(car)
                ve, lap = resource_fraction(car, 've'), car.get('lapsCompleted')
                if (not active(car) or car.get('underYellow')
                        or str(car.get('pitState') or '').strip().casefold() not in ('', 'none', '0')
                        or not finite(ve) or not 0 <= ve <= 1
                        or not finite(lap) or not 0 <= lap < 100000 or int(lap) != lap):
                    continue
                present.add(ident)
                old = self.tracks.get(ident)
                if (old is None or lap < old['lap'] or lap > old['lap']+1
                        or ve > old['ve']+.002 or (not advancing and lap != old['lap'])):
                    old = {'lap': lap, 've': ve, 'boundary': None,
                           'samples': deque(maxlen=3), 'lap_times': deque(maxlen=3),
                           'reported': False}
                    self.tracks[ident] = old
                elif advancing:
                    if lap == old['lap']+1:
                        if old['boundary'] is not None:
                            consumed = old['boundary'] - ve
                            if .002 <= consumed <= .5:
                                old['samples'].append(consumed)
                                seconds = car.get('lastLapTime')
                                if finite(seconds) and 30 <= seconds <= 600:
                                    old['lap_times'].append(seconds)
                                else:
                                    old['lap_times'].clear()
                            else:
                                old['samples'].clear()
                                old['lap_times'].clear()
                        old['boundary'] = ve
                    old['lap'], old['ve'] = lap, ve
                consumption = recent_consumption(old['samples'])
                if consumption is not None:
                    remaining = ve / consumption
                    if remaining <= 2 and ve <= .20:
                        eligible[ident] = dict(subject=car, remaining=remaining, consumption=consumption)
        self.tracks = {k:v for k,v in self.tracks.items() if k in present}
        if self.current is not None and (self.current not in eligible or now-self.since >= 12 or higher_priority):
            self.current = self.since = None
        if higher_priority:
            return None
        if self.current is not None:
            return eligible[self.current]
        if not advancing or (self.last_news is not None and now-self.last_news < 45):
            return None
        candidates = [k for k in eligible if not self.tracks[k]['reported']]
        if not candidates:
            return None
        self.current = min(candidates, key=lambda k:(eligible[k]['remaining'], k))
        self.since = self.last_news = now
        self.tracks[self.current]['reported'] = True
        return eligible[self.current]
