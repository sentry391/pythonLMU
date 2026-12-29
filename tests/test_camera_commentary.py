"""Offline director and voice tests for a live bridge, including slot zero."""
import time
import unittest
from unittest.mock import Mock

from narrador_lmu.narrador import StoryDirector, build_story, mark_scope
from narrador_lmu.voice_editorial import VoiceEditorial
from narrador_lmu.voice_queue import VoiceQueue


LIVE = ('test-camera', 1)


def board(focus, gap=3):
    return [dict(slotId=i, driverName=name, carClass=cls, position=i+1,
                 lapsCompleted=8, lapsBehindNext=0, timeBehindNext=delta,
                 pitting=False, inGarageStall=False, hasFocus=i == focus)
            for i, (name, cls, delta) in enumerate((
                ('Ana', 'Hypercar', 0), ('Iván', 'Hypercar', .25),
                ('Eva', 'GT3', 10), ('Luis', 'GT3', gap)))]


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.director = StoryDirector()
        self.director.begin_live(LIVE)
        self.now = 0
        self.engine = Mock(spec=['speak'])
        self.queue = VoiceQueue(self.engine, clock=lambda: self.now)
        self.addCleanup(self.queue.close)
        self.voice = VoiceEditorial(self.queue, clock=lambda: self.now)

    def frame(self, t, rows, **kw):
        self.now = t
        session = dict(session='RACE1', trackName='Spa', currentEventTime=t, gamePhase=5)
        session.update(kw)
        data = build_story(session, rows, self.director)
        mark_scope(data)
        return data

    def wait_done(self, count):
        deadline = time.monotonic() + 2
        while self.queue.snapshot()['counts']['completed'] < count:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.002)

    def test_cut_releases_old_pair_and_preserves_leader_identity(self):
        self.assertEqual(self.frame(0, board(0, .9))['name'], 'Ana')
        for t in (3, 6, 9):
            data = self.frame(t, board(2, .9))
            self.assertEqual((data['name'], data['rank'], data['scope']), ('Eva', 'P1', 'focus'))
        self.assertTrue(self.voice.observe(LIVE, data))
        self.wait_done(1)
        self.assertIn('Luis presiona a Eva', self.engine.speak.call_args.args[0])
        self.assertEqual(self.frame(12, board(3))['name'], 'Luis')

    def test_no_remote_duel_and_no_mandatory_filler(self):
        for t in range(0, 301, 3):
            data = self.frame(t, board(3, 12))
            self.assertEqual(data['name'], 'Luis')
            self.assertFalse(self.voice.observe(LIVE, data))
        self.engine.speak.assert_not_called()

    def test_new_context_once_after_a_real_pause(self):
        for t in range(0, 301, 3):
            sent = self.voice.observe(LIVE, self.frame(t, board(3, 3.5)))
            self.assertEqual(sent, t == 45)
            if sent:
                self.wait_done(1)
        self.assertIn('Eva', self.engine.speak.call_args.args[0])
        self.assertIn('Luis', self.engine.speak.call_args.args[0])
        self.assertIn('500 milisegundos', self.engine.speak.call_args.args[0])

    def test_cut_and_freeze_do_not_start_context(self):
        for t in range(0, 45, 3):
            self.voice.observe(LIVE, self.frame(t, board(2)))
        for t in (45,45):
            self.assertFalse(self.voice.observe(LIVE, self.frame(t, board(3))))
        self.assertTrue(self.voice.observe(LIVE, self.frame(48, board(3))))
        self.wait_done(1)
        for t in range(51, 93, 3):
            self.assertFalse(self.voice.observe(LIVE, self.frame(t, board(2))))
        # A change of car should not make a string of gap announcements.
        self.assertFalse(self.voice.observe(LIVE, self.frame(93, board(2))))

    def test_intervals_are_spaced_and_wording_rotates_across_cars(self):
        for t in range(0, 196, 3):
            rows = board(3 if t <= 45 else 1, 3.5)
            rows[1]['timeBehindNext'] = 2.5
            sent = self.voice.observe(LIVE, self.frame(t, rows))
            self.assertEqual(sent, t in (45, 195))
            if sent:
                self.wait_done(1 if t == 45 else 2)
        self.assertIn('Luis rueda', self.engine.speak.call_args_list[0].args[0])
        self.assertIn('referencia para Iván', self.engine.speak.call_args_list[1].args[0])

    def test_ambiguous_focus_yellow_and_finish_do_not_generate_notes(self):
        rows = board(3)
        rows[0]['focus'] = True
        self.assertIsNone(self.frame(0, rows)['focus_slot'])
        self.assertFalse(self.frame(3, board(3), yellowFlagState=1)['_notes'])
        self.assertFalse(self.frame(6, board(3), gamePhase=8)['_notes'])

    def test_off_camera_incident_preempts_context_and_is_identified(self):
        data = self.frame(0, board(3))
        data.update(title='INCIDENTE REGISTRADO', name='Ana', _subject_slot=0,
                    incident_id='incident', incident_event_time=0, story='Accidente de Ana.')
        mark_scope(data)
        self.assertEqual(data['scope'], 'elsewhere')
        self.assertFalse(data['_notes'])
        self.assertTrue(self.voice.observe(LIVE, data))
        self.wait_done(1)
        self.assertIn('En otro punto del circuito. Accidente de Ana.', self.engine.speak.call_args.args[0])

    def test_three_distinct_swaps_are_not_merged_as_duplicates(self):
        for t in range(0, 30, 3):
            rows = board(0)
            if 3 <= t < 12 or t >= 21:
                rows[0]['position'], rows[1]['position'] = 2, 1
            data = self.frame(t, rows)
            sent = self.voice.observe(LIVE, data)
            self.assertEqual(sent, t in (6,15,24))
            if sent:
                self.wait_done({6:1,15:2,24:3}[t])


    def test_confirmed_focus_beats_last_command_and_conflict_is_neutral(self):
        from services.race_data_service import RaceDataService
        from types import SimpleNamespace as Record
        service = RaceDataService(Record(last_focused_slot_id=1))
        service.enable_transition_guard()
        service._running = True
        service._readiness.ready = lambda now: True
        service._latest_standings = [
            Record(slot_id=i, is_focused=False, has_focus=i == 0,
                   disconnected=False, suspended=False) for i in (0, 1)]
        service._latest_cars = [Record(slot_id=i) for i in (0, 1)]
        self.assertEqual(service.get_focused_car().slot_id, 0)
        service._latest_standings[1].is_focused = True
        self.assertIsNone(service.get_focused_car())
        service._latest_standings[0].has_focus = False
        self.assertEqual(service.get_focused_car().slot_id, 1)
        service._readiness.ready = lambda now: False
        self.assertIsNone(service.get_focused_car())

    def test_unrelated_pit_and_disconnect_do_not_override_the_shot(self):
        from narrador_lmu.risan_news import RisanNews
        news = RisanNews()
        for t in (0, 63, 66):
            rows = board(3)
            rows[0].update(pitting=t >= 63, disconnected=t == 66)
            data = self.frame(t, rows)
            session = dict(session='RACE1', trackName='Spa', currentEventTime=t, gamePhase=5)
            self.assertEqual(news.apply(data, session, rows)['name'], 'Luis')

    def test_pace_requires_three_confirmed_laps_and_no_repeat(self):
        for t in range(0, 301, 3):
            rows = board(3, 10)
            for i, car in enumerate(rows):
                car.update(lapsCompleted=10+t//60, lastLapTime=60.6 if i == 2 else 60.0)
            sent = self.voice.observe(LIVE, self.frame(t, rows))
            self.assertEqual(sent, t == 243)
            if sent:
                self.wait_done(1)
        spoken = self.engine.speak.call_args.args[0]
        self.assertIn('Luis ha rodado más rápido que Eva', spoken)
        self.assertIn('600 milisegundos', spoken)
