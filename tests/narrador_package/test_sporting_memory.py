import unittest
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION, DEMO_CARS, build_replay_story
from narrador_lmu.sporting_memory import SportingMemory, identity


def board(order=(3,4,5), **changes):
    cars = [dict(slot=k, name=f'Driver {k}', cls='Hypercar', position=i+1,
                 rank=i+1, lapsCompleted=24) for i,k in enumerate(order)]
    for c in cars:
        if c['slot']==5:
            c.update(changes)
    return {'Hypercar': cars}


def observe(m, t, order=(3,4,5), green=True, session=None, **changes):
    return m.observe(dict(DEMO_SESSION, currentEventTime=t, **(session or {})), board(order, **changes), green)


def baseline():
    m=SportingMemory()
    observe(m,0); observe(m,3); observe(m,6)
    return m


class MemoryTests(unittest.TestCase):
    def test_gain_requires_confirmation(self):
        m=baseline()
        self.assertEqual(observe(m,9,(5,3,4)),{})
        self.assertEqual(observe(m,9,(5,3,4)),{})
        result=observe(m,12,(5,3,4))[(5,'Driver 5','')]
        self.assertEqual(result,dict(initial=3,current=1,gain=2,best=1,worst=3))
        self.assertEqual(observe(m,15,(3,5,4)),{})
        self.assertEqual(observe(m,18,(3,5,4)),{})

    def test_unconfirmed_spike_not_recorded(self):
        m=baseline()
        observe(m,9,(5,3,4)); observe(m,12); observe(m,15)
        item=m.classes['Hypercar']['history'][(5,'Driver 5','')]
        self.assertEqual(item['best'],3)
        self.assertEqual(item['initial'],3)

    def test_roster_change_cannot_claim_gain(self):
        m=baseline()
        observe(m,9,(5,3)); self.assertEqual(observe(m,12,(5,3)),{})
        self.assertEqual(m.classes['Hypercar']['history'][(5,'Driver 5','')]['initial'],1)

    def test_driver_swap_or_lap_regression_resets(self):
        for change in (dict(name='New driver'),dict(lapsCompleted=23),dict(vehicleName='New car')):
            m=baseline(); observe(m,9,(5,3,4),**change)
            self.assertEqual(observe(m,12,(5,3,4),**change),{})

    def test_invalid_class_resets(self):
        for change in (dict(disconnected=True),dict(suspended=True),dict(underYellow=True),
                       dict(lapsCompleted=None),dict(name='Slot 05'),dict(position=2)):
            m=baseline(); observe(m,9,(5,3,4),**change)
            self.assertNotIn('Hypercar',m.classes)
            self.assertEqual(observe(m,12,(5,3,4)),{})
            self.assertEqual(observe(m,15,(5,3,4)),{})

    def test_new_segment_cannot_claim_gain(self):
        cases = ((lambda m:observe(m,9,green=False),12,{}),
                 (lambda m:m.reset(),9,{}),
                 (lambda m:observe(m,30,(5,3,4)),33,{}),
                 (lambda m:observe(m,1,(5,3,4)),4,{}),
                 (lambda m:observe(m,9,(5,3,4),session={'startEventTime':100}),12,{'session':{'startEventTime':100}}))
        for action, t, kw in cases:
            m=baseline(); action(m)
            self.assertEqual(observe(m,t,(5,3,4),**kw),{})
            self.assertEqual(observe(m,t+3,(5,3,4),**kw),{})
            self.assertEqual(m.classes['Hypercar']['history'][(5,'Driver 5','')]['initial'],1)

    def test_bounded_history(self):
        m=baseline()
        for i in range(1,151):
            observe(m,6+i*3,lapsCompleted=24+i)
        h=m.classes['Hypercar']['history'][(5,'Driver 5','')]
        self.assertEqual(len(h['samples']),120)
        self.assertEqual(h['initial'],3)

    def test_secondary_integration(self):
        d=StoryDirector()
        found=None
        for t in range(0,81,3):
            order=(3,4,5) if t<12 else (5,3,4)
            extra=[dict(slotId=c['slot'],driverName=c['name'],carClass='Hypercar',
                        position=c['position']+2,lapsCompleted=24) for c in board(order)['Hypercar']]
            data=build_story(dict(DEMO_SESSION,currentEventTime=t),list(DEMO_CARS)+extra,d)
            sec=data['secondary']
            if sec and sec['title']=='PROGRESO EN CATEGORÍA':
                found=sec; break
        self.assertIsNotNone(found)
        self.assertEqual(found['name'],'Driver 5')
        self.assertEqual(found['metric'],'+2 plazas')
        self.assertIn('desde el seguimiento',found['detail'])
        self.assertNotIn('secondary',build_replay_story({'kind':'manual'}))
        d.reset(); self.assertEqual(d.memory.classes,{})

    def test_exclusion_of_main_subject(self):
        from narrador_lmu.secondary_news import SecondaryNews
        m=baseline(); observe(m,9,(5,3,4)); gains=observe(m,12,(5,3,4))
        group=board((5,3,4))
        c=group['Hypercar'][0]
        sec=SecondaryNews().choose(dict(DEMO_SESSION,currentEventTime=12),group,c,{5},lambda _:True,True,False,gains)
        self.assertNotEqual(sec['name'],'Driver 5')

if __name__=='__main__': unittest.main()
