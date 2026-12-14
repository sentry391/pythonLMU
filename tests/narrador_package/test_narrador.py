import unittest
from narrador_lmu.narrador import build_story, DEMO_SESSION, DEMO_CARS, settings
class Tests(unittest.TestCase):
    def test_names_duplicate_dorsals(self):
        d=build_story(DEMO_SESSION,DEMO_CARS)
        self.assertIn('María García (P2)',d['story'])
        self.assertIn('Daniel Martín (P1)',d['story'])
        self.assertEqual(d['rank'],'P2')
    def test_categories(self):
        cars=[dict(DEMO_CARS[0],carClass='Hypercar'),DEMO_CARS[1]]
        self.assertNotIn('LUCHA',build_story(DEMO_SESSION,cars)['title'])
    def test_laps(self):
        self.assertNotIn('LUCHA',build_story(DEMO_SESSION,[DEMO_CARS[0],dict(DEMO_CARS[1],lapsCompleted=23)])['title'])
    def test_pit(self):
        self.assertNotIn('LUCHA',build_story(DEMO_SESSION,[DEMO_CARS[0],dict(DEMO_CARS[1],pitting=True)])['title'])
    def test_no_gap(self):
        self.assertNotIn('LUCHA',build_story(DEMO_SESSION,[DEMO_CARS[0],dict(DEMO_CARS[1],timeBehindNext=None)])['title'])
    def test_ve(self):
        self.assertEqual(build_story(DEMO_SESSION,[DEMO_CARS[0],dict(DEMO_CARS[1],veFraction=0)])['ve'],'0%')
        self.assertEqual(build_story(DEMO_SESSION,[DEMO_CARS[0],dict(DEMO_CARS[1],veFraction=None)])['ve'],'—')
    def test_settings(self):
        self.assertEqual(settings({'height':100,'transparency':-10})['height'],35)
        self.assertEqual(settings({'height':100,'transparency':-10})['transparency'],0)
if __name__=='__main__':unittest.main()
