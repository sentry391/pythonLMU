"""The online experiment must never learn from an unresolved outcome."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from evaluate_lstm_online import evaluate_session


class Learner:
    def __init__(self):
        self.events = []
        self.seen = 0

    def predict(self, X):
        self.events.append(("predict", X[:, 0, 0].tolist(), self.seen))
        return np.zeros((len(X), 2))

    def learn(self, X, y):
        self.events.append(("learn", X[:, 0, 0].tolist(), self.seen))
        self.seen += len(X)


def test_overlapping_forecasts_are_saved_before_future_labels():
    X = np.zeros((4, 30, 32), dtype=np.float32)
    X[:, 0, 0] = [1, 2, 3, 4]
    y = np.array([[1, 0], [0, 1], [0, 1], [0, 0]], dtype=np.float32)
    meta = [("spa", "race", str(i), t, t + 10)
            for i, t in enumerate([30, 35, 40, 51])]
    learner = Learner()
    report = evaluate_session(X, y, meta, [0, 1, 2, 3], learner, warmup=1)
    assert learner.events == [
        ("predict", [1.0], 0), ("predict", [2.0], 0),
        ("learn", [1.0], 0), ("predict", [3.0], 1),
        ("learn", [2.0], 1), ("learn", [3.0], 2),
        ("predict", [4.0], 3), ("learn", [4.0], 3),
    ]
    assert report["matured_samples"] == 4
    assert report["evaluated_samples"] == 2
    assert report["position_mse"] == 0
    assert report["pit_brier"] == pytest.approx(0.5)


def test_warmup_is_not_reported_as_validated_performance():
    X = np.zeros((1, 30, 32), dtype=np.float32)
    y = np.zeros((1, 2), dtype=np.float32)
    report = evaluate_session(X, y, [("spa", "race", "car", 30, 40)],
                              [0], Learner(), warmup=100)
    assert report["evaluated_samples"] == 0
    assert report["position_mse"] is None
    assert report["pit_brier"] is None


def test_rejects_noncausal_timestamps():
    X = np.zeros((1, 30, 32), dtype=np.float32)
    with pytest.raises(ValueError):
        evaluate_session(X, np.zeros((1, 2)),
                         [("spa", "race", "car", 30, 29)], [0], Learner())
