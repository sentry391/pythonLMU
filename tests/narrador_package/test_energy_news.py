import unittest
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION, DEMO_CARS


def read(d, t, lap, ve, **changes):
    car = dict(DEMO_CARS[1], lapsCompleted=lap, veFraction=ve,
               timeBehindNext=8, timeBehindLeader=8)
    car.update(changes.pop('car', {}))
    return build_story(dict(DEMO_SESSION, currentEventTime=t, **changes),
                       [dict(DEMO_CARS[0], lapsCompleted=lap, veFraction=.7), car], d)


def history(d):
    for i,ve in enumerate((.48,.38,.28)):
        assert read(d,10+i*3,24+i,ve)['title'] != 'ESTRATEGIA ENERGÉTICA'


class EnergyTests(unittest.TestCase):
    def test_two_full_laps_required_and_name(self):
        d=StoryDirector();history(d)
        result=read(d,19,27,.18)
        self.assertEqual(result['title'],'ESTRATEGIA ENERGÉTICA')
        self.assertIn('María García (P2 de GT3)',result['story'])
        self.assertIn('1,8 vueltas',result['story'])
        self.assertEqual(result['metric'],'18%')

    def test_no_repetition_same_stint(self):
        d=StoryDirector();history(d);read(d,19,27,.18)
        for t in (22,25,28):
            self.assertEqual(read(d,t,27,.17)['title'],'ESTRATEGIA ENERGÉTICA')
        for t in range(31,82,3):
            self.assertNotEqual(read(d,t,27,.16)['title'],'ESTRATEGIA ENERGÉTICA')

    def test_invalid_breaks_history(self):
        for bad in (None,False,-.2,1.1,float('nan')):
            d=StoryDirector();history(d);read(d,19,27,bad)
            self.assertNotEqual(read(d,22,27,.15)['title'],'ESTRATEGIA ENERGÉTICA')

    def test_reset_cases(self):
        for time,lap,ve,changes in ((19,27,.18,{'car':{'pitting':True}}),
                (19,27,.18,{'car':{'pitState':'Entering'}}),
                (19,27,.18,{'car':{'driverName':'Otro'}}),
                (19,27,.18,{'car':{'underYellow':True}}),
                (19,27,.18,{'yellowFlagState':'FCY'}),
                (19,27,.18,{'session':'QUALIFY1'}),
                (19,27,.18,{'trackName':'Otro'}),(40,27,.18,{}),
                (5,27,.18,{}),(19,29,.18,{}),(19,27,.9,{}),(16,27,.18,{})):
            d=StoryDirector();history(d)
            self.assertNotEqual(read(d,time,lap,ve,**changes)['title'],'ESTRATEGIA ENERGÉTICA')

    def test_zero_no_invented_consumption(self):
        d=StoryDirector()
        for i in range(5):
            self.assertNotEqual(read(d,10+3*i,24+i,0)['title'],'ESTRATEGIA ENERGÉTICA')

    def test_inconsistent_consumption(self):
        d=StoryDirector()
        for i,ve in enumerate((.6,.5,.49,.18)):
            self.assertNotEqual(read(d,10+3*i,24+i,ve)['title'],'ESTRATEGIA ENERGÉTICA')

    def test_no_fuel_substitution(self):
        d=StoryDirector()
        for i in range(5):
            self.assertNotEqual(read(d,10+3*i,24+i,None,car={'fuelFraction':.01})['title'],'ESTRATEGIA ENERGÉTICA')

    def test_recharge_and_missing_current(self):
        for value in (.9,None):
            d=StoryDirector();history(d);read(d,19,27,.18)
            self.assertNotEqual(read(d,22,27,value)['title'],'ESTRATEGIA ENERGÉTICA')

if __name__=='__main__':unittest.main()
