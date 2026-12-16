import pytest
from autopilot.timed_dataset_split import split_sessions


def row(segment, car, positive=False):
    return dict(schema_version="timed_v1", mode="practice", track="Spa",
                session_id=segment, car_id=car, car_class="GT3",
                sequence=[dict(game_time=t, feature_vector=[0.0]*38)
                          for t in range(1, 31)],
                outcome=dict(personal_best=positive, first_time=False,
                             class_best=False, horizon_seconds=10.0))


def test_split_keeps_segments_of_same_sporting_session_together():
    rows = [row("a", "1", True), row("b", "2"), row("c", "3"), row("d", "4", True)]
    mapping = {"a": "event1", "b": "event1", "c": "event2", "d": "event3"}
    result = split_sessions(rows, mapping)
    train = {r["session_id"] for r in result["train"]}
    validation = {r["session_id"] for r in result["validation"]}
    assert not train & validation
    assert ("a" in train) == ("b" in train)
    assert set(result["train_sessions"]).isdisjoint(result["validation_sessions"])
    assert split_sessions(list(reversed(rows)), mapping)["validation_sessions"] == result["validation_sessions"]
    count = sum(r["outcome"]["personal_best"] for r in result["train"])
    head = result["training_weights"]["practice"]["personal_best"]
    assert head["positive"] == count
    assert head["negative"] == len(result["train"]) - count


def test_split_rejects_unverified_and_insufficient_sessions():
    rows = [row("a", "1"), row("b", "2"), row("c", "3")]
    with pytest.raises(ValueError, match="Missing verified"):
        split_sessions(rows, {"a": "event1"})
    with pytest.raises(ValueError, match="three independent"):
        split_sessions(rows, {"a": "event1", "b": "event1", "c": "event2"})


def test_split_rejects_duplicate_samples():
    a = row("a", "1")
    with pytest.raises(ValueError, match="Duplicate"):
        split_sessions([a, a], {"a": "event1"})
