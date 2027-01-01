"""Simulate the three-second narrator poll and feed the real editorial adapter."""
import unittest
from unittest.mock import Mock

from narrador_lmu.narrador import StoryDirector, build_story, mark_scope
from narrador_lmu.voice_editorial import VoiceEditorial
from narrador_lmu.session_commentary import neutralisation
from services.narrator_bridge import make_narrator_provider
from models.session_info import SessionInfo
from models.driver_standing import DriverStanding


class CommentaryTest(unittest.TestCase):
    def setUp(self):
        self.identity = ('live', 1)
        self.director = StoryDirector()
        self.director.begin_live(self.identity)
        self.queue = Mock()
        self.queue.submit.return_value = True
        self.queue.quiet_seconds.return_value = 120
        self.now = 0
        self.voice = VoiceEditorial(self.queue, clock=lambda: self.now)
        self.session = dict(session='PRACTICE1', trackName='Spa', gamePhase=5)
        self.cars = [dict(slotId=i, driverName=name, carClass='LMP2_ELMS', position=i+1,
            lapsCompleted=8, bestLapTime=90+i*.25, pitting=False, inGarageStall=False,
            timeBehindNext=10, lapsBehindNext=0, focus=i==1)
            for i, name in enumerate(('Ana', 'Luis#718', 'Sara'))]

    def frame(self, t):
        self.now = t
        data = build_story(dict(self.session, currentEventTime=t), self.cars, self.director)
        mark_scope(data)
        return data

    def send(self, t):
        if self.voice.observe(self.identity, self.frame(t)):
            return self.queue.submit.call_args.args[1]
        return ''

    def test_timed_modes_wait_for_silence_then_use_real_class_benchmark_once(self):
        for mode in ('PRACTICE1', 'QUALIFY', 'WARMUP'):
            with self.subTest(mode=mode):
                self.setUp()
                self.session['session'] = mode
                self.queue.quiet_seconds.return_value = 25
                self.assertFalse(self.send(0))
                self.assertFalse(self.send(3))
                self.queue.quiet_seconds.return_value = 26
                line = self.send(6)
                self.assertIn('Luis', line)
                self.assertIn('Ana', line)
                self.assertIn('250 milisegundos', line)
                self.assertNotIn('#718', line)
                for t in range(9, 69, 3):
                    self.assertFalse(self.send(t))

    def test_camera_cut_frozen_clock_and_new_session(self):
        self.assertFalse(self.send(0))
        self.cars[1]['focus'], self.cars[0]['focus'] = False, True
        self.assertFalse(self.send(3))
        self.assertFalse(self.send(3))
        # A repeated timestamp breaks the sequence of fresh observations.
        self.assertFalse(self.send(6))
        self.assertIn('Ana', self.send(9))
        self.identity = ('live', 2)
        self.director.begin_live(self.identity)
        self.assertFalse(self.send(12))
        self.assertIn('Ana', self.send(15))

    def test_no_benchmark_from_an_incomplete_board_or_yellow(self):
        self.cars[0].pop('bestLapTime')
        for t in (0, 3, 6):
            self.assertFalse(self.send(t))
        self.session.update(gamePhase=6, yellowFlagState='FCY')
        self.assertFalse(self.send(9))
        self.assertIn('amarilla', self.send(12))
        self.assertFalse(self.send(15))
        self.assertEqual(neutralisation(dict(gamePhase=6)), 'yellow')
        self.assertEqual(neutralisation(dict(gamePhase=6, yellowFlagState='Safety Car')), 'safety')

    def test_estimate_is_conditional_and_expires_at_the_line(self):
        self.cars[1].update(timeIntoLap=81, estimatedLapTime=89.7, currentSectorTime1=25)
        self.assertFalse(self.send(0))
        self.assertIn('estima', self.send(3))
        self.cars[1].update(timeIntoLap=0, lapsCompleted=9, currentSectorTime1=0)
        self.assertNotIn('attempt', [n.kind for n in self.frame(6)['_commentary']])

    def test_new_incident_cannot_inherit_a_pilot_note(self):
        self.send(0)
        data = self.frame(3)
        data.update(title='INCIDENTE REGISTRADO', name='Sara', _subject_slot=2,
                    incident_id='abc', incident_event_time=3, story='Accidente de Sara.')
        mark_scope(data)
        self.assertFalse(data['_commentary'])
        self.voice.observe(self.identity, data)
        self.assertNotIn('Luis', self.queue.submit.call_args.args[1])

    def test_remote_phrases_rotate_only_when_submitted(self):
        data = dict(status='live', title='INCIDENTE REGISTRADO', name='Sara', scope='elsewhere',
                    incident_id='abc', incident_event_time=3, story='Accidente de Sara.')
        self.queue.submit.side_effect = [False, True, True]
        lines = []
        for t in (3, 3, 20):
            self.voice.observe(self.identity, dict(data, incident_event_time=t))
            lines.append(self.queue.submit.call_args.args[1])
        self.assertEqual(lines[0], lines[1])
        self.assertNotEqual(lines[1], lines[2])
        self.assertIn('Sara', lines[2])

    def test_replay_resume_only_for_matching_session_after_stable_shot(self):
        self.send(0)
        self.voice.observe(('live', None), dict(status='replay', replay_kind='manual', story='Replay'))
        self.assertFalse(self.send(3))
        self.assertIn('Volvemos al directo con Luis', self.send(6))
        self.voice.observe(('live', None), dict(status='replay', replay_kind='manual', story='Replay'))
        self.identity = ('live', 3)
        self.director.begin_live(self.identity)
        self.assertFalse(self.send(9))
        self.assertNotIn('directo', self.send(12))

    def test_pit_entry_exit_and_post_stop_compound(self):
        self.session['session'] = 'RACE'
        self.cars[1].update(tyreCompound='Medium')
        self.queue.quiet_seconds.return_value = 12
        self.send(0)
        self.send(3)
        self.cars[1]['pitting'] = True
        self.assertFalse(self.send(6))
        self.assertFalse(self.send(9))
        self.assertIn('entra en boxes', self.send(12))
        self.cars[1].update(pitting=False, tyreCompound='Soft')
        self.send(15)
        self.send(18)
        self.assertIn('blandos', self.send(21))

    def test_real_weather_changes_only_and_missing_conditions_are_unknown(self):
        self.queue.quiet_seconds.return_value = 12
        self.session['raining'] = 0
        for t in range(0, 15, 3):
            self.assertFalse(self.send(t))
        self.session['raining'] = .3
        for t in range(15, 27, 3):
            self.assertFalse(self.send(t))
        self.assertIn('llover', self.send(27))
        del self.session['raining']
        self.assertFalse(self.send(30))
        self.assertFalse(self.send(33))

    def test_finish_needs_classified_winner(self):
        self.session.update(session='RACE', gamePhase=8)
        self.assertFalse(self.send(0))
        self.assertFalse(self.send(3))
        for c in self.cars:
            c['finishStatus'] = 'FSTAT_FINISHED'
        self.assertFalse(self.send(6))
        line = self.send(9)
        self.assertIn('Victoria de Ana', line)
        self.assertIn('podio', line)
        self.assertIn('Luis y Sara', line)
        self.assertFalse(self.send(12))

    def test_cached_fields_and_zero_rain(self):
        source = Mock()
        session = SessionInfo(track_name='Spa', session='RACE', game_phase=5, current_event_time=40,
                              narrator_conditions=dict(raining=0, averagePathWetness=float('nan')))
        car = DriverStanding(position=1, driver_name='Ana', car_number='24', total_pit_stops=3,
                             last_pit_stop_time=25.33, current_sector_time_1=22.3)
        source.get_narrator_snapshot.return_value = (1, .2, session, [car])
        source.control_generation.return_value = 1
        frame = make_narrator_provider(source, lambda:True)()
        self.assertEqual(frame['session']['raining'], 0)
        self.assertNotIn('averagePathWetness', frame['session'])
        self.assertEqual(frame['standings'][0]['totalPitStops'], 3)
        self.assertEqual(frame['standings'][0]['carNumber'], '24')
        source.get_narrator_snapshot.assert_called_once()

    def test_position_change_penalty_and_fuel_are_separate_facts(self):
        self.cars[1].update(penalties=0, fuelFraction=.64, carNumber='82')
        self.frame(0)
        self.cars[1]['penalties'] = 1
        self.frame(3)
        notes = {n.kind:n.lines[0] for n in self.frame(6)['_commentary']}
        self.assertIn('penalización', notes['penalty'])
        self.assertIn('64 por ciento', notes['fuel'])
        self.assertIn('número 82', notes['profile'])
        self.cars[1].update(fuelFraction=0, underYellow=True)
        self.assertFalse(self.frame(9)['_commentary'])

    def test_changed_finish_order_needs_two_matching_samples(self):
        self.session.update(session='RACE', gamePhase=8)
        for c in self.cars:
            c['finishStatus'] = 'FSTAT_FINISHED'
        self.assertFalse(self.send(0))
        self.cars[0]['position'], self.cars[1]['position'] = 2, 1
        self.assertFalse(self.send(3))
        self.assertIn('Victoria de Luis', self.send(6))

    def test_three_observed_laps_and_sector(self):
        self.cars[1].update(currentSectorTime1=25, bestSectorTime1=25.2)
        self.assertFalse(self.send(0))
        self.assertIn('primer sector', self.send(3))
        for t in range(6, 367, 3):
            self.cars[1].update(lapsCompleted=8+t//90, lastLapTime=91-.1*(t//90))
            notes = {n.kind:n.lines[0] for n in self.frame(t)['_commentary']}
            if t < 363:
                self.assertNotIn('average', notes)
        self.assertIn('Luis', notes['average'])
        self.assertIn('200 ms', notes['steady'])

    def test_multiclass_traffic_across_finish_line(self):
        self.session.update(session='RACE', trackLength=5000)
        self.cars[1]['lapDistance'] = 4990
        self.cars[0].update(carClass='Hypercar', lapDistance=30)
        notes = {n.kind:n.lines[0] for n in self.frame(0)['_commentary']}
        self.assertIn('Ana', notes['traffic'])
        self.cars[0]['pitting'] = True
        self.assertNotIn('traffic', [n.kind for n in self.frame(3)['_commentary']])
