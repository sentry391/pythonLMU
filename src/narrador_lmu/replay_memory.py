"""Carry only confirmed race facts across a short, verified replay."""
from collections import deque


class ReplayMemory:
    MAX_SECONDS = 120
    TRANSITION_SECONDS = 12

    def __init__(self, identity, memory, pits, now, strategy=None):
        # Only the keys of ongoing advice survive. Never restore tyre measurements,
        # observed pit changes, weather, elapsed confirmation times or a camera shot.
        self.advice = None
        if strategy is not None and strategy.episodes:
            self.advice = (strategy.key, strategy.last, strategy.episodes.copy())
        self.identity = identity
        self.session = memory.session
        self.clock = memory.clock
        self.started = self.last_replay = now
        self.confirmed = False
        # No pending order, running leader duration, pace or pit transition.
        self.classes = {}
        for cls, state in memory.classes.items():
            if state['history'] and set(state['history']) == state['roster']:
                facts = {k: (v['initial'], v['since'], v['best'], v['worst'])
                         for k, v in state['history'].items()}
                self.classes[cls] = (facts, state['laps'].copy(), state['lead_changes'])
        self.visits = {k: (v['lap'], v['visits']) for k, v in pits.tracks.items() if v['visits']}

    def valid(self, instance, now):
        return (instance == self.identity[0] and 0 <= now-self.started <= self.MAX_SECONDS
                and 0 <= now-self.last_replay <= self.TRANSITION_SECONDS)

    def advice_for(self, identity, session, now):
        if not (self.advice and self.confirmed and self.identity == identity
                and self.valid(identity[0], now)):
            return
        key, at, episodes = self.advice
        if (key == (session['session'], session['trackName'], session.get('startEventTime'))
                and 0 < session['currentEventTime'] - at <= self.MAX_SECONDS):
            return episodes

    def restore(self, identity, memory, pits, now):
        # Called after the first fresh board has seeded the normal validators.
        # The next advancing board still has to confirm its order and pit state.
        if (not self.confirmed or identity != self.identity or not self.valid(identity[0], now)
                or self.clock is None or self.session != memory.session or memory.clock is None
                or not 0 < memory.clock-self.clock <= self.MAX_SECONDS):
            return False
        for cls, (facts, laps, changes) in self.classes.items():
            current = memory.classes.get(cls)
            if (not current or facts.keys() != current['roster']
                    or any(current['laps'][k] < laps[k] for k in facts)):
                continue
            current['lead_changes'] = changes
            for key, (initial, since, best, worst) in facts.items():
                current['history'][key] = dict(initial=initial, since=since, best=best,
                                               worst=worst, samples=deque(maxlen=120))
        for key, (lap, visits) in self.visits.items():
            current = pits.tracks.get(key)
            if current and current['lap'] >= lap:
                current['visits'] = visits
        return True
