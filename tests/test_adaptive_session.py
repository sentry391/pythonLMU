"""Adaptive shadow learning must not influence the live director."""
import numpy as np
import pytest
from autopilot.adaptive_session import AdaptiveSession, ScratchLearner, FEATURES, HEADS


class Learner:
    def __init__(self, mode):
        self.mode = mode
        self.calls = []

    def predict(self, x):
        self.calls.append("predict")
        return np.full((len(x), len(HEADS[self.mode])), 0.5)

    def learn(self, x, y, known):
        self.calls.append(("learn", y.tolist(), known.tolist()))


def test_forecast_scored_before_learning_and_unknown_grid_masked():
    engine = AdaptiveSession(Learner, batch_size=1, warmup=0)
    engine.reset("qualifying", "a")
    x = np.zeros((30, 38))
    assert engine.predict("car1", x, 30)
    assert engine.predict("car2", x, 35)
    assert engine.resolve("car1", {"personal_best": True, "first_time": False, "class_best": True}, 40)
    assert engine.learner.calls[:2] == ["predict", "predict"]
    assert engine.learner.calls[2] == ("learn", [[1, 0, 1, 0]], [[True, True, True, False]])
    assert engine.stats()["heads"]["grid_gain"]["evaluated"] == 0
    assert engine.stats()["heads"]["personal_best"]["mse"] == 0.25
    assert not engine.resolve("car1", {"personal_best": False}, 41)
    assert engine.resolve("car2", {"personal_best": False, "grid_gain": 0}, 45)


def test_invalid_timing_and_session_reset():
    engine = AdaptiveSession(Learner, batch_size=1)
    engine.reset("race", "one")
    learner = engine.learner
    assert engine.predict("a", np.zeros((30, 32)), 30)
    assert not engine.resolve("a", {"position_change": 1}, 35)
    assert learner.calls == ["predict"]
    assert engine.predict("b", np.zeros((30, 32)), 40)
    engine.reset("race", "two")
    assert engine.learner is not learner
    assert not engine.resolve("b", {"position_change": 1}, 50)
    assert engine.stats()["matured"] == 0
    engine.reset("practice", "three")
    assert not engine.predict("c", np.zeros((30, 32)), 60)
    assert engine.predict("d", np.zeros((30, 38)), 60)


def test_pending_is_bounded_and_expires():
    engine = AdaptiveSession(Learner, max_pending=2)
    engine.reset("race", "one")
    x = np.zeros((30, 32))
    for k in ("a", "b", "c"):
        assert engine.predict(k, x, 30)
    assert list(engine.pending) == ["b", "c"]
    assert engine.predict("d", x, 46)
    assert list(engine.pending) == ["d"]
    assert engine.stats()["discarded"] == 3


@pytest.mark.parametrize("mode", list(HEADS))
def test_scratch_network_updates_on_cpu(mode):
    torch = pytest.importorskip("torch")
    learner = ScratchLearner(mode)
    x = np.zeros((2, 30, FEATURES[mode]), dtype=np.float32)
    y = np.ones((2, len(HEADS[mode])), dtype=np.float32)
    mask = np.ones_like(y, dtype=bool)
    before = learner.predict(x)
    learner.learn(x, y, mask)
    after = learner.predict(x)
    assert np.isfinite(after).all()
    assert after.shape == y.shape
    assert not np.array_equal(before, after)


def test_skill_requires_post_warmup_and_both_binary_classes():
    engine = AdaptiveSession(Learner, batch_size=1000, warmup=2)
    engine.reset("practice", "a")
    x = np.zeros((30, 38))
    for i in range(102):
        assert engine.predict(i, x, 30 + 12*i)
        assert engine.resolve(i, {"personal_best": False}, 40 + 12*i)
    metrics = engine.stats()["heads"]["personal_best"]
    assert metrics["evaluated"] == 100
    assert metrics["positive"] == 0
    assert metrics["skill"] is None
    for i in range(102, 112):
        assert engine.predict(i, x, 30 + 12*i)
        assert engine.resolve(i, {"personal_best": True}, 40 + 12*i)
    metrics = engine.stats()["heads"]["personal_best"]
    assert metrics["positive"] == 10
    assert metrics["sufficient_examples"]
    assert metrics["skill"] == pytest.approx(1 - metrics["mse"] / metrics["baseline_mse"])
    assert engine.stats()["heads"]["class_best"]["evaluated"] == 0
    engine.reset("practice", "b")
    assert engine.stats()["heads"]["personal_best"]["positive"] == 0


def test_skill_is_not_reported_for_perfect_baseline():
    engine = AdaptiveSession(Learner, warmup=0, batch_size=1000)
    engine.reset("race", "a")
    x = np.zeros((30, 32))
    for i in range(100):
        assert engine.predict(i, x, 30 + 12*i)
        assert engine.resolve(i, {"position_change": 0}, 40 + 12*i)
    metrics = engine.stats()["heads"]["position_change"]
    assert metrics["sufficient_examples"]
    assert metrics["baseline_mse"] == 0
    assert metrics["skill"] is None


def test_timed_weight_counts_ignore_unknown_labels_and_reset():
    pytest.importorskip("torch")
    learner = ScratchLearner("qualifying")
    x = np.zeros((20, 30, 38), dtype=np.float32)
    y = np.zeros((20, 4), dtype=np.float32)
    y[:10, 0] = 1
    known = np.zeros_like(y, dtype=bool)
    known[:, 0] = True
    learner.learn(x, y, known)
    assert learner.label_positive.tolist() == [10, 0, 0, 0]
    assert learner.label_negative.tolist() == [10, 0, 0, 0]
    assert np.isfinite(learner.predict(x)).all()
    fresh = ScratchLearner("qualifying")
    assert not fresh.label_positive.any()
    assert not fresh.label_negative.any()


def test_weight_diagnostics_are_serializable_and_match_policy():
    import json
    pytest.importorskip("torch")
    engine = AdaptiveSession(ScratchLearner)
    engine.reset("practice", "diagnostics")
    learner = engine.learner
    learner.label_positive[:] = [10, 0, 9]
    learner.label_negative[:] = [100, 100, 100]
    report = json.loads(json.dumps(engine.stats(), allow_nan=False))
    heads = report["training_weights"]["heads"]
    assert heads["personal_best"]["active"]
    weights = heads["personal_best"]["weights"]
    assert weights["positive"] / weights["negative"] == pytest.approx(10)
    assert not heads["first_time"]["active"]
    assert not heads["class_best"]["active"]
    assert heads["first_time"]["weights"] == {"positive": 1.0, "negative": 1.0}
    engine.reset("race", "race-diagnostics")
    assert engine.stats()["training_weights"] == {"policy": "unweighted", "heads": {}}
