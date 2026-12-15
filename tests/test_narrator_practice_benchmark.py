from narrador_lmu.narrador import practice_benchmark, fmt_gap


def car(slot, best, position=None):
    return dict(slot=slot, name=f"Driver {slot}", cls="GT3",
                position=slot if position is None else position, bestLapTime=best)


def test_leader_advantage_and_deficit_use_category_best_laps():
    a, b, c = car(1, 100), car(2, 101), car(3, 104)
    assert practice_benchmark(a, [a, b, c]) == ("advantage", b["name"], fmt_gap(1))
    assert practice_benchmark(c, [a, b, c]) == ("deficit", a["name"], fmt_gap(4))


def test_incomplete_or_ambiguous_classification_is_not_compared():
    a = car(1, 100)
    for group in ([a], [a, car(2, 0)], [a, car(2, None)],
                  [a, car(2, 100)], [a, car(2, 101, position=1)]):
        assert practice_benchmark(a, group) is None


def test_timing_benchmark_not_inferred_from_track_position():
    a, b = car(1, 105), car(2, 100)
    assert practice_benchmark(a, [a, b]) == ("deficit", b["name"], fmt_gap(5))
