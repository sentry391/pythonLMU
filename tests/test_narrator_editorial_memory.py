from narrador_lmu.narrador import StoryDirector, DEMO_SESSION


def test_practice_editorial_memory_rotates_then_holds():
    d = StoryDirector()
    a = dict(slot=1, name='A', cls='GT3', rank=1, bestLapTime=100)
    b = dict(slot=2, name='B', cls='GT3', rank=2, bestLapTime=101)
    def pick(t, preferred=a):
        return d.practice_subject(dict(DEMO_SESSION, session='PRACTICE1', currentEventTime=t),
                                  [a,b], preferred, lambda c: True)
    assert pick(100) == a
    for t in (103,106,109):
        assert pick(t,b) == a
    assert pick(112) == b
    for t in (115,118,121,124,127):
        assert pick(t) == b
    a['bestLapTime'] = 99
    assert pick(130) == a


def test_practice_editorial_memory_invalid_subject_is_not_held():
    d = StoryDirector()
    a = dict(slot=1, name='A', cls='GT3', rank=1, bestLapTime=100)
    b = dict(slot=2, name='B', cls='GT3', rank=2, bestLapTime=101)
    def pick(t):
        return d.practice_subject(dict(DEMO_SESSION, session='PRACTICE1', currentEventTime=t),
                                  [a,b], a, lambda c: not c.get('pitting'))
    assert pick(100) == a
    a['pitting'] = True
    assert pick(103) == b
    d.reset()
    a['pitting'] = False
    assert pick(106) == a
