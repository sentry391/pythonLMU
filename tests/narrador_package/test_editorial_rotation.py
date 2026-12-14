import unittest
from narrador_lmu.narrador import StoryDirector, build_story, DEMO_SESSION, DEMO_CARS
from narrador_lmu.secondary_news import SecondaryNews
from .test_pit_news import car, active


class EditorialRotationTests(unittest.TestCase):
    def setUp(self):
        self.news = SecondaryNews()
        self.subject = dict(car(), slot=1, cls='GT3', name='Primary')
        self.other = car()

    def choose(self, t, rows=None, excluded=None, events=(), title=''):
        rows = [self.other] if rows is None else rows
        groups = {}
        for c in rows:
            groups.setdefault(c['cls'], []).append(c)
        return self.news.choose(dict(DEMO_SESSION, currentEventTime=t), groups,
                                self.subject, {1} if excluded is None else excluded,
                                active, True, False, pits=events, primary_title=title)

    def test_pit_event_not_repeated_after_exclusion_new_visit_allowed(self):
        p = car(pit=True)
        first = dict(kind='entry', subject=p, at=3, visits=1)
        self.choose(0)
        self.assertEqual(self.choose(3, [p], events=[first])['title'], 'ENTRADA EN BOXES')
        self.assertIsNone(self.choose(6, [p], {1,3}, [first]))
        self.assertNotEqual(self.choose(9, [p], events=[first])['title'], 'ENTRADA EN BOXES')
        second = dict(first, at=12, visits=2)
        self.assertEqual(self.choose(12, [p], events=[second])['title'], 'ENTRADA EN BOXES')

    def test_excluded_unseen_event_can_still_be_reported(self):
        p = car(pit=True)
        event = dict(kind='entry', subject=p, at=3, visits=1)
        self.assertIsNone(self.choose(3, [p], {1,3}, [event]))
        self.assertEqual(self.choose(6, [p], events=[event])['title'], 'ENTRADA EN BOXES')

    def test_current_transition_protected_from_other_urgent_news(self):
        p = car(pit=True)
        q = dict(p, slot=4, name='Another', cls='LMP2')
        a = dict(kind='entry', subject=p, at=0, visits=1)
        b = dict(kind='entry', subject=q, at=3, visits=1)
        self.assertEqual(self.choose(0, [p,q], events=[a])['name'], p['name'])
        for t in (3,6,9):
            self.assertEqual(self.choose(t, [p,q], events=[a,b])['name'], p['name'])
        self.assertEqual(self.choose(12, [p,q], events=[a,b])['name'], q['name'])

    def test_secondary_prefers_other_theme_when_comparable(self):
        p = car(veFraction=.10)
        q = dict(car(), slot=4, name='Another', cls='LMP2', position=4)
        r = dict(q, slot=5, name='Rival', position=5, rank=2, lapsBehindNext=0, timeBehindNext=3.0)
        result = self.choose(0, [p,q,r], title='ESTRATEGIA ENERGÉTICA')
        self.assertEqual(result['title'], 'VENTAJA DE CATEGORÍA')

    def test_three_categories_rotate_primary_battles(self):
        d = StoryDirector()
        cars = []
        for i, cls in enumerate(('GT3','Hypercar','LMP2')):
            cars.extend([dict(DEMO_CARS[0],slotId=2*i+1,driverName=cls+' A',carClass=cls,position=2*i+1),
                         dict(DEMO_CARS[1],slotId=2*i+2,driverName=cls+' B',carClass=cls,position=2*i+2,timeBehindNext=.4+i*.1,focus=False)])
        displayed=[]
        for t in range(0,25,3):
            story=build_story(dict(DEMO_SESSION,currentEventTime=t),cars,d)
            if t%12==0:
                displayed.append(story['category'])
        self.assertEqual(len(set(displayed)),3,displayed)

    def test_primary_prefers_leader_battle_to_lower_position(self):
        d=StoryDirector()
        rows=[dict(DEMO_CARS[0],slotId=1,position=1),
              dict(DEMO_CARS[1],slotId=2,position=2,timeBehindNext=1.1),
              dict(DEMO_CARS[1],slotId=3,position=3,driverName='Third',timeBehindNext=.2,focus=False)]
        result=build_story(dict(DEMO_SESSION,currentEventTime=0),rows,d)
        self.assertEqual(result['title'],'LUCHA POR EL LIDERATO')

if __name__=='__main__': unittest.main()
