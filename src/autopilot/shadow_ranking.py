"""Paired shadow ranking: no commands, driver identities or model deployment."""
import math


class ShadowRanking:
    def __init__(self):
        self.last_clock = -math.inf
        self.pending = {}
        self.compared = self.changed = self.paired = 0
        self.better = self.worse = self.tied = self.expired = 0
        self.utility_delta = 0.0
        self.changed_paired = self.changed_better = self.changed_worse = self.changed_tied = 0
        self.changed_delta = 0.0

    def advance(self, clock):
        if math.isfinite(clock):
            self._expire(clock)

    def _expire(self, clock):
        for when in list(self.pending):
            if clock - when > 12:
                del self.pending[when]
                self.expired += 1

    def compare(self, mode, candidates, clock, forecasts, warmup):
        # Candidates are the existing conventional top five, in rank order.
        # All need contemporaneous forecasts; never silently drop the leader.
        self._expire(clock)
        if not math.isfinite(clock) or clock <= self.last_clock or not 2 <= len(candidates) <= 5:
            return False
        ids = [sample for sample, score in candidates]
        if len(set(ids)) != len(ids):
            return False
        scores = [score for sample, score in candidates]
        if not all(math.isfinite(score) for score in scores):
            return False
        if any(sample not in forecasts for sample in ids):
            return False
        times = [forecasts[sample][0] for sample in ids]
        when = times[0]
        if any(t != when for t in times) or not 0 <= clock - when <= 1.5 or when <= self.last_clock:
            return False
        if any(forecasts[sample][4] < warmup for sample in ids):
            return False
        # A bounded 20% experimental influence; conventional ranking remains
        # the reference. Position gain is not equivalent to an overtake.
        lo, hi = min(scores), max(scores)
        def utility(sample):
            value = float(forecasts[sample][2][0])
            return (value + 1) / 2 if mode == "race" else value
        def combined(i):
            conventional = (scores[i] - lo) / (hi - lo) if hi > lo else 1.0
            return .8 * conventional + .2 * utility(ids[i])
        chosen = ids[max(range(len(ids)), key=combined)]
        reference = ids[0]
        self.last_clock = when
        self.compared += 1
        if chosen != reference:
            self.changed += 1
        self.pending[when] = (reference, chosen, {})
        return True

    def resolve(self, sample, value, clock):
        self._expire(clock)
        for when, (reference, chosen, values) in list(self.pending.items()):
            if sample not in (reference, chosen):
                continue
            values[sample] = value
            if reference not in values or chosen not in values:
                continue
            delta = values[chosen] - values[reference]
            self.paired += 1
            self.utility_delta += delta
            if reference != chosen:
                self.changed_paired += 1
                self.changed_delta += delta
                self.changed_better += int(delta > 1e-8)
                self.changed_worse += int(delta < -1e-8)
                self.changed_tied += int(abs(delta) <= 1e-8)
            if delta > 1e-8:
                self.better += 1
            elif delta < -1e-8:
                self.worse += 1
            else:
                self.tied += 1
            del self.pending[when]

    def stats(self):
        return {"compared": self.compared, "changed": self.changed,
                "paired": self.paired, "better": self.better,
                "worse": self.worse, "tied": self.tied,
                "pending": len(self.pending), "expired": self.expired,
                "changed_paired": self.changed_paired, "changed_better": self.changed_better,
                "changed_worse": self.changed_worse, "changed_tied": self.changed_tied,
                "changed_mean_delta": self.changed_delta / self.changed_paired if self.changed_paired else None,
                "mean_utility_delta": self.utility_delta / self.paired if self.paired else None}
