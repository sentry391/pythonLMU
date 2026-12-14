import unittest
from narrador_lmu.pace_news import PaceNews
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION, DEMO_CARS


def board(lap=10, gap=8, **changes):
    a=dict(slot=3,name='Thomas Laurent',cls='Hypercar',position=3,rank=1,
           lapsCompleted=lap,lastLapTime=60.6,vehicleName='Hypercar A')
    b=dict(slot=4,name='Elena Ruiz',cls='Hypercar',position=4,rank=2,
           lapsCompleted=lap,lastLapTime=60.0,timeBehindNext=gap,lapsBehindNext=0,
           vehicleName='Hypercar B')
    b.update(changes)
    return {'Hypercar':[a,b]}


def active(c):
    return not any(c.get(k) for k in ('pitting','inGarageStall','disconnected','suspended'))


def observe(p,t,lap=10,gap=8,green=True,**changes):
    return p.observe(dict(DEMO_SESSION,currentEventTime=t),board(lap,gap,**changes),green,active)


def pace_only(news):
    return [n for n in news if n['kind']=='pace']


def baseline(p,end=243,**kw):
    result=[]
    for t in range(0,end+1,3):
        result=observe(p,t,lap=10+t//60,**kw)
    return result


class PaceTests(unittest.TestCase):
    def test_requires_four_observed_crossings_and_confirmation(self):
        p=PaceNews()
        self.assertFalse(pace_only(baseline(p,240)))
        self.assertFalse(pace_only(observe(p,240,lap=14)))
        news=pace_only(observe(p,243,lap=14))
        self.assertEqual(len(news),1)
        self.assertEqual(news[0]['subject']['name'],'Elena Ruiz')
        self.assertAlmostEqual(news[0]['value'],.6)
        self.assertEqual(news[0]['laps'],3)

    def test_missing_and_implausible_times(self):
        for last in (None,0,True,float('nan'),500):
            self.assertFalse(pace_only(baseline(PaceNews(),lastLapTime=last)))

    def test_no_advantage_no_comparison(self):
        self.assertFalse(pace_only(baseline(PaceNews(),lastLapTime=60.5)))

    def test_reset_after_invalid_eligibility(self):
        for change in (dict(pitting=True),dict(inGarageStall=True),dict(disconnected=True),
                       dict(underYellow=True),dict(suspended=True),dict(name='Slot 04'),
                       dict(name='New driver'),dict(vehicleName='New vehicle')):
            p=PaceNews(); self.assertTrue(pace_only(baseline(p)))
            self.assertFalse(pace_only(observe(p,246,14,**change)))
            self.assertFalse(pace_only(observe(p,249,14)))

    def test_no_comparison_across_skipped_laps_or_lapped_cars(self):
        p=PaceNews(); baseline(p)
        self.assertFalse(pace_only(observe(p,246,16)))
        p=PaceNews(); baseline(p)
        self.assertFalse(pace_only(observe(p,246,14,lapsCompleted=13)))

    def test_corrected_last_time_invalidates_comparison(self):
        p=PaceNews(); baseline(p)
        self.assertFalse(pace_only(observe(p,246,14,lastLapTime=62.0)))

    def test_clock_gap_flag_and_explicit_reset(self):
        for reset in ('gap','flag','reset'):
            p=PaceNews(); baseline(p)
            if reset=='gap':
                self.assertFalse(pace_only(observe(p,260,14)))
            elif reset=='flag':
                self.assertFalse(observe(p,246,14,green=False))
                self.assertFalse(pace_only(observe(p,249,14)))
            else:
                p.reset(); self.assertFalse(pace_only(observe(p,246,14)))

    def test_gap_trend_and_discontinuity(self):
        p=PaceNews()
        for t,gap in ((0,8.0),(3,7.8),(6,7.6)):
            self.assertFalse(observe(p,t,gap=gap))
        news=observe(p,9,gap=7.4)
        self.assertEqual(news[0]['kind'],'closing')
        self.assertAlmostEqual(news[0]['value'],.6)
        self.assertEqual(news[0]['seconds'],9)
        self.assertFalse(observe(p,12,gap=9.0))
        self.assertFalse(observe(p,15,gap=7.0,lapsCompleted=9))
        self.assertFalse(observe(p,18,gap=6.9))

    def test_gap_same_lap_and_clock_required(self):
        p=PaceNews()
        for t in (0,3,6,9):
            self.assertFalse(observe(p,t,gap=8-t/3,lapsCompleted=9))
        p=PaceNews()
        for gap in (8,7.5,7,6):
            self.assertFalse(observe(p,0,gap=gap))
        self.assertFalse(observe(p,3,gap=5))

    def test_secondary_integration(self):
        d=StoryDirector(); titles=set()
        for t in range(0,301,3):
            cars=[dict(c) for c in DEMO_CARS]
            for c in board(10+t//60,max(4,8-t*.07))['Hypercar']:
                cars.append(dict(c,slotId=c['slot'],driverName=c['name'],carClass=c['cls']))
            data=build_story(dict(DEMO_SESSION,currentEventTime=t),cars,d)
            sec=data['secondary']
            if sec:
                titles.add(sec['title'])
                self.assertIn(sec['name'],('Elena Ruiz','Thomas Laurent'))
        self.assertIn('RITMO COMPARADO',titles)
        self.assertIn('RECORTA DISTANCIAS',titles)
        d.reset(); self.assertFalse(d.pace.tracks); self.assertFalse(d.pace.gaps)

    def test_both_subjects_excluded_from_secondary(self):
        from narrador_lmu.secondary_news import SecondaryNews
        groups=board(); a,b=groups['Hypercar']
        event=dict(kind='pace',subject=b,rival=a,value=.6,laps=3)
        for excluded in ({3},{4}):
            data=SecondaryNews().choose(dict(DEMO_SESSION,currentEventTime=10),groups,a,excluded,active,True,False,pace=[event])
            self.assertNotEqual(data['title'],'RITMO COMPARADO')


if __name__=='__main__': unittest.main()
