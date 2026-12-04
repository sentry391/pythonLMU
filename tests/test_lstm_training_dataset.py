"""Dataset checks run in the lightweight installation, without PyTorch."""
import copy
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

SPEC = importlib.util.spec_from_file_location(
    "lmu_offline_trainer", Path(__file__).resolve().parents[1] / "scripts" / "train_lstm.py")
trainer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trainer)


def sample(track="Spa", car="a"):
    return {
        "schema_version": 2, "session_id": "race-1", "car_id": car, "track": track,
        "sequence": [{"game_time": float(t), "feature_vector": [0.1] * 32}
                     for t in range(1, 31)],
        "outcome": {"position_change": 2, "pitted": False, "horizon_seconds": 10},
    }


def test_dataset_rejects_bad_sequences_and_unknown_labels(tmp_path):
    good = sample()
    invalid = []
    for key in ("position_change", "pitted", "horizon_seconds"):
        row = copy.deepcopy(good)
        row["car_id"] = key
        del row["outcome"][key]
        invalid.append(row)
    row = sample(car="nonfinite")
    row["sequence"][0]["feature_vector"][0] = float("nan")
    invalid.append(row)
    row = sample(car="time-gap")
    row["sequence"][15]["game_time"] += 4
    invalid.append(row)
    row = sample(car="wrong-shape")
    row["sequence"][0]["feature_vector"] = [0.1] * 31
    invalid.append(row)
    row = sample(car="wrong-horizon")
    row["outcome"]["horizon_seconds"] = 1
    invalid.append(row)
    row = sample(car="legacy")
    row["schema_version"] = 1
    invalid.append(row)
    (tmp_path / "training_batch_a.json").write_text(json.dumps([good, good] + invalid), encoding="utf-8")
    X, y, groups = trainer.load_dataset(tmp_path)
    assert X.shape == (1, 30, 32)
    assert y.shape == (1, 2)
    assert y[0, 0] == pytest.approx(2 / 6)
    assert y[0, 1] == 0
    assert groups.tolist() == ["spa"]


def test_independent_circuit_split():
    groups = np.array(["spa"] * 50 + ["monza"] * 50 + ["silverstone"] * 50)
    train, val = trainer.split_by_track(groups)
    assert len(train) + len(val) == len(groups)
    assert set(groups[train]).isdisjoint(groups[val])
    assert len(train) > 0 and len(val) > 0
    with pytest.raises(ValueError):
        trainer.split_by_track(np.array(["spa"] * 100))


def test_empty_dataset_is_inspectable(tmp_path):
    X, y, groups = trainer.load_dataset(tmp_path)
    assert X.shape == (0, 30, 32)
    assert y.shape == (0, 2)
    assert len(groups) == 0


def test_experimental_checkpoint_cannot_be_loaded_live(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from autopilot import lstm_predictor
    model = Mock()
    checkpoint = {"experimental": True, "schema_version": 2,
                  "model_state_dict": {}, "sequence_length": 30,
                  "feature_names": lstm_predictor.LSTMPredictor.FEATURE_NAMES}
    monkeypatch.setattr(lstm_predictor, "torch", SimpleNamespace(load=lambda *args, **kwargs: checkpoint))
    predictor = SimpleNamespace(is_available=True, device="cpu", model=model,
                                sequence_length=30, FEATURE_NAMES=checkpoint["feature_names"])
    path = tmp_path / "lstm_model.pt"
    path.touch()
    assert not lstm_predictor.LSTMPredictor.load_model(predictor, str(path))
    model.load_state_dict.assert_not_called()
