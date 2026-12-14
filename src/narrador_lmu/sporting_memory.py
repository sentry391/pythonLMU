"""Bounded, session-local class-position history, not starting-grid data."""
from collections import deque
import math
import re


def identity(car):
    return car['slot'], car['name'], str(car.get('vehicleName') or '')


def valid_lap(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value < 100000 and int(value) == value


class SportingMemory:
    def __init__(self):
        self.reset()

    def reset(self):
        self.session = self.clock = None
        self.classes = {}

    def observe(self, session, groups, green):
        """Return confirmed net gains for the current frame; never infer passes."""
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if (not green or self.session != key or self.clock is None
                or now < self.clock or now - self.clock > 10):
            self.reset()
        if not green:
            return {}
        advancing = self.clock is None or now > self.clock
        self.session, self.clock = key, now
        result = {}
        for cls in list(self.classes):
            if cls not in groups:
                del self.classes[cls]
        for cls, cars in groups.items():
            order = tuple(identity(c) for c in cars)
            laps = {identity(c): int(c['lapsCompleted']) for c in cars if valid_lap(c.get('lapsCompleted'))}
            if (not cars or len(cars) > 256 or len(laps) != len(cars)
                    or len({c['position'] for c in cars}) != len(cars)
                    or any(c.get('disconnected') or c.get('suspended') or c.get('underYellow')
                           or re.fullmatch(r'(?:slot\s*#?\s*\d+|unknown)', c['name'], re.I)
                           for c in cars)):
                self.classes.pop(cls, None)
                continue
            roster = frozenset(order)
            state = self.classes.get(cls)
            if (state is None or state['roster'] != roster
                    or any(laps[k] < state['laps'][k] for k in roster)):
                state = dict(roster=roster, laps=laps, pending=None, confirmed=None, history={}, leader=None, leader_since=None, lead_changes=0)
                self.classes[cls] = state
            if advancing:
                if state['pending'] == order:
                    state['confirmed'] = order
                    if state['leader'] != order[0]:
                        state['lead_changes'] += int(state['leader'] is not None)
                        state['leader'], state['leader_since'] = order[0], now
                    for rank, k in enumerate(order, 1):
                        item = state['history'].get(k)
                        if item is None:
                            item = dict(initial=rank, since=now, best=rank, worst=rank,
                                        samples=deque(maxlen=120))
                            state['history'][k] = item
                        item['best'] = min(item['best'], rank)
                        item['worst'] = max(item['worst'], rank)
                        sample = (now, laps[k], rank)
                        if not item['samples'] or item['samples'][-1][1:] != sample[1:]:
                            item['samples'].append(sample)
                state['pending'] = order
                state['laps'] = laps
            elif state['pending'] != order:
                # A changed board with a frozen clock cannot confirm a position.
                state['pending'] = None
            if state['confirmed'] != order or state['pending'] != order:
                continue
            for rank, k in enumerate(order, 1):
                item = state['history'][k]
                if now - item['since'] >= 6 and item['initial'] - rank >= 2:
                    result[k] = dict(initial=item['initial'], current=rank,
                                     gain=item['initial']-rank, best=item['best'], worst=item['worst'])
        return result

    def summaries(self, groups, active):
        """Confirmed classification summaries; not a count of physical overtakes."""
        result = []
        for cls, cars in groups.items():
            state = self.classes.get(cls)
            if not state or len(cars) < 2:
                continue
            order = tuple(identity(c) for c in cars)
            if order != state['confirmed'] or order != state['pending']:
                continue
            elapsed = self.clock - min(h['since'] for h in state['history'].values())
            if elapsed < 30:
                continue
            leader = cars[0]
            if active(leader) and state['lead_changes']:
                result.append(dict(kind='lead_changes', subject=leader, value=state['lead_changes']))
            # Time since confirmed lead, not total time leading the race.
            tenure = int(self.clock - state['leader_since'])
            if active(leader) and tenure >= 60:
                result.append(dict(kind='lead_tenure', subject=leader, value=tenure))
            gains = [(state['history'][k]['initial'] - rank, c, state['history'][k])
                     for rank, (k, c) in enumerate(zip(order, cars), 1)]
            best = max(g for g, _, _ in gains)
            if best >= 2:
                for gain, car, history in gains:
                    if gain == best and active(car):
                        result.append(dict(kind='top_gain', subject=car, value=gain,
                                           initial=history['initial'], current=car['rank']))
        return result
