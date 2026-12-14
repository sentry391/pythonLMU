"""Observed pit-lane transitions and conservative post-exit stint facts."""
import re
from .sporting_memory import identity, valid_lap
from .secondary_news import numeric


class PitNews:
    def __init__(self):
        self.reset()

    def reset(self):
        self.session = self.clock = None
        self.tracks = {}

    def observe(self, session, groups, green, active):
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if (not green or self.session != key or self.clock is None
                or now < self.clock or now-self.clock > 10):
            self.reset()
        if not green:
            return []
        advancing = self.clock is None or now > self.clock
        self.session, self.clock = key, now
        present, news = set(), []
        for group in groups.values():
            for car in group:
                k = (car['cls'], *identity(car))
                lap, pit = car.get('lapsCompleted'), car.get('pitting')
                if (type(pit) is not bool or car.get('inGarageStall') is not False
                        or not valid_lap(lap) or car.get('disconnected') or car.get('suspended')
                        or car.get('underYellow')
                        or re.fullmatch(r'(?:slot\s*#?\s*\d+|unknown)', car['name'], re.I)
                        or (not pit and not active(car))
                        or str(car.get('finishStatus') or '').strip().casefold()
                            in ('dnf','dq','dsq','retired','finished')):
                    continue
                lap = int(lap)
                present.add(k)
                s = self.tracks.get(k)
                if (s is None or lap < s['lap'] or lap > s['lap']+1
                        or (not advancing and (pit != s['pending'] or lap != s['lap']))):
                    # No inference across a gap, reset or changed frozen sample.
                    s = dict(pending=pit, phase=None, lap=lap, confirmed_lap=None,
                             visits=0, event=None, exit=None)
                    self.tracks[k] = s
                    continue
                if advancing:
                    if pit != s['pending']:
                        # Even an unconfirmed pit signal breaks a continuous stint.
                        s['pending'], s['event'], s['exit'] = pit, None, None
                    elif pit != s['phase']:
                        old = s['phase']
                        s['phase'] = pit
                        if old is not None:
                            if pit:
                                s['visits'] += 1
                                s['event'] = ('entry', now)
                            else:
                                s['event'] = ('exit', now)
                                s['exit'] = (now, lap)
                    if lap == s['lap']:
                        s['confirmed_lap'] = lap
                    s['lap'] = lap
                if pit != s['phase'] or pit != s['pending']:
                    continue
                ev = s['event']
                if ev and now-ev[1] <= 24:
                    news.append(dict(kind=ev[0], subject=car, visits=s['visits'], at=ev[1]))
                if not pit and s['exit'] is not None:
                    exit_time, exit_lap = s['exit']
                    # The lap containing the exit is partial; count only later
                    # completed laps confirmed by a subsequent advancing sample.
                    confirmed = s['confirmed_lap']
                    full = max(0, confirmed-exit_lap-1) if confirmed is not None else 0
                    if full >= 1 and now-exit_time >= 30:
                        news.append(dict(kind='stint', subject=car, laps=full,
                                         seconds=int(now-exit_time)))
                if s['visits'] >= 1:
                    news.append(dict(kind='visits', subject=car, visits=s['visits']))
        self.tracks = {k:v for k,v in self.tracks.items() if k in present}
        return news
