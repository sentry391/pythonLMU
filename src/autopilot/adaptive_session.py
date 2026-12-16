"""Causal, bounded shadow learning for one live session at a time.

This module deliberately has no references to LMU or camera controls.
The caller must send forecasts at the time of observation, not retrospectively
when the label is available. Model updates only follow resolved forecasts.
"""
from collections import OrderedDict, deque
import math
import numpy as np
from autopilot.shadow_ranking import ShadowRanking


HEADS = {
    "race": ("position_change", "pitted"),
    "practice": ("personal_best", "first_time", "class_best"),
    "qualifying": ("personal_best", "first_time", "class_best", "grid_gain"),
}
FEATURES = {"race": 32, "practice": 38, "qualifying": 38}


def targets(mode, outcome):
    result, known = [], []
    for head in HEADS[mode]:
        value = outcome.get(head)
        valid = type(value) is bool
        if head == "position_change":
            valid = type(value) in (int, float) and math.isfinite(value)
            value = max(-6, min(6, value)) / 6 if valid else 0
        elif head == "grid_gain":
            valid = type(value) is int and value >= 0
            value = float(value > 0) if valid else 0
        result.append(float(value) if valid else 0.0)
        known.append(valid)
    return np.asarray(result, dtype=np.float32), np.asarray(known, dtype=bool)


class AdaptiveSession:
    """Test before train; bounded pending forecasts and mini-batches."""

    def __init__(self, learner_factory, max_pending=256, batch_size=16, warmup=100):
        self.factory = learner_factory
        self.max_pending = max_pending
        self.batch_size = batch_size
        self.warmup = warmup
        self.key = None
        self.mode = None
        self.learner = None
        self.pending = OrderedDict()
        self.batch = deque()
        self.matured = 0
        self.updates = 0
        self.dropped = 0
        self.shadow = ShadowRanking()

    def reset(self, mode, session_id):
        if mode not in HEADS or not isinstance(session_id, str) or not session_id:
            raise ValueError("Invalid session")
        key = (mode, session_id)
        if key == self.key:
            return
        self.key, self.mode = key, mode
        self.learner = self.factory(mode)
        self.pending.clear()
        self.batch.clear()
        self.shadow = ShadowRanking()
        self.matured = self.updates = self.dropped = 0
        self.counts = np.zeros(len(HEADS[mode]))
        self.positives = np.zeros(len(HEADS[mode]))
        self.scored = np.zeros(len(HEADS[mode]))
        self.errors = np.zeros(len(HEADS[mode]))
        self.baseline_errors = np.zeros(len(HEADS[mode]))
        self.scored_positive = np.zeros(len(HEADS[mode]))

    def predict(self, sample_id, sequence, clock):
        if self.learner is None or sample_id in self.pending or not math.isfinite(clock):
            return False
        x = np.asarray(sequence, dtype=np.float32)
        if x.shape != (30, FEATURES[self.mode]) or not np.isfinite(x).all():
            return False
        self.shadow.advance(clock)
        # A stale forecast must never survive a missing result indefinitely.
        for key in list(self.pending):
            if clock - self.pending[key][0] > 15:
                self.pending.pop(key)
                self.dropped += 1
        pred = np.asarray(self.learner.predict(x[None, ...]), dtype=np.float64)
        if pred.shape != (1, len(HEADS[self.mode])) or not np.isfinite(pred).all():
            return False
        baseline = (self.positives + 1) / (self.counts + 2)
        if self.mode == "race":
            baseline[0] = 0
        if len(self.pending) >= self.max_pending:
            self.pending.popitem(last=False)
            self.dropped += 1
        self.pending[sample_id] = (clock, x.copy(), pred[0].copy(), baseline.copy(), self.matured)
        return True

    def resolve(self, sample_id, outcome, clock):
        item = self.pending.pop(sample_id, None)
        if item is None:
            return False
        predicted_at, x, pred, baseline, seen = item
        if not math.isfinite(clock) or not 10 <= clock - predicted_at <= 12:
            return False
        y, known = targets(self.mode, outcome)
        if not known.any():
            return False
        if seen >= self.warmup:
            self.scored += known
            self.scored_positive += known & (y > 0)
            self.errors += np.where(known, (pred-y)**2, 0)
            self.baseline_errors += np.where(known, (baseline-y)**2, 0)
        if known[0]:
            value = float(y[0])
            self.shadow.resolve(sample_id, (value + 1) / 2 if self.mode == "race" else value, clock)
        self.counts += known
        self.positives += np.where(known, y, 0)
        self.matured += 1
        self.batch.append((x, y, known))
        if len(self.batch) >= self.batch_size:
            batch = list(self.batch)
            self.batch.clear()
            self.learner.learn(np.stack([v[0] for v in batch]),
                               np.stack([v[1] for v in batch]),
                               np.stack([v[2] for v in batch]))
            self.updates += 1
        return True

    def compare(self, candidates, clock):
        if self.key is not None:
            return self.shadow.compare(self.mode, candidates, clock, self.pending, self.warmup)
        return False

    def _head_stats(self, i, head):
        n = int(self.scored[i])
        positive = int(self.scored_positive[i])
        mse = float(self.errors[i] / n) if n else None
        baseline = float(self.baseline_errors[i] / n) if n else None
        # Relative reduction in squared error, not classification accuracy.
        # Rare binary events need examples of both classes before interpreting it.
        binary = head != "position_change"
        sufficient = n >= 100 and (not binary or min(positive, n - positive) >= 10)
        skill = (1.0 - mse / baseline
                 if sufficient and baseline is not None and baseline > 1e-12 else None)
        return {"evaluated": n, "positive": positive if binary else None,
                "mse": mse, "baseline_mse": baseline, "skill": skill,
                "sufficient_examples": sufficient}

    def stats(self):
        if self.key is None:
            return {"mode": None, "matured": 0}
        return {"mode": self.mode, "session_id": self.key[1],
                "matured": self.matured, "updates": self.updates,
                "warmup": self.warmup,
                "shadow_ranking": self.shadow.stats(),
                "pending": len(self.pending), "discarded": self.dropped,
                "heads": {h: self._head_stats(i, h)
                          for i, h in enumerate(HEADS[self.mode])},
                "training_weights": (self.learner.weight_stats()
                                     if hasattr(self.learner, "weight_stats") else None)}


class ScratchLearner:
    """Small CPU model, created exclusively inside the optional worker."""

    def __init__(self, mode):
        import torch
        from torch import nn
        self.torch = torch
        self.mode = mode
        self.encoder = nn.LSTM(FEATURES[mode], 32, batch_first=True)
        self.head = nn.Linear(32, len(HEADS[mode]))
        self.parameters = list(self.encoder.parameters()) + list(self.head.parameters())
        self.optimizer = torch.optim.Adam(self.parameters, lr=1e-4)
        self.label_positive = np.zeros(len(HEADS[mode]), dtype=np.int64)
        self.label_negative = np.zeros(len(HEADS[mode]), dtype=np.int64)

    def weight_stats(self):
        if self.mode == "race":
            return {"policy": "unweighted", "heads": {}}
        from autopilot.timed_label_weights import label_weights
        heads = {}
        for name, p, n in zip(HEADS[self.mode], self.label_positive, self.label_negative):
            p, n = int(p), int(n)
            active = min(p, n) >= 10
            heads[name] = {"positive": p, "negative": n, "active": active,
                           "weights": label_weights(p, n) if active else
                           {"positive": 1.0, "negative": 1.0}}
        return {"policy": "bounded_binary_mse_v1", "heads": heads}

    def _forward(self, x):
        torch = self.torch
        encoded, _ = self.encoder(x)
        raw = self.head(encoded[:, -1])
        if self.mode == "race":
            return torch.cat((torch.tanh(raw[:, :1]), torch.sigmoid(raw[:, 1:])), dim=1)
        return torch.sigmoid(raw)

    def predict(self, x):
        self.encoder.eval()
        self.head.eval()
        with self.torch.no_grad():
            return self._forward(self.torch.as_tensor(x)).numpy()

    def learn(self, x, y, known):
        self.encoder.train()
        self.head.train()
        torch = self.torch
        prediction = self._forward(torch.as_tensor(x))
        errors = (prediction - torch.as_tensor(y)).square()
        mask = torch.as_tensor(known)
        if self.mode != "race":
            # Only resolved training labels contribute to counts. Evaluation
            # in AdaptiveSession remains unweighted and precedes this update.
            self.label_positive += np.sum(known & (y > 0), axis=0)
            self.label_negative += np.sum(known & (y == 0), axis=0)
            weights = np.ones_like(y, dtype=np.float32)
            for i, head in enumerate(self.weight_stats()["heads"].values()):
                plan = head["weights"]
                weights[:, i] = np.where(y[:, i] > 0, plan["positive"], plan["negative"])
            errors = errors * torch.as_tensor(weights)
        loss = errors[mask].mean()
        if not torch.isfinite(loss):
            raise RuntimeError("Non-finite adaptive loss")
        self.optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(self.parameters, 1.0)
        self.optimizer.step()
