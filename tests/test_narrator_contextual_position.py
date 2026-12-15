"""Regression coverage for contextual classification news, without LMU."""
from narrador_lmu.narrador import StoryDirector, build_story, DEMO_SESSION, DEMO_CARS


def frame(director, t, gap, swapped=False, green=True, session="RACE1"):
    a, b = [dict(c) for c in DEMO_CARS]
    if swapped:
        a, b = b, a
    a.update(position=1, timeBehindLeader=0, timeBehindNext=0)
    b.update(position=2, timeBehindLeader=gap, timeBehindNext=gap, lapsBehindNext=0)
    return build_story(dict(DEMO_SESSION, session=session, currentEventTime=t,
                            gamePhase=5 if green else 6), [a, b], director)


def approach(director, gaps=(1.1, .9, .7, .5)):
    for i, gap in enumerate(gaps):
        frame(director, 100 + 3*i, gap)


def test_confirmed_change_links_observed_approach():
    d = StoryDirector()
    approach(d)
    pending = frame(d, 112, .4, swapped=True)
    assert "segundos anteriores" not in pending["story"]
    confirmed = frame(d, 115, .5, swapped=True)
    assert confirmed["title"] == "CAMBIO DE LIDERATO"
    assert "segundos anteriores" in confirmed["story"]


def test_change_without_approach_has_no_context():
    d = StoryDirector()
    approach(d, (.7, .7, .7, .7))
    frame(d, 112, .4, swapped=True)
    confirmed = frame(d, 115, .5, swapped=True)
    assert confirmed["title"] == "CAMBIO DE LIDERATO"
    assert "segundos anteriores" not in confirmed["story"]


def test_session_reset_discards_old_approach():
    d = StoryDirector()
    approach(d)
    frame(d, 112, .4, swapped=True, session="RACE2")
    result = frame(d, 115, .5, swapped=True, session="RACE2")
    assert "segundos anteriores" not in result["story"]


def test_unconfirmed_swap_cannot_emit_context():
    d = StoryDirector()
    approach(d)
    frame(d, 112, .4, swapped=True)
    result = frame(d, 115, .5)
    assert "segundos anteriores" not in result["story"]


def test_non_green_frame_invalidates_approach():
    d = StoryDirector()
    approach(d)
    frame(d, 112, .4, swapped=True)
    frame(d, 115, .5, swapped=True, green=False)
    result = frame(d, 118, .5, swapped=True)
    assert "segundos anteriores" not in result["story"]
