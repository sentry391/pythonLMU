import unittest
from narrador_lmu.sporting_memory import SportingMemory
from .test_sporting_memory import observe, board

class RaceSummaryTests(unittest.TestCase):
    def test_confirmed_changes_and_best_gain(self):
        m=SportingMemory()
        for t in range(0,37,3):
            order=(3,4,5) if t<12 else (5,3,4)
            observe(m,t,order)
        facts=m.summaries(board(order),lambda c:True)
        self.assertEqual({f['kind']:f['value'] for f in facts},{'lead_changes':1,'top_gain':2})
        self.assertTrue(all(f['subject']['slot']==5 for f in facts))
        observe(m,39,(3,5,4))
        self.assertEqual(m.summaries(board((3,5,4)),lambda c:True),[])

    def test_lead_tenure_and_reset(self):
        m=SportingMemory()
        for t in range(0,67,3): observe(m,t)
        facts=m.summaries(board(),lambda c:True)
        self.assertEqual([(f['kind'],f['value']) for f in facts],[('lead_tenure',63)])
        self.assertFalse(m.summaries(board(),lambda c:False))
        observe(m,69,green=False)
        self.assertFalse(m.summaries(board(),lambda c:True))

    def test_roster_change_and_unconfirmed_spike(self):
        m=SportingMemory()
        for t in range(0,40,3): observe(m,t,(5,3,4) if t==12 else (3,4,5))
        self.assertFalse(m.summaries(board(),lambda c:True))
        observe(m,42,(5,3)); observe(m,45,(5,3))
        self.assertFalse(m.summaries(board((5,3)),lambda c:True))

if __name__=='__main__': unittest.main()
