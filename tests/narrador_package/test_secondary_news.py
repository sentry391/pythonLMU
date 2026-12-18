import unittest
from narrador_lmu.narrador import build_story, build_replay_story, StoryDirector, DEMO_SESSION, DEMO_CARS, settings
from narrador_lmu.secondary_news import class_gap


def extra(**kw):
    return dict(dict(slotId=3,driverName='Thomas Laurent',carClass='Hypercar',position=3,lapsCompleted=24,veFraction=.12),**kw)


def frame(d, t=10, cars=None, **kw):
    return build_story(dict(DEMO_SESSION,currentEventTime=t,**kw),cars if cars is not None else [*DEMO_CARS,extra()],d)


class SecondaryTests(unittest.TestCase):
    def test_complementary_energy(self):
        data=frame(StoryDirector())
        self.assertEqual(data['name'],'María García')
        self.assertEqual(data['secondary']['name'],'Thomas Laurent')
        self.assertEqual(data['secondary']['metric'],'12 %')
        self.assertIn('sin estimar',data['secondary']['detail'])

    def test_fuel_only_category_uses_fuel_not_zero_ve(self):
        for category in ('LMP2','LMP2_ELMS','LMP3','GTE','LMGTE','IC'):
            data=frame(StoryDirector(),cars=[*DEMO_CARS,extra(carClass=category,veFraction=0,fuelFraction=.12)])
            self.assertEqual(data['secondary']['title'],'COMBUSTIBLE')
            self.assertEqual(data['secondary']['metric'],'12 %')

    def test_unknown_fuel_not_reported_as_empty_tank(self):
        for value in (None,0,False,-1,1.1,float('nan')):
            data=frame(StoryDirector(),cars=[*DEMO_CARS,extra(carClass='LMP2',veFraction=0,fuelFraction=value)])
            self.assertNotIn(data['secondary']['title'],('COMBUSTIBLE','ENERGÍA VIRTUAL'))

    def test_primary_fuel_only_metadata(self):
        car=extra(carClass='LMP2_ELMS',veFraction=0,fuelFraction=.34,position=1)
        data=frame(StoryDirector(),cars=[car])
        self.assertEqual(data['ve'],'—')
        self.assertEqual(data['fuel'],'34%')
        self.assertEqual(frame(StoryDirector(),cars=[dict(car,fuelFraction=0)])['fuel'],'—')

    def test_primary_rival_excluded(self):
        data=frame(StoryDirector(),cars=list(DEMO_CARS))
        self.assertIsNone(data['secondary'])

    def test_invalid_energy_not_used(self):
        for v in (None,True,-1,1.1,float('nan')):
            self.assertNotEqual(frame(StoryDirector(),cars=[*DEMO_CARS,extra(veFraction=v)])['secondary']['title'],'ENERGÍA VIRTUAL')

    def test_no_disconnected_or_suspended(self):
        for k in ('disconnected','suspended','underYellow'):
            self.assertIsNone(frame(StoryDirector(),cars=[*DEMO_CARS,extra(**{k:True})])['secondary'])

    def test_current_pit_not_predicted(self):
        self.assertEqual(frame(StoryDirector(),cars=[*DEMO_CARS,extra(pitting=True)])['secondary']['metric'],'BOXES')
        self.assertIsNone(frame(StoryDirector(),cars=[*DEMO_CARS,extra(pitting=True,inGarageStall=True)])['secondary'])

    def test_rotation_and_reset(self):
        d=StoryDirector()
        first=frame(d)['secondary']['title']
        for t in (13,16,19):
            self.assertEqual(frame(d,t)['secondary']['title'],first)
        self.assertNotEqual(frame(d,22)['secondary']['title'],first)
        d.reset()
        self.assertEqual(frame(d,25)['secondary']['title'],first)

    def test_invalidated_subject_removed_immediately(self):
        d=StoryDirector(); frame(d)
        self.assertIsNone(frame(d,13,cars=[*DEMO_CARS,extra(disconnected=True)])['secondary'])

    def test_yellow_and_replay(self):
        self.assertIsNone(frame(StoryDirector(),yellowFlagState='FCY')['secondary'])
        self.assertNotIn('secondary',build_replay_story(dict(kind='manual')))

    def test_timed_session(self):
        data=frame(StoryDirector(),cars=[*DEMO_CARS,extra(bestLapTime=209.4)],session='QUALIFY1')
        self.assertEqual(data['secondary']['title'],'MEJOR TIEMPO DE CATEGORÍA')
        self.assertEqual(data['secondary']['metric'],'3:29,400')

    def test_gap_requires_compatible_lap_and_valid_data(self):
        a=dict(position=3,lapsCompleted=10)
        b=dict(position=4,lapsCompleted=10,lapsBehindNext=0,timeBehindNext=8.4)
        self.assertEqual(class_gap(a,b),8.4)
        self.assertIsNone(class_gap(a,dict(b,lapsCompleted=9)))
        self.assertIsNone(class_gap(a,dict(b,timeBehindNext=0)))
        self.assertIsNone(class_gap(a,dict(b,position=5)))

    def test_simultaneous_pit_news_shortens_only_urgent_hold(self):
        from narrador_lmu.secondary_news import SecondaryNews
        d=SecondaryNews()
        subject=dict(slot=1,name='Primary',cls='GT3',position=1,rank=1)
        cars=[dict(slot=i,name=f'Driver {i}',cls='Hypercar',position=i,rank=i-1,
                   lapsCompleted=24,pitting=True) for i in (2,3,4)]
        events=[dict(kind='entry',subject=c,at=0,visits=1) for c in cars]
        def choose(t, pits):
            return d.choose(dict(DEMO_SESSION,currentEventTime=t),
                            {'Hypercar':cars},subject,{1},lambda c: not c.get('pitting'),
                            True,False,pits=pits)
        self.assertEqual(choose(0,events)['name'],'Driver 2')
        self.assertEqual(choose(3,events)['name'],'Driver 2')
        self.assertEqual(choose(6,events)['name'],'Driver 3')
        self.assertEqual(choose(9,events)['name'],'Driver 3')
        self.assertEqual(choose(12,events)['name'],'Driver 3')
        self.assertEqual(choose(15,events)['name'],'Driver 3')
        self.assertEqual(choose(18,events)['name'],'Driver 4')

    def test_settings_backwards_compatible(self):
        self.assertIs(settings({})['secondary'],True)
        self.assertIs(settings({'secondary':False})['secondary'],False)
        self.assertIs(settings({'secondary':'false'})['secondary'],True)


    def test_timed_secondary_prefers_changed_fact_over_recent_identical_fact(self):
        from narrador_lmu.secondary_news import SecondaryNews
        d=SecondaryNews()
        primary=dict(slot=1,name='Primary',cls='GT3',position=1,rank=1,bestLapTime=100)
        others=[dict(slot=i,name=f'Driver {i}',cls='GT3',position=i,rank=i,bestLapTime=100+i)
                for i in (2,3,4)]
        def choose(t, excluded=()):
            return d.choose(dict(DEMO_SESSION,currentEventTime=t,session='QUALIFY1'),
                            {'GT3':[primary,*others]},primary,{1,*excluded},lambda c: True,
                            False,True)
        self.assertEqual(choose(0)['name'],'Driver 2')
        for t in (3,6,9,12):
            result=choose(t)
        self.assertEqual(result['name'],'Driver 3')
        for t in range(15,54,3):
            self.assertEqual(choose(t,(2,3))['name'],'Driver 4')
        others[1]['bestLapTime']=102.5
        self.assertEqual(choose(54)['name'],'Driver 3')
        self.assertEqual(choose(57)['metric'],'+2,50 s')
