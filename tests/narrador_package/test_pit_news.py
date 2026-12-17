import unittest
from narrador_lmu.pit_news import PitNews
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION, DEMO_CARS
from narrador_lmu.secondary_news import SecondaryNews


def car(pit=False, lap=24, **changes):
    row=dict(slot=3, name='Thomas Laurent', cls='Hypercar', position=3,
             rank=1, pitting=pit, inGarageStall=False, lapsCompleted=lap,
             vehicleName='Hypercar A', veFraction=.65)
    row.update(changes)
    return row


def active(c):
    return not any(c.get(k) for k in ('pitting','inGarageStall','disconnected','suspended'))


def observe(p,t,pit=False,lap=24,green=True,**changes):
    return p.observe(dict(DEMO_SESSION,currentEventTime=t),
                     {'Hypercar':[car(pit,lap,**changes)]},green,active)


def kinds(news):
    return {n['kind'] for n in news}


def visit(p):
    for t,pit in ((0,False),(3,False),(6,True),(9,True),(12,False)):
        observe(p,t,pit)
    return observe(p,15)


class PitTests(unittest.TestCase):
    def test_confirm_entry_and_exit_once(self):
        p=PitNews()
        for t in (0,3): self.assertFalse(observe(p,t))
        self.assertFalse(observe(p,6,True))
        self.assertFalse(observe(p,6,True))
        news=observe(p,9,True)
        self.assertEqual(kinds(news),{'entry','visits'})
        self.assertEqual(news[0]['visits'],1)
        self.assertEqual(observe(p,12,True)[0]['visits'],1)
        self.assertFalse(observe(p,15))
        news=observe(p,18)
        self.assertEqual(kinds(news),{'exit','visits'})
        self.assertEqual(news[0]['visits'],1)

    def test_single_pit_sample_does_not_count(self):
        p=PitNews()
        for t,pit in ((0,False),(3,False),(6,True),(9,False),(12,False)):
            self.assertFalse(observe(p,t,pit))

    def test_first_observation_in_pits_not_a_count(self):
        p=PitNews()
        self.assertFalse(observe(p,0,True))
        self.assertFalse(observe(p,3,True))
        self.assertFalse(observe(p,6))
        news=observe(p,9)
        self.assertEqual(kinds(news),{'exit'})
        self.assertEqual(news[0]['visits'],0)

    def test_complete_stint_laps_exclude_exit_lap_and_require_confirmation(self):
        p=PitNews(); visit(p)
        for t in range(18,43,3):
            self.assertNotIn('stint',kinds(observe(p,t,lap=25 if t>=24 else 24)))
        self.assertNotIn('stint',kinds(observe(p,45,lap=26)))
        news=observe(p,48,lap=26)
        stint=next(n for n in news if n['kind']=='stint')
        self.assertEqual(stint['laps'],1)
        self.assertEqual(stint['seconds'],33)
        self.assertNotIn('exit',kinds(news))

    def test_reset_after_invalid_data_or_identity(self):
        for change in (dict(pitting=None),dict(inGarageStall=None),dict(inGarageStall=True),
                       dict(disconnected=True),dict(suspended=True),dict(underYellow=True),
                       dict(name='New driver'),dict(name='Slot 03'),dict(vehicleName='New vehicle'),
                       dict(finishStatus='DNF'),dict(finishStatus='FSTAT_DNF'),
                       dict(finishStatus='FSTAT_DQ'),dict(finishStatus='FSTAT_FINISHED')):
            p=PitNews(); visit(p)
            row=car(); row.update(change)
            self.assertFalse(p.observe(dict(DEMO_SESSION,currentEventTime=18),{'Hypercar':[row]},True,active))
            self.assertFalse(observe(p,21))

    def test_terminal_car_does_not_generate_secondary_fact(self):
        for status in ('FSTAT_DNF', 'FSTAT_DQ', 'FSTAT_FINISHED'):
            c=car(pit=True, finishStatus=status)
            subject=dict(car(),slot=1,cls='GT3',name='Other')
            result=SecondaryNews().choose(DEMO_SESSION,{'Hypercar':[c]},subject,{1},active,True,False)
            self.assertIsNone(result)

    def test_finish_state_normalization(self):
        from narrador_lmu.driver_status import terminal_status
        for status in ('DNF',' FSTAT_DNF ','fstat_dq','FSTAT_FINISHED','DSQ','retired'):
            self.assertTrue(terminal_status(status),status)
        for status in ('FSTAT_NONE','NONE','',None):
            self.assertFalse(terminal_status(status),status)

    def test_reset_on_gap_flag_or_lap_jump(self):
        for t,lap,green in ((30,24,True),(18,26,True),(18,23,True),(18,24,False),(12,24,True)):
            p=PitNews(); visit(p)
            self.assertFalse(observe(p,t,lap=lap,green=green))
            self.assertFalse(observe(p,t+3,lap=lap))
        p=PitNews(); visit(p); p.reset()
        self.assertFalse(observe(p,18))

    def test_second_visit_and_stint_reset(self):
        p=PitNews(); visit(p)
        observe(p,18,True)
        news=observe(p,21,True)
        self.assertEqual(news[0]['visits'],2)
        self.assertNotIn('stint',kinds(news))

    def test_secondary_transition_preempts_static_and_excludes_primary(self):
        c=car(); subject=dict(car(),slot=1,cls='GT3',name='Other')
        groups={'Hypercar':[c]}; secondary=SecondaryNews()
        initial=secondary.choose(dict(DEMO_SESSION,currentEventTime=0),groups,subject,{1},active,True,False)
        self.assertIsNotNone(initial)
        event=dict(kind='exit',subject=c,visits=1,at=3)
        result=secondary.choose(dict(DEMO_SESSION,currentEventTime=3),groups,subject,{1},active,True,False,pits=[event])
        self.assertEqual(result['title'],'REGRESO A PISTA')
        self.assertEqual(result['detail'],'VE actual: 65 %')
        self.assertIsNone(secondary.choose(dict(DEMO_SESSION,currentEventTime=6),groups,subject,{1,3},active,True,False,pits=[event]))

    def test_story_integration(self):
        d=StoryDirector(); titles=set()
        for t in range(0,100,3):
            extra=car(6<=t<18,24+max(0,(t-18)//12))
            extra.update(slotId=3,driverName=extra['name'],carClass=extra['cls'])
            result=build_story(dict(DEMO_SESSION,currentEventTime=t),[*DEMO_CARS,extra],d)
            if result['secondary']: titles.add(result['secondary']['title'])
        self.assertTrue({'ENTRADA EN BOXES','REGRESO A PISTA','STINT OBSERVADO','VISITAS A BOXES'}<=titles,titles)
        d.reset(); self.assertFalse(d.pits.tracks)


if __name__=='__main__': unittest.main()
