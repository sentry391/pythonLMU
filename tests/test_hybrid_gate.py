from autopilot.hybrid_gate import decision, assess


def evidence():
    return {"status": "observing", "mode": "race", "session_id": "s1",
            "published_monotonic": 100.0, "cpu_percent_one_core": 20.0, "queue_dropped": 0,
            "heads": {"position_change": {"evaluated": 200, "skill": .10, "sufficient_examples": True}},
            "shadow_ranking": {"changed": 35, "changed_paired": 30, "changed_better": 18,
                               "changed_worse": 8, "changed_tied": 4, "changed_mean_delta": .1}}


def review(stats=None, **changes):
    context = {"opted_in": True, "live": True, "protected": 0, "focus_seconds": 10}
    context.update(changes)
    return decision(evidence() if stats is None else stats, "race", "s1", 101, **context)


def test_review_ready_never_authorizes_control():
    result = review()
    assert result["state"] == "review_ready"
    assert result["max_influence"] == .2
    assert result["actuation_enabled"] is False
    assert review(opted_in=False)["state"] == "blocked"


def test_live_safeguards_fail_closed():
    for kwargs in ({"live": False}, {"incident": True}, {"pinned": True},
                   {"protected": 1}, {"protected": None}, {"focus_seconds": 9.9},
                   {"competing_model": True}):
        assert review(**kwargs)["state"] == "blocked"


def test_session_and_worker_health():
    for key, value in (("published_monotonic", 90), ("cpu_percent_one_core", 60),
                       ("queue_dropped", 1), ("status", "overloaded"), ("session_id", "s2")):
        stats = evidence()
        stats[key] = value
        assert review(stats)["state"] == "blocked"


def test_prediction_and_changed_pair_thresholds():
    stats = evidence()
    stats["heads"]["position_change"]["evaluated"] = 199
    assert "prediction" in assess(stats, "race", "s1", 101)
    stats = evidence()
    stats["shadow_ranking"]["changed"] = 100
    assert "ranking" in assess(stats, "race", "s1", 101)
    stats = evidence()
    stats["shadow_ranking"]["changed_mean_delta"] = float("nan")
    assert "ranking" in assess(stats, "race", "s1", 101)
