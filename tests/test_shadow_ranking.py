from autopilot.shadow_ranking import ShadowRanking


def forecast(clock, pred, seen=100):
    return (clock, None, [pred], None, seen)


def test_paired_comparison_uses_only_fresh_matching_forecasts():
    ranking = ShadowRanking()
    candidates = [("a", 100), ("b", 99), ("c", 50)]
    forecasts = {"a": forecast(30, -1), "b": forecast(30, 1), "c": forecast(30, 0)}
    assert not ranking.compare("race", candidates, 32, forecasts, 100)
    assert not ranking.compare("race", candidates, 30, {k:v for k,v in forecasts.items() if k != "a"}, 100)
    assert ranking.compare("race", candidates, 31, forecasts, 100)
    assert ranking.stats()["changed"] == 1
    assert not ranking.compare("race", candidates, 31, forecasts, 100)
    ranking.resolve("b", 1.0, 40)
    assert ranking.stats()["paired"] == 0
    ranking.resolve("a", .5, 40)
    assert ranking.stats()["better"] == 1
    assert ranking.stats()["mean_utility_delta"] == .5


def test_reject_unsynchronized_or_untrained():
    ranking = ShadowRanking()
    candidates = [("a", 10), ("b", 9)]
    assert not ranking.compare("practice", candidates, 31, {"a":forecast(30, .1), "b":forecast(31, .9)}, 100)
    assert not ranking.compare("practice", candidates, 31, {"a":forecast(30, .1, 99), "b":forecast(30, .9)}, 100)
    assert ranking.compare("practice", candidates, 31, {"a":forecast(30, .1), "b":forecast(30, .9)}, 100)
    ranking.resolve("a", 0, 40)
    assert ranking.stats()["tied"] == 1
    assert ranking.stats()["paired"] == 1


def test_missing_outcome_expires_without_inventing_negative():
    ranking = ShadowRanking()
    candidates = [("a", 10), ("b", 9.9), ("c", 1)]
    forecasts = {"a":forecast(30, 0), "b":forecast(30, 1), "c":forecast(30, 0)}
    assert ranking.compare("practice", candidates, 30, forecasts, 100)
    ranking.resolve("a", 1, 40)
    ranking.resolve("other", 0, 43)
    assert ranking.stats()["expired"] == 1
    assert ranking.stats()["paired"] == 0


def test_clock_advance_expires_unresolved_comparison():
    ranking = ShadowRanking()
    candidates = [("a", 10), ("b", 9)]
    assert ranking.compare("practice", candidates, 30, {"a":forecast(30, .1), "b":forecast(30, .9)}, 100)
    ranking.advance(43)
    assert ranking.stats()["expired"] == 1
    assert ranking.stats()["pending"] == 0
