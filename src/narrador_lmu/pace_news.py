"""Conservative race pace and observed gap changes; no new simulator reads."""
from collections import deque
from statistics import median
import re
from .sporting_memory import identity, valid_lap
from .secondary_news import class_gap, numeric


class PaceNews:
    def __init__(self):
        self.reset()

    def reset(self):
        self.session = self.clock = None
        self.tracks = {}
        self.gaps = {}

    @staticmethod
    def eligible(car, active):
        return (active(car) and not car.get('underYellow')
                and str(car.get('pitState') or '').strip().casefold() in ('', 'none', '0')
                and valid_lap(car.get('lapsCompleted'))
                and not re.fullmatch(r'(?:slot\s*#?\s*\d+|unknown)', car['name'], re.I))

    @staticmethod
    def track_key(car):
        return (car['cls'], *identity(car))

    @staticmethod
    def fresh_track(lap):
        return dict(lap=lap, boundary=None, pending=None, samples=deque(maxlen=3))

    def observe(self, session, groups, green, active):
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if (not green or self.session != key or self.clock is None
                or now < self.clock or now-self.clock > 10):
            self.reset()
        if not green or sum(len(cars) for cars in groups.values()) > 256:
            self.reset()
            return []
        advancing = self.clock is None or now > self.clock
        self.session, self.clock = key, now
        present = {}
        for cars in groups.values():
            if len({c['position'] for c in cars}) != len(cars):
                continue
            for c in cars:
                if not self.eligible(c, active):
                    continue
                k = self.track_key(c)
                lap = int(c['lapsCompleted'])
                last = c.get('lastLapTime')
                valid = numeric(last) and 0 < last < 1800
                t = self.tracks.get(k)
                if t is None or lap < t['lap'] or lap > t['lap']+1 or (not advancing and lap != t['lap']):
                    t = self.fresh_track(lap)
                elif advancing:
                    if t['pending'] is not None:
                        n, value = t['pending']
                        if lap == n and valid and abs(last-value) <= .005:
                            t['samples'].append((n, value))
                        else:
                            t['samples'].clear()
                        t['pending'] = None
                    if lap == t['lap']+1:
                        boundary = t['boundary']
                        # First observed boundary anchors the first complete lap.
                        # Polling jitter permits up to 10 seconds of timing error.
                        if boundary is not None and valid and abs(now-boundary-last) <= 10:
                            t['pending'] = (lap, last)
                        else:
                            t['samples'].clear()
                        t['boundary'] = now
                    t['lap'] = lap
                elif t['pending'] is not None and (not valid or abs(last-t['pending'][1]) > .005):
                    t['pending'] = None
                    t['samples'].clear()
                if (t['samples'] and t['samples'][-1][0] == lap
                        and valid and abs(last-t['samples'][-1][1]) > .005):
                    t['samples'].clear()
                if not valid:
                    t['samples'].clear()
                    t['pending'] = None
                self.tracks[k] = t
                present[k] = c
        self.tracks = {k:v for k,v in self.tracks.items() if k in present}
        candidates, gaps = [], {}
        for cars in groups.values():
            for a,b in zip(cars,cars[1:]):
                ka,kb = self.track_key(a),self.track_key(b)
                if ka not in present or kb not in present:
                    continue
                gap = class_gap(a,b)
                if gap is None:
                    continue
                # Only compare the same three consecutive completed laps, with
                # each driver's time confirmed on a later advancing frame.
                ta,tb = self.tracks[ka],self.tracks[kb]
                sa,sb = list(ta['samples']),list(tb['samples'])
                if (len(sa)==len(sb)==3 and [n for n,_ in sa]==[n for n,_ in sb]
                        and sa[-1][0]==ta['lap']==tb['lap']
                        and sa[-1][0]-sa[0][0]==2 and ta['pending'] is None and tb['pending'] is None
                        and now-ta['boundary']<=max(v for _,v in sa)+10
                        and now-tb['boundary']<=max(v for _,v in sb)+10):
                    diffs = [va-vb for (_,va),(_,vb) in zip(sa,sb)]
                    for subject,rival,sign in ((b,a,1),(a,b,-1)):
                        gains = [sign*d for d in diffs]
                        if min(gains) >= .05 and median(gains) >= .30:
                            candidates.append(dict(kind='pace',subject=subject,rival=rival,value=median(gains),laps=3))
                k = (ka,kb,int(a['lapsCompleted']))
                hist = self.gaps.get(k,deque(maxlen=16))
                if advancing:
                    hist.append((now,gap))
                elif hist and abs(hist[-1][1]-gap)>.005:
                    hist.clear()
                while hist and now-hist[0][0]>30:
                    hist.popleft()
                gaps[k] = hist
                if (len(hist)>=3 and hist[-1][0]-hist[0][0]>=9
                        and hist[0][1]-gap>=.50
                        and all(y[1]<=x[1]+.08 for x,y in zip(hist,list(hist)[1:]))):
                    candidates.append(dict(kind='closing',subject=b,rival=a,value=hist[0][1]-gap,
                                           seconds=int(hist[-1][0]-hist[0][0]),gap=gap))
        self.gaps = gaps
        return candidates
