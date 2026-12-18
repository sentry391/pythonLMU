"""Regression cases for recorded incidents, standings and practice coverage."""
import unittest
from unittest.mock import Mock

from incidents.models import GameState, ReplayState
from incidents.replay_manager import ReplayManager
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION, DEMO_CARS
from narrador_lmu.voice_editorial import VoiceEditorial
from services.lmu_client import LmuClient
from services.race_data_service import RaceDataService


class ManualHistoryTests(unittest.TestCase):
    def setUp(self):
        self.manager = ReplayManager()
        self.manager._diagnostics = Mock()
        self.manager.get_config().offset_seconds = 7
        self.manager.get_config().max_replay_depth = 3600
        self.manager.tick(0.1, GameState(game_time=16060))

    def test_expired_request_leaves_current_replay_alone(self):
        m = self.manager
        self.assertTrue(m.trigger_incident_replay(0, 15000))
        for at in (10394, 12466.99, 16061, float('nan'), 0):
            self.assertFalse(m.trigger_incident_replay(14, at))
            self.assertIn('fuera del historial', m.manual_request_status())
            self.assertEqual(m._current_event.driver_id, 0)
            self.assertEqual(m.get_state(), ReplayState.ENTERING_REPLAY)

    def test_lead_in_exactly_on_boundary_and_expired_repeat(self):
        m = self.manager
        self.assertTrue(m.trigger_incident_replay(0, 12467))
        m.get_config().max_replay_depth -= 1
        self.assertFalse(m.repeat_last_manual_replay())
        self.assertEqual(m.get_state(), ReplayState.ENTERING_REPLAY)

    def test_changed_history_cannot_redirect_seek(self):
        m = self.manager
        self.assertTrue(m.trigger_incident_replay(1, 12467))
        m._state = ReplayState.SEEKING
        m.get_config().max_replay_depth -= 1
        ctrl = Mock()
        m.set_controller(ctrl)
        m.tick(1.0, GameState(game_time=16060))
        ctrl.set_replay_time.assert_not_called()
        self.assertEqual(m.get_state(), ReplayState.RETURNING_TO_LIVE)

    def test_deferred_request_rechecks_history(self):
        m = self.manager
        m.set_target_validator(lambda event: 'target_data_unready')
        self.assertTrue(m.trigger_incident_replay(0, 10394, driver_name='A', target_generation=1))
        m.set_target_validator(lambda event: None)
        m._external_status = False
        self.assertFalse(m._retry_pending_manual())
        self.assertIsNone(m._pending_manual)
        self.assertIn('fuera del historial', m.manual_request_status())


class NarratorSessionTests(unittest.TestCase):
    def test_slot_zero_requires_explicit_id(self):
        car = dict(DEMO_CARS[0])
        del car['slotId']
        rows = [car, None] + [dict(car, slotId=v) for v in (None, False, -1, '0', 0.0)]
        rows.append(dict(car, slotID=0))
        with LmuClient() as client:
            client._http = Mock(return_value=Mock(status_code=200, json=lambda: rows))
            self.assertEqual([s.slot_id for s in client.get_standings()], [0])
            service = RaceDataService(client)
            service.get_car_by_slot = Mock(return_value=car)
            self.assertIsNone(service.get_focused_car())
            client._last_focused_slot_id = 0
            self.assertIs(service.get_focused_car(), car)
            service.get_car_by_slot.assert_called_once_with(0)
        self.assertEqual(build_story(DEMO_SESSION, rows)['name'], car['driverName'])
        with self.assertRaises(ValueError):
            build_story(DEMO_SESSION, rows[:-1])

    def test_rotate_after_covering_field_and_skip_inactive(self):
        director = StoryDirector()
        cars = [dict(slot=i, name=str(i), cls='GT3', rank=i+1) for i in range(3)]
        session = dict(DEMO_SESSION, session='PRACTICE1')
        def subject(at):
            session['currentEventTime'] = at
            return director.practice_subject(session, cars, cars[0], lambda car: car['slot'] < 2)['slot']
        self.assertEqual([subject(i) for i in range(0, 61, 6)], [0,0,1,1,1,1,0,0,0,0,1])
        cars[0]['bestLapTime'] = 95.0
        self.assertEqual([subject(66), subject(72)], [1,0])

    def test_cooldown_shared_across_waiting_but_not_incidents_or_sessions(self):
        q = Mock()
        q.submit.return_value = True
        now = 0
        voice = VoiceEditorial(q, clock=lambda: now)
        live = dict(status='live', title='Datos', story='Datos')
        def replay(kind):
            return voice.observe(('a', None), dict(status='replay', replay_kind=kind,
                                 name='Piloto', incident_event_time=42, story='Repetición'))
        voice.observe(('a', 1), live)
        self.assertTrue(replay('manual'))
        voice.reset()
        now = 89
        self.assertFalse(replay('external'))
        now = 90
        self.assertFalse(replay('external'))
        voice.reset()
        self.assertTrue(replay('external'))
        self.assertTrue(replay('incident'))
        voice.observe(('a', 2), live)
        self.assertTrue(replay('manual'))

    def test_rejected_submission_does_not_consume_interval(self):
        q = Mock()
        q.submit.side_effect = [False, True]
        voice = VoiceEditorial(q)
        data = dict(status='replay', replay_kind='manual', story='Repetición')
        self.assertFalse(voice.observe(('a', None), data))
        self.assertTrue(voice.observe(('a', None), data))

    def test_routine_laps_share_priority_below_class_best_and_incidents(self):
        q = Mock()
        voice = VoiceEditorial(q)
        def priority(title):
            voice.observe(('a', 1), dict(status='live', title=title, story='Vuelta'))
            return q.submit.call_args.kwargs['priority']
        first = priority('PRIMER TIEMPO REGISTRADO')
        self.assertEqual(first, priority('MEJOR VUELTA PERSONAL'))
        best = priority('MEJOR VUELTA DE CATEGORÍA')
        self.assertLess(first, best)
        self.assertLess(best, priority('INCIDENTE REGISTRADO'))
