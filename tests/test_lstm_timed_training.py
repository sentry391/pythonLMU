"""Timed LSTM dataset and model tests; inspection works without PyTorch."""
import copy
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from train_lstm_timed import load_timed_dataset, supported_heads, build_model, HEADS


def sample(mode="qualifying", car="a", track="Spa"):
    return {"schema_version": "timed_v1", "mode": mode, "track": track,
            "session_id": "session", "car_id": car,
            "sequence": [{"game_time": float(t), "feature_vector": [0.1] * 38} for t in range(1, 31)],
            "outcome": {"personal_best": True, "first_time": False,
                        "class_best": True, "horizon_seconds": 10}}


def test_mode_isolation_unknown_grid_label_and_duplicates(tmp_path):
    a = sample()
    b = sample(car="b")
    b["outcome"]["grid_gain"] = 2
    c = sample("practice")
    bad = sample(car="bad")
    bad["sequence"][0]["feature_vector"] = [0.1] * 32
    invalid = sample(car="invalid")
    invalid["outcome"]["first_time"] = True
    (tmp_path / "training_batch_a.json").write_text(json.dumps([a, a, b, c, bad, invalid]))
    X, y, mask, groups, meta = load_timed_dataset(tmp_path, "qualifying")
    assert X.shape == (2, 30, 38)
    assert mask[:, 3].tolist() == [False, True]
    assert y[:, 3].tolist() == [0, 1]
    assert groups.tolist() == ["spa", "spa"]
    assert meta[0][-2:] == (30, 40)
    Xp, yp, mp, _, _ = load_timed_dataset(tmp_path, "practice")
    assert Xp.shape == (1, 30, 38)
    assert yp.shape == mp.shape == (1, 3)


def test_missing_or_unbalanced_labels_do_not_train_head():
    y = np.array([[0, 0, 0, 0], [1, 1, 0, 1], [0, 0, 0, 0], [1, 1, 0, 1]])
    mask = np.ones_like(y, dtype=bool)
    mask[3, 3] = False
    assert supported_heads(y, mask, np.array([0, 1]), np.array([2, 3])) == [0, 1]


def test_empty_inspection(tmp_path):
    X, y, mask, groups, meta = load_timed_dataset(tmp_path, "practice")
    assert X.shape == (0, 30, 38)
    assert y.shape == mask.shape == (0, 3)
    assert not len(groups) and not meta


@pytest.mark.parametrize("mode", ["practice", "qualifying"])
def test_timed_network_forward_backward(mode):
    torch = pytest.importorskip("torch")
    model = build_model(mode)
    X = torch.zeros(2, 30, 38)
    logits = model(X)
    assert logits.shape == (2, len(HEADS[mode]))
    loss = torch.nn.functional.binary_cross_entropy_with_logits(logits, torch.zeros_like(logits))
    loss.backward()
    assert torch.isfinite(loss)
    assert model.head.weight.grad is not None
