import pytest
from autopilot.timed_label_weights import label_weights, training_weight_plan


def row(car, positive=False, mode="practice"):
    return dict(schema_version="timed_v1", mode=mode, track="Spa",
                session_id="s", car_id=car, car_class="GT3",
                sequence=[dict(game_time=t, feature_vector=[0.0]*38)
                          for t in range(1, 31)],
                outcome=dict(personal_best=positive, first_time=False,
                             class_best=False, horizon_seconds=10.0))


def test_weights_are_normalized_and_ratio_capped():
    w = label_weights(5, 95)
    assert w["positive"]/w["negative"] == pytest.approx(10)
    assert (5*w["positive"]+95*w["negative"])/100 == pytest.approx(1)
    assert label_weights(10, 10) == {"positive": 1, "negative": 1}


def test_missing_classes_and_invalid_counts():
    assert label_weights(0, 100) is None
    assert label_weights(100, 0) is None
    with pytest.raises(ValueError):
        label_weights(-1, 10)


def test_modes_and_labels_remain_independent():
    a, b = row("a", True), row("b")
    c = row("c", True, "qualifying")
    c["outcome"]["grid_gain"] = 1
    d = row("d", False, "qualifying")
    plan = training_weight_plan([a, b, c, d])
    assert plan["practice"]["personal_best"]["positive"] == 1
    assert plan["practice"]["first_time"]["weights"] is None
    assert "grid_gain" not in plan["practice"]
    assert plan["qualifying"]["grid_gain"]["negative"] == 0
    assert plan["qualifying"]["grid_gain"]["weights"] is None


def test_duplicate_sample_is_rejected():
    a = row("a")
    with pytest.raises(ValueError):
        training_weight_plan([a, a])
