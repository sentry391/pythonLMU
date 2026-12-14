import unittest
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION, DEMO_CARS


def board(swapped=False, **changes):
    a,b = [dict(c) for c in DEMO_CARS]
    if swapped:
        a.update(position=2,timeBehindNext=.4,timeBehindLeader=.4,lapsBehindNext=0)
        b.update(position=1,timeBehindLeader=0,timeBehindNext=0)
    b.update(changes)
    return [a,b]


def read(d,t,cars,**session):
    return build_story(dict(DEMO_SESSION,currentEventTime=t,**session),cars,d)


class PositionTests(unittest.TestCase):
    def test_confirmed_leader_change_and_expiry(self):
        d=StoryDirector()
        read(d,10,board())
        self.assertNotEqual(read(d,13,board(True))['title'],'CAMBIO DE LIDERATO')
        news=read(d,16,board(True))
        self.assertEqual(news['title'],'CAMBIO DE LIDERATO')
        self.assertEqual(news['name'],'María García')
        self.assertIn('Daniel Martín',news['story'])
        self.assertEqual(news['rank'],'P1')
        self.assertEqual(read(d,25,board(True))['title'],'CAMBIO DE LIDERATO')
        self.assertNotEqual(read(d,28,board(True))['title'],'CAMBIO DE LIDERATO')

    def test_transient_reversal_not_announced(self):
        d=StoryDirector();read(d,10,board());read(d,13,board(True))
        # Reversion itself is not a new news event; the original ordering
        # should not be announced as a genuine pass after one bad snapshot.
        self.assertNotEqual(read(d,16,board())['title'],'CAMBIO DE LIDERATO')
        self.assertNotEqual(read(d,19,board())['title'],'CAMBIO DE LIDERATO')

    def test_pits_excluded_before_during_and_confirmation(self):
        for step in (0,1,2):
            d=StoryDirector()
            for i in range(3):
                news=read(d,10+i*3,board(i>0,**({'pitting':True} if i==step else {})))
            self.assertNotEqual(news['title'],'CAMBIO DE LIDERATO')

    def test_no_confirmation_in_frozen_clock(self):
        d=StoryDirector();read(d,10,board());read(d,13,board(True))
        self.assertNotEqual(read(d,13,board(True))['title'],'CAMBIO DE LIDERATO')

    def test_discontinuities(self):
        for t,session in [(40,{}),(5,{}),(16,{'trackName':'Otro'}),(16,{'yellowFlagState':'FCY'})]:
            d=StoryDirector();read(d,10,board());read(d,13,board(True))
            self.assertNotEqual(read(d,t,board(True),**session)['title'],'CAMBIO DE LIDERATO')

    def test_identity_change_and_lap_difference(self):
        for changes in ({'driverName':'Otra persona'},{'lapsCompleted':23},{'carClass':'Hypercar'}):
            d=StoryDirector();read(d,10,board());read(d,13,board(True,**changes))
            self.assertNotEqual(read(d,16,board(True,**changes))['title'],'CAMBIO DE LIDERATO')

    def test_same_category_position_not_general(self):
        d=StoryDirector()
        hc=dict(DEMO_CARS[0],slotId=9,driverName='Ana Ruiz',carClass='Hypercar',position=1)
        for i in range(3):
            cars=[dict(c,position=c['position']+1) for c in board(i>0)]
            result=read(d,10+i*3,[hc]+cars)
        self.assertEqual(result['title'],'CAMBIO DE LIDERATO')
        self.assertIn('GT3',result['story'])

    def test_other_position_swap(self):
        d=StoryDirector()
        leader=dict(DEMO_CARS[0],slotId=9,driverName='Ana Ruiz',position=1)
        for i in range(3):
            cars=[dict(c,position=c['position']+1) for c in board(i>0)]
            result=read(d,10+i*3,[leader]+cars)
        self.assertEqual(result['title'],'CAMBIO DE POSICIÓN')
        self.assertIn('P2',result['story'])
        self.assertIn('Daniel Martín (P3)',result['story'])

    def test_roster_change_cancels(self):
        d=StoryDirector();read(d,10,board());read(d,13,board(True))
        self.assertNotEqual(read(d,16,board(True)+[dict(DEMO_CARS[0],slotId=8,driverName='Otro',position=3)])['title'],'CAMBIO DE LIDERATO')
