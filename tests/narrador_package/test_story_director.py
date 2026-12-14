import unittest
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION, DEMO_CARS


def story(d, t, gap, cars=None, **session):
    if cars is None:
        cars=[DEMO_CARS[0],dict(DEMO_CARS[1],timeBehindNext=gap,timeBehindLeader=gap)]
    return build_story(dict(DEMO_SESSION,currentEventTime=t,**session),cars,d)


class TrendTests(unittest.TestCase):
    def test_closing_requires_history(self):
        d=StoryDirector()
        self.assertNotEqual(story(d,10,1.0)['title'],'RECORTA DISTANCIAS')
        self.assertNotEqual(story(d,13,.8)['title'],'RECORTA DISTANCIAS')
        result=story(d,16,.6)
        self.assertEqual(result['title'],'RECORTA DISTANCIAS')
        self.assertIn('María García (P2)',result['story'])
        self.assertIn('Daniel Martín (P1)',result['story'])

    def test_constant_or_growing_gap_not_closing(self):
        for gaps in [(0.8,0.8,0.8),(.6,.7,.9),(1.0,.4,.7)]:
            d=StoryDirector()
            for i,g in enumerate(gaps):
                result=story(d,10+3*i,g)
            self.assertNotEqual(result['title'],'RECORTA DISTANCIAS')

    def test_approaching_from_outside_close_battle(self):
        d=StoryDirector()
        for i,g in enumerate((2.2,1.9,1.6)):
            result=story(d,10+3*i,g)
        self.assertEqual(result['title'],'RECORTA DISTANCIAS')

    def test_reset_after_gap_or_clock_rollback(self):
        for t in (40,5):
            d=StoryDirector()
            story(d,10,1.1);story(d,13,.8)
            self.assertNotEqual(story(d,t,.5)['title'],'RECORTA DISTANCIAS')

    def test_driver_swap_resets_trend(self):
        d=StoryDirector();story(d,10,1.1);story(d,13,.8)
        cars=[DEMO_CARS[0],dict(DEMO_CARS[1],driverName='Otro piloto',timeBehindNext=.5)]
        self.assertNotEqual(story(d,16,.5,cars)['title'],'RECORTA DISTANCIAS')

    def test_yellow_invalidates_history(self):
        d=StoryDirector();story(d,10,1.1);story(d,13,.8)
        result=story(d,16,.5,yellowFlagState='FCY')
        self.assertNotIn('LUCHA',result['title'])
        self.assertNotEqual(story(d,19,.4)['title'],'RECORTA DISTANCIAS')

    def test_no_trend_with_frozen_clock(self):
        d=StoryDirector();story(d,10,1.1);story(d,10,.8)
        self.assertNotEqual(story(d,10,.5)['title'],'RECORTA DISTANCIAS')

    def test_rotate_valid_battles(self):
        d=StoryDirector()
        cars=[DEMO_CARS[0],DEMO_CARS[1],dict(DEMO_CARS[0],slotId=3,driverName='Ana Ruiz',carClass='Hypercar',position=3),dict(DEMO_CARS[1],slotId=4,driverName='Luis Vega',carClass='Hypercar',position=4,timeBehindNext=.7,focus=False)]
        for t in (10,13,16,19):
            self.assertEqual(story(d,t,.42,cars)['name'],'María García')
        self.assertEqual(story(d,22,.42,cars)['name'],'Luis Vega')
        for t in (25,28,31):
            self.assertEqual(story(d,t,.42,cars)["name"],"Luis Vega")
        self.assertEqual(story(d,34,.42,cars)['name'],'Luis Vega')

    def test_invalidated_battle_not_held(self):
        d=StoryDirector();story(d,10,.42)
        cars=[DEMO_CARS[0],dict(DEMO_CARS[1],pitting=True)]
        self.assertNotIn('LUCHA',story(d,13,.42,cars)['title'])

if __name__=='__main__':unittest.main()
