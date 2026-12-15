"""Conservative, read-only classification changes, not visual pass detection."""

class PositionNews:
    def __init__(self):
        self.reset()

    def reset(self):
        self.clock = None
        self.session = None
        self.previous = {}
        self.pending = {}
        self.current = None
        self.since = None
        self.reading_window = 12

    def extend_reading_window(self, seconds):
        if self.current is not None:
            self.reading_window = max(self.reading_window, min(20, seconds))

    @staticmethod
    def identity(car):
        return car['slot'], car['name']

    def observe(self, session, groups, green, active):
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if (not green or self.session != key or self.clock is None
                or now < self.clock or now - self.clock > 10):
            self.reset()
        if not green:
            return None
        self.session = key
        # Store only immutable facts. Never use a dorsal as identity.
        boards = {}
        for cls, cars in groups.items():
            order = tuple(self.identity(c) for c in cars)
            if len({c['position'] for c in cars}) != len(cars):
                continue
            valid = {}
            for car in cars:
                lap = car.get('lapsCompleted')
                if (type(lap) in (int, float) and 0 <= lap < 100000
                        and int(lap) == lap and active(car) and not car.get('underYellow')
                        and str(car.get('pitState') or '').strip().casefold()
                        in ('', 'none', '0')):
                    valid[self.identity(car)] = lap
            boards[cls] = (order, valid, {self.identity(c): c for c in cars})

        def resolve(event):
            cls, winner, loser, rank, roster = event
            if cls not in boards:
                return None
            order, valid, cars = boards[cls]
            if (frozenset(order) != roster or order[rank-1:rank+1] != (winner, loser)
                    or winner not in valid or loser not in valid or valid[winner] != valid[loser]):
                return None
            return cars[winner], cars[loser]

        if self.current and (now-self.since >= self.reading_window or not resolve(self.current)):
            self.current = self.since = None
            self.reading_window = 12
        if self.clock == now:
            # A paused session cannot confirm a new sporting event.
            self.pending = {cls:e for cls,e in self.pending.items() if resolve(e)}
            return resolve(self.current) if self.current else None
        confirmed = [e for e in self.pending.values() if resolve(e)]
        pending = {}
        for cls, (order, valid, _) in boards.items():
            # Do not interpret a reversion of an unconfirmed change as a new pass.
            if cls in self.pending:
                continue
            old = self.previous.get(cls)
            if old is None:
                continue
            old_order, old_valid = old
            if frozenset(order) != frozenset(old_order):
                continue
            differences = [i for i,(a,b) in enumerate(zip(old_order, order)) if a!=b]
            if len(differences)!=2 or differences[1]!=differences[0]+1:
                continue
            i = differences[0]
            winner, loser = order[i:i+2]
            if old_order[i:i+2] != (loser,winner):
                continue
            if any(p not in valid or p not in old_valid for p in (winner,loser)):
                continue
            if valid[winner]!=valid[loser] or old_valid[winner]!=old_valid[loser]:
                continue
            pending[cls] = (cls,winner,loser,i+1,frozenset(order))
        self.previous = {cls:(order,valid) for cls,(order,valid,_) in boards.items()}
        self.pending = pending
        self.clock = now
        if confirmed and self.current is None:
            self.current = min(confirmed,key=lambda e:(e[3],e[0],e[1]))
            self.since = now
            self.reading_window = 12
        return resolve(self.current) if self.current else None
