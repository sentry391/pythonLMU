from narrador_lmu.narrador import StoryDirector, reading_seconds, DEMO_SESSION


def test_reading_window_boundaries():
    for length, expected in ((0, 8), (60, 8), (61, 12), (120, 12),
                             (121, 16), (180, 16), (181, 20)):
        assert reading_seconds('x' * length) == expected


def test_long_battle_stays_selected_until_reading_window_expires():
    d = StoryDirector()
    a = dict(cls='GT3', slot=1, name='A', rank=1)
    b = dict(cls='GT3', slot=2, name='B', rank=2)
    c = dict(cls='Hypercar', slot=3, name='C', rank=1)
    e = dict(cls='Hypercar', slot=4, name='D', rank=2)
    pairs = [(.4, a, b), (.5, c, e)]
    def select(t, candidates=pairs):
        return d.choose(dict(DEMO_SESSION, currentEventTime=t), candidates, True)
    assert select(100)[1] == a
    d.set_battle_reading_window('x' * 181)
    for t in (103, 106, 109, 112, 115, 118):
        assert select(t)[1] == a
    assert select(121)[1] == c


def test_invalid_battle_is_not_retained():
    d = StoryDirector()
    a = dict(cls='GT3', slot=1, name='A', rank=1)
    b = dict(cls='GT3', slot=2, name='B', rank=2)
    assert d.choose(dict(DEMO_SESSION, currentEventTime=100), [(.4, a, b)], True)
    d.set_battle_reading_window('x' * 181)
    assert d.choose(dict(DEMO_SESSION, currentEventTime=103), [], True) is None
