from copy import deepcopy
import json

from autopilot.timed_dataset_audit import audit, valid_row


def sample(car="a", session="s1", positive=False):
    return dict(schema_version="timed_v1", mode="practice", track="Spa",
                session_id=session, car_id=car, car_class="GT3",
                sequence=[dict(game_time=t, feature_vector=[0.0]*38)
                          for t in range(1, 31)],
                outcome=dict(personal_best=positive, first_time=False,
                             class_best=False, horizon_seconds=10.0))


def test_audit_excludes_every_version_of_conflicting_identity(tmp_path):
    a = sample()
    conflict = deepcopy(a)
    conflict["outcome"]["personal_best"] = True
    b = sample("b", "s2", True)
    invalid = deepcopy(b)
    invalid["sequence"][0]["feature_vector"] = [0.0]
    (tmp_path / "training_batch_a.json").write_text(json.dumps([a, a, b, invalid]))
    (tmp_path / "training_batch_b.json").write_text(json.dumps([conflict]))
    report = audit(tmp_path)
    assert report["counts"]["rows"] == 5
    assert report["counts"]["duplicates"] == 1
    assert report["counts"]["conflicts"] == 1
    assert report["counts"]["conflicted_identities"] == 1
    assert report["counts"]["valid_unique"] == 1
    assert report["counts"]["invalid"] == 1
    assert report["groups"][0]["any_positive"] == 1
    assert report["sessions"] == {"practice": 1}


def test_invalid_timing_and_features():
    a = sample()
    assert valid_row(a)
    a["sequence"][1]["game_time"] = 1
    assert not valid_row(a)
    a = sample()
    a["sequence"][0]["feature_vector"][0] = float("nan")
    assert not valid_row(a)


def test_corrupt_batch_is_reported_without_losing_valid_data(tmp_path):
    (tmp_path / "training_batch_a.json").write_text("not JSON")
    (tmp_path / "training_batch_b.json").write_text(json.dumps([sample()]))
    result = audit(tmp_path)
    assert len(result["file_errors"]) == 1
    assert result["counts"]["valid_unique"] == 1
