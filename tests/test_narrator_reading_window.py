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


def test_position_window_extends_but_invalid_order_cancels():
    from narrador_lmu.position_news import PositionNews
    p = PositionNews()
    a = dict(slot=1, name='A', position=1, lapsCompleted=5)
    b = dict(slot=2, name='B', position=2, lapsCompleted=5)
    def observe(t, swapped=False):
        cars = [dict(b, position=1), dict(a, position=2)] if swapped else [a,b]
        return p.observe(dict(DEMO_SESSION, currentEventTime=t), {'GT3':cars}, True, lambda c: True)
    observe(100)
    observe(103, True)
    assert observe(106, True)
    p.extend_reading_window(20)
    for t in (109,112,115,118,121,124):
        assert observe(t, True)
    assert observe(127, True) is None


def test_position_extended_window_never_holds_invalid_classification():
    from narrador_lmu.position_news import PositionNews
    p = PositionNews()
    a = dict(slot=1, name='A', position=1, lapsCompleted=5)
    b = dict(slot=2, name='B', position=2, lapsCompleted=5)
    def observe(t, cars):
        return p.observe(dict(DEMO_SESSION, currentEventTime=t), {'GT3':cars}, True, lambda c: True)
    swapped = [dict(b, position=1), dict(a, position=2)]
    observe(100,[a,b])
    observe(103,swapped)
    assert observe(106,swapped)
    p.extend_reading_window(20)
    assert observe(109,[a,b]) is None
