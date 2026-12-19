"""Race commentary and replay boundaries using synthetic, offline LMU frames."""
from threading import Event
import unittest
from unittest.mock import Mock, patch

from narrador_lmu import narrador
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION
from narrador_lmu.voice_editorial import VoiceEditorial
from narrador_lmu.voice_queue import VoiceQueue


LIVE = ('bridge', 1)


def session(t):
    return dict(DEMO_SESSION, currentEventTime=t, startEventTime=0)


def grid(order=(0, 1, 2), gap=.6, pits=()):
    names = ('Inés#42', 'María#718', 'Elena')
    return [dict(slotId=slot, driverName=names[slot], carClass='GT3', position=i+1,
                 lapsCompleted=10, lapsBehindNext=0, timeBehindNext=gap if i == 1 else 8,
                 vehicleName='Car '+str(slot), pitting=slot in pits, inGarageStall=False)
            for i, slot in enumerate(order)]


def duel(gaps=(.8, .7, .65), order=(0,1,2), lower=False):
    director = StoryDirector()
    for i, gap in enumerate(gaps):
        rows = grid(order, gap)
        if lower:
            rows[1]['timeBehindNext'], rows[2]['timeBehindNext'] = 8, gap
        item = build_story(session(3*i), rows, director)
    return item


class BattleVoiceTests(unittest.TestCase):
    def setUp(self):
        self.queue = Mock()
        self.queue.submit.return_value = True
        self.now = 0
        self.voice = VoiceEditorial(self.queue, clock=lambda: self.now)

    def test_wait_for_three_readings_and_strip_both_suffixes(self):
        for gaps in [(.5,), (.5,.5), (1.7,.6,.7)]:
            self.assertFalse(self.voice.observe(LIVE, duel(gaps)))
        item = duel()
        self.assertTrue(self.voice.observe(LIVE, item))
        self.assertEqual(self.queue.submit.call_args.args[1], 'María presiona a Inés por el liderato de GT3.')
        self.assertIn('#718', item['story'])
        self.assertEqual(self.queue.submit.call_count, 1)

    def test_approach_outside_battle_range(self):
        self.assertTrue(self.voice.observe(LIVE, duel((2.1,1.9,1.6))))
        self.assertIn('María recorta distancias con Inés', self.queue.submit.call_args.args[1])
        self.assertFalse(self.voice.observe(LIVE, duel((.8,.7,.6))))

    def test_frozen_board_and_yellow_are_silent(self):
        d = StoryDirector()
        for t in (0,0,0,3,3):
            self.assertFalse(self.voice.observe(LIVE, build_story(session(t), grid(), d)))
        item = build_story(dict(session(6), yellowFlagState='Yellow'), grid(), d)
        self.assertFalse(self.voice.observe(LIVE, item))
        self.queue.submit.assert_not_called()

    def test_no_repeat_on_order_reversal_or_short_replay(self):
        self.assertTrue(self.voice.observe(LIVE, duel()))
        self.now = 18
        self.assertFalse(self.voice.observe(LIVE, duel(order=(1,0,2))))
        self.voice.reset()
        self.voice.observe(('bridge', None), dict(status='replay', replay_kind='manual', story='Replay'))
        self.now = 40
        self.assertFalse(self.voice.observe(LIVE, duel()))
        self.assertTrue(self.voice.observe(('bridge', 2), duel()))

    def test_quiet_interval_between_pairs_and_lower_position(self):
        self.assertTrue(self.voice.observe(LIVE, duel()))
        self.now = 14
        self.assertFalse(self.voice.observe(LIVE, duel(lower=True)))
        self.now = 15
        self.assertTrue(self.voice.observe(LIVE, duel(lower=True)))
        self.assertIn('posición 2', self.queue.submit.call_args.args[1])
        self.now = 121
        self.assertTrue(self.voice.observe(LIVE, duel()))

    def test_continuous_duel_and_rejected_queue(self):
        self.queue.submit.side_effect = [False, True]
        self.assertFalse(self.voice.observe(LIVE, duel()))
        self.assertTrue(self.voice.observe(LIVE, duel()))
        for self.now in range(3, 240, 3):
            self.assertFalse(self.voice.observe(LIVE, duel()))
        self.assertEqual(self.queue.submit.call_count, 2)

    def test_override_uses_final_story_only(self):
        item = dict(duel(), title='INCIDENTE REGISTRADO', story='Accidente registrado.')
        self.assertTrue(self.voice.observe(LIVE, item))
        self.assertEqual(self.queue.submit.call_args.args[1], 'Accidente registrado.')
        self.assertEqual(self.queue.submit.call_args.kwargs['priority'], 100)

    def test_real_queue_interrupts_battle_for_position(self):
        started, release = Event(), Event()
        cancellations = []
        def speak(text, cancel):
            cancellations.append(cancel)
            started.set()
            release.wait(3)
        queue = VoiceQueue(Mock(speak=speak))
        try:
            voice = VoiceEditorial(queue)
            self.assertTrue(voice.observe(LIVE, duel()))
            self.assertTrue(started.wait(2))
            self.assertTrue(voice.observe(LIVE, dict(status='live', title='CAMBIO DE POSICIÓN',
                                                     story='Cambio de posición.')))
            self.assertTrue(cancellations[0].is_set())
        finally:
            release.set()
            self.assertTrue(queue.close())


class ReplayFactsTests(unittest.TestCase):
    def setUp(self):
        self.d = StoryDirector()
        self.d.begin_live(LIVE)
        for t in (0,3,6,9,12,15):
            rows = grid(pits=(2,) if t in (6,9) else ())
            build_story(session(t), rows, self.d)
        self.key = (2,'Elena','Car 2')
        self.pit_key = ('GT3', *self.key)
        self.assertEqual(self.d.pits.tracks[self.pit_key]['visits'], 1)

    def resume(self, identity=LIVE, at=36, rows=None, **changes):
        self.d.begin_live(identity)
        return build_story(dict(session(at), **changes), rows or grid((2,0,1)), self.d)

    def test_reconfirm_gain_without_inventing_pass_or_tenure(self):
        self.d.pause_live('bridge')
        self.d.pause_live('bridge', replay=True)
        self.d.pause_live('bridge', replay=True)
        self.d.pause_live('bridge')
        first = self.resume()
        state = self.d.memory.classes['GT3']
        self.assertTrue(self.d.resumed)
        self.assertIsNone(state['confirmed'])
        self.assertIsNone(state['leader_since'])
        self.assertIsNone(first['_duel'])
        second = self.resume(at=39)
        self.assertEqual(state['history'][self.key]['initial'], 3)
        self.assertEqual(state['history'][self.key]['best'], 1)
        self.assertEqual(state['lead_changes'], 0)
        self.assertEqual(state['leader_since'], 39)
        self.assertNotIn('CAMBIO', second['title'])
        self.assertEqual(len(state['history'][self.key]['samples']), 1)
        self.assertFalse(any(track['samples'] for track in self.d.pace.tracks.values()))

    def test_visits_survive_without_inferred_entry_exit_or_stint(self):
        self.d.pause_live('bridge', replay=True)
        for t in (36,39):
            self.resume(at=t, rows=grid(pits=(2,)))
        state=self.d.pits.tracks[self.pit_key]
        self.assertEqual(state['visits'], 1)
        self.assertIsNone(state['event'])
        self.assertIsNone(state['exit'])
        for t in (42,45):
            self.resume(at=t, rows=grid())
        self.assertEqual(state['event'], ('exit',45))

    def test_wait_without_replay_loses_facts(self):
        self.d.pause_live('bridge')
        self.resume()
        self.assertFalse(self.d.resumed)
        self.assertFalse(self.d.memory.classes['GT3']['history'])

    def test_new_generation_rejects_old_facts(self):
        self.d.pause_live('bridge', replay=True)
        self.resume(identity=('bridge', 2))
        self.assertFalse(self.d.resumed)
        self.assertEqual(self.d.pits.tracks[self.pit_key]['visits'], 0)

    def test_replaced_driver_and_regressed_lap(self):
        self.d.pause_live('bridge', replay=True)
        rows=grid()
        rows[1]['driverName']='Replacement'
        rows[2]['lapsCompleted']=9
        self.resume(rows=rows)
        self.assertFalse(self.d.memory.classes['GT3']['history'])
        self.assertEqual(self.d.pits.tracks[self.pit_key]['visits'], 0)

    def test_session_and_clock_guards(self):
        for args in (dict(at=14),dict(at=136),dict(trackName='Spa'),dict(startEventTime=1),
                     dict(gamePhase=4),dict(session='RACE2')):
            with self.subTest(args=args):
                self.d.pause_live('bridge', replay=True)
                self.resume(**args)
                self.assertFalse(self.d.resumed)
                self.setUp()

    def test_unconfirmed_transition_expires(self):
        with patch.object(narrador.time,'monotonic',side_effect=[0,13]):
            self.d.pause_live('bridge')
            self.d.pause_live('bridge', replay=True)
        self.resume()
        self.assertFalse(self.d.resumed)

    def test_poll_handles_waiting_frames_and_confirms_only_after_return(self):
        base=dict(schema='narrador.lmu.v1', instance='bridge')
        def live(t,order):
            return dict(base,status='live',session=session(t),standings=grid(order,gap=5),
                        generation=1,age_s=.1)
        wait=dict(base,status='not_live')
        replay=dict(base,status='replay',replay=dict(kind='manual',age_s=.2))
        frames=[live(0,(0,1,2)),live(3,(0,1,2)),wait,replay,wait,live(24,(2,0,1)),live(27,(2,0,1))]
        stop=Mock()
        stop.is_set.side_effect=lambda:not frames
        d=StoryDirector()
        with patch.object(narrador, 'StoryDirector',return_value=d), patch.object(narrador, 'STATE',{}),                 patch.object(narrador, 'STAMP',0):
            narrador.poll(False,stop,provider=lambda:frames.pop(0),diagnostics=Mock())
            self.assertNotIn('_duel',narrador.STATE)
        self.assertEqual(d.memory.classes['GT3']['history'][self.key]['initial'],3)
