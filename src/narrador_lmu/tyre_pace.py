"""Tyre comparisons from the existing confirmed lap and pit observations."""
from .pace_news import PaceNews
from .sporting_memory import valid_lap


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


class TyrePace:
    """Track only uninterrupted observations. Never bridge a stop or a replay."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.stints = {}
        self.stops = {}
        self.first = {}

    def observe(self, cars, pits, active, now):
        exits = {PaceNews.track_key(e['subject']) for e in pits
                 if e['kind'] == 'exit' and e['at'] == now}
        stints, stops, changes = {}, {}, {}
        for car in cars:
            key = PaceNews.track_key(car)
            lap = car.get('lapsCompleted')
            if (not valid_lap(lap) or car.get('underYellow') or car.get('inGarageStall')
                    or car.get('suspended') or car.get('disconnected')):
                continue
            before = self.stints.get(key)
            if before and not 0 <= lap - before['lap'] <= 1:
                before = None
            if car.get('pitting'):
                if key in self.stops:
                    stops[key] = self.stops[key]
                elif before and before['confirmed']:
                    stops[key] = before['family']
                continue
            family = tyre_family(car)
            if not family or not active(car):
                continue
            if before and family == before['family']:
                state = before
                state.update(lap=lap, confirmed=True)
            else:
                state = dict(family=family, first_lap=lap, lap=lap, confirmed=False)
            stints[key] = state
            if key in self.stops:
                if key in exits and state['confirmed']:
                    if family != self.stops[key]:
                        changes.setdefault((car['cls'], family), []).append(key)
                elif not before:
                    # PitNews confirms exit on the second advancing snapshot.
                    stops[key] = self.stops[key]
        for group, keys in changes.items():
            # Never break a simultaneous change by classification order.
            self.first.setdefault(group, (now, keys[0] if len(keys) == 1 else None))
        self.stints, self.stops = stints, stops

    def first_change(self, car, at):
        family = tyre_family(car)
        if self.first.get((car['cls'], family)) == (at, PaceNews.track_key(car)):
            return family

    def pair(self, car, group, pace, now):
        """Two consecutive confirmed laps on opposite compounds in the same class."""
        def recent(c):
            key = PaceNews.track_key(c)
            stint = self.stints.get(key)
            track = pace.tracks.get(key)
            if not stint or not track or track['pending'] or len(track['samples']) < 2:
                return
            # Exclude the out-lap and any lap straddling a compound change.
            lap = stint['lap']
            (a, first), (b, last) = list(track['samples'])[-2:]
            if (a <= stint['first_lap'] + 1 or a+1 != b or b != lap
                    or not 30 <= min(first,last) <= max(first,last) <= 600
                    or abs(first-last) > .05 * min(first,last)
                    or now-track['boundary'] > last+8):
                return
            return stint['family'], first, last, track['boundary']

        sample = recent(car)
        if not sample:
            return
        family, first, last, end = sample
        # A nearby rival is a clearer reference than cherry-picking the largest gap.
        for other in sorted(group, key=lambda c: abs(c['rank']-car['rank'])):
            if other is car or car['lapsCompleted'] != other.get('lapsCompleted'):
                continue
            rival = recent(other)
            if not rival or rival[0] == family or abs(end-rival[3]) > 20:
                continue
            gaps = (rival[1]-first, rival[2]-last)
            if (gaps[0]*gaps[1] > 0 and min(map(abs, gaps)) >= .30
                    and max(map(abs, gaps)) <= .10 * min(first, last)):
                return other, family, sum(gaps)/2
