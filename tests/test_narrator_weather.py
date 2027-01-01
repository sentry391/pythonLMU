"""Simulated paired LMU frames. No simulator, network or audio devices."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from models.session_info import SessionInfo
from narrador_lmu import local_voice as lv
from narrador_lmu.narrador import StoryDirector, NarratorDiagnostics, build_story, mark_scope
from narrador_lmu.voice_editorial import VoiceEditorial
from narrador_lmu.weather_news import WeatherNews, rain_level, readings
from services.narrator_bridge import weather_fields


class WeatherTest(unittest.TestCase):
    def setUp(self):
        self.director = StoryDirector()
        self.identity = ('live', 5)
        self.director.begin_live(self.identity)
        self.queue = Mock()
        self.queue.quiet_seconds.return_value = 0
        self.queue.submit.return_value = True
        self.voice = VoiceEditorial(self.queue, clock=lambda:self.t)
        self.session = dict(session='PRACTICE1', trackName='Le_Mans', gamePhase=5, raining=0)
        self.cars = [dict(driverName=name, carClass='GT3', position=i+1, slotId=i,
                          lapsCompleted=5, pitting=False, inGarageStall=False, focus=i==1)
                     for i,name in enumerate(('Ana','Luis','Sara','Joan'))]

    def step(self, t, **fields):
        self.t = t
        self.session.update(currentEventTime=t, **fields)
        data = build_story(self.session, self.cars, self.director)
        mark_scope(data)
        self.voice.observe(self.identity, data)
        return data

    def warm(self, start=0, **fields):
        for t in range(start, start+15, 3):
            data = self.step(t, **fields)
        return data

    def test_confirm_intensity_and_distinguish_wet_surface_after_rain(self):
        self.warm()
        for i, (intensity, text) in enumerate(((.12, 'lloviznar'), (.4, 'intensifica'),
                                               (.8, 'fuerza'), (.2, 'afloja'), (0, 'dejado'))):
            now = 15 + i*45
            for t in range(now, now+12, 3):
                self.assertNotEqual(self.step(t, raining=intensity)['title'], 'CAMBIO METEOROLÓGICO')
            data = self.step(now+12, averagePathWetness=.54)
            self.assertEqual(data['scope'], 'general')
            self.assertEqual(data['name'], 'Le Mans')
            self.assertEqual(data['title'], 'CAMBIO METEOROLÓGICO')
            self.assertIn(text, data['story'])
            self.assertIn('54 por ciento', data['story'])
            self.assertNotIn('Luis', data['story'])
            self.assertEqual(self.queue.submit.call_args.kwargs['priority'], 75)
            for t in range(now+15, now+45, 3):
                self.step(t)
            self.assertEqual(self.queue.submit.call_count, i+1)

    def test_thresholds(self):
        self.assertEqual([rain_level(v) for v in (0, .049, .05, .299, .30, .699, .70, 1)],
                         [0,0,1,1,2,2,3,3])

    def test_missing_values_never_mean_dry_or_calm(self):
        self.assertFalse(readings(weather_fields(SessionInfo())))
        self.assertFalse(readings(dict(raining=True, windKmh=-1, ambientTemp=float('inf'),
                                       trackTemp='22', averagePathWetness=2)))
        sample = SessionInfo(narrator_conditions=dict(ambientTemp=0, trackTemp=14.5, raining=0,
                minPathWetness=.1, averagePathWetness=.45, maxPathWetness=.8), wind_speed={'velocity': 5})
        self.assertEqual(readings(weather_fields(sample)),dict(air=0, track=14.5, rain='Sin lluvia',
                          intensity=0, wetness=45, driest=10, wettest=80, wind=18))
        sample.narrator_conditions['minPathWetness']=.7
        self.assertNotIn('driest', readings(weather_fields(sample)))

    def test_no_news_from_fluctuations_or_breaks(self):
        self.warm()
        for t in range(15, 69, 3):
            self.step(t, raining=.4 if t%2 else 0)
        self.warm(70, raining=None)
        self.warm(85, raining=.8)
        self.warm(120, raining=0)
        self.warm(135, raining=1, session='RACE1')
        self.warm(150, raining=0, gamePhase=6)
        self.warm(165, raining=0, gamePhase=5)
        self.director.pause_live('live', replay=True)
        self.director.begin_live(self.identity)
        self.warm(180, raining=.5)
        self.queue.submit.assert_not_called()

    def test_frozen_time_never_confirms_rain(self):
        self.warm()
        for _ in range(20):
            self.step(15, raining=.85)
        self.queue.submit.assert_not_called()

    def test_trends_need_confirmation_and_expire_on_data_loss(self):
        tracker = WeatherNews()
        for now in range(0, 124, 3):
            self.session.update(currentEventTime=now, averagePathWetness=.48 if now<120 else .35,
                                trackTemp=25 if now<120 else 28)
            r = tracker.observe(self.session, True)
            if now <= 120:
                self.assertNotIn('wetnessTrend', r)
                self.assertNotIn('trackTrend', r)
        self.assertEqual(r['wetnessTrend'], 'down')
        self.assertEqual(r['trackTrend'], 'up')
        notes = [x[2] for x in tracker.reports(r)]
        self.assertIn('secando', notes[0])
        self.assertIn('sube', notes[1])
        self.session.update(currentEventTime=126, averagePathWetness=None, trackTemp=None)
        self.assertEqual(list(tracker.reports(tracker.observe(self.session,True))), [])

    def test_summary_after_silence_only_once_when_constant(self):
        self.warm(ambientTemp=21, trackTemp=33, windKmh=18)
        self.queue.quiet_seconds.return_value = 41
        for t in range(15, 735, 3):
            self.step(t)
        self.queue.submit.assert_called_once()
        self.assertIn('33 grados', self.queue.submit.call_args.args[1])
        self.assertIn('18 kilómetros por hora', self.queue.submit.call_args.args[1])

    def test_visual_pit_notice_for_other_top_three_does_not_take_over_voice(self):
        self.warm(120)
        self.cars[0]['pitting'] = True
        self.step(135)
        data = self.step(138)
        self.assertEqual(data['secondary']['title'], 'ENTRADA EN BOXES')
        self.assertEqual(data['secondary']['name'], 'Ana')
        self.assertEqual(data['name'], 'Luis')
        self.step(141)
        self.queue.submit.assert_not_called()

    def test_focused_top_three_pit_and_tyre_change_announced_once(self):
        self.cars[1]['tyreCompound']='Medium'
        self.warm(120)
        self.cars[1]['pitting'] = True
        self.step(135)
        self.step(138)
        self.queue.submit.assert_not_called()
        data = self.step(141)
        self.assertEqual(data['title'], 'ENTRADA EN BOXES')
        self.assertEqual(data['scope'], 'focus')
        self.assertEqual(self.queue.submit.call_args.kwargs['priority'],55)
        self.step(144)
        self.queue.submit.assert_called_once()
        self.cars[1].update(pitting=False, tyreCompound='Wet')
        self.step(147)
        self.step(150)
        data = self.step(153)
        self.assertEqual(data['title'], 'SALIDA DE BOXES')
        self.assertIn('neumáticos de lluvia', data['story'])
        self.assertEqual(self.queue.submit.call_count, 2)
        self.assertEqual(self.queue.submit.call_args.kwargs['priority'],45)

    def test_camera_cut_prevents_pit_headline(self):
        self.warm(120)
        self.cars[1]['pitting'] = True
        self.step(135)
        self.step(138)
        self.cars[1]['focus'], self.cars[0]['focus'] = False, True
        self.assertEqual(self.step(141)['name'],'Ana')
        self.queue.submit.assert_not_called()

    def test_weather_changes_logged_without_recording_every_decimal(self):
        with tempfile.TemporaryDirectory() as folder:
            log=NarratorDiagnostics(Path(folder)/'diagnostics.json')
            for n, wet in enumerate((.1, .101, .4)):
                log.observe(dict(title='Test',weather=dict(wetness=wet*100)), 1)
            self.assertEqual(len(log.rows),2)
            self.assertEqual(log.rows[-1]['weather']['wetness'],40)

    def test_optional_automatic_spanish_piper_respects_explicit_voices(self):
        rows = [dict(name='Piper: en_GB-alan-medium',culture='en-GB'),
                dict(name='Piper: es_ES-carlfm-x_low',culture='es-ES'),
                dict(name='Piper: '+lv.MODEL,culture='es-ES')]
        with patch.object(lv, 'neural_voices', return_value=rows):
            self.assertEqual(lv.local_voice('Piper: auto').model,lv.MODEL)
            self.assertIsInstance(lv.local_voice(''),lv.WindowsVoice)
            self.assertEqual(lv.local_voice(rows[1]['name']).model,'es_ES-carlfm-x_low')
            rows.pop()
            self.assertEqual(lv.local_voice('Piper: auto').model,'es_ES-carlfm-x_low')
            rows.pop()
            self.assertIsInstance(lv.local_voice('Piper: auto'),lv.WindowsVoice)
