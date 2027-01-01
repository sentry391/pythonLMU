"""Simulated changing conditions, forecast availability and strategy on air."""
import threading
import unittest
from unittest.mock import Mock, patch

from narrador_lmu import narrador

from narrador_lmu.narrador import StoryDirector, build_story, mark_scope
from narrador_lmu.strategy_weather import next_rain, tyre_family
from narrador_lmu.voice_editorial import VoiceEditorial
from types import SimpleNamespace
from services.race_extras import RainWatch, EnergyTable
from services.weather_forecast import ForecastFeed, probabilities, session_group


def forecast(value=70):
    return {'PRACTICE': {'NODE_25': {'WNV_RAIN_CHANCE': {'currentValue': value}}}}


class ForecastTests(unittest.TestCase):
    def test_nodes_and_clock(self):
        for name, group in [('PRACTICE1', 'PRACTICE'), ('TESTDAY','PRACTICE'),
                            ('QUALIFY2','QUALIFY'), ('HYPERPOLE','QUALIFY'), ('RACE1','RACE')]:
            self.assertEqual(session_group(name), group)
        self.assertIsNone(probabilities(forecast(), 'RACE'))
        for value in (True, float('nan'), 105, -1, '75', None):
            self.assertIsNone(probabilities(forecast(value), 'PRACTICE'))
        values = probabilities(forecast(), 'PRACTICE')
        self.assertEqual(values, (None, 70, None, None, None))
        session = dict(rainChances=values, currentEventTime=305, startEventTime=5)
        self.assertIsNone(next_rain(session))
        sample = dict(point=25, minutes=10, chance=70)
        self.assertEqual(next_rain(dict(session, endEventTime=3605)), sample)
        self.assertEqual(next_rain(dict(session, maxTime=3600, remaining=3300)), sample)
        self.assertIsNone(next_rain(dict(session, endEventTime=3605, currentEventTime=905)))
        self.assertEqual(next_rain(dict(session, endEventTime=3605, rainChances=(85,49,60,90,100))),
                         dict(point=50,minutes=25,chance=60))

    def test_cache_failures_replay_and_reset(self):
        clock = Mock(return_value=100)
        frame = dict(status='live', generation=1, session=dict(session='PRACTICE1',
                     currentEventTime=30, gamePhase=5, trackName='Spa'))
        fetch = Mock(side_effect=[forecast(), TimeoutError(), forecast(), forecast(90)])
        feed = ForecastFeed(lambda:frame, 'local', fetch, clock)
        self.assertIs(feed(), frame)
        feed.worker.join(2)
        self.assertEqual(feed()['session']['rainChances'][1],70)
        self.assertNotIn('rainChances',frame['session'])
        frame['status']='replay'
        clock.return_value=200
        self.assertIs(feed(),frame)
        self.assertEqual(fetch.call_count,1)
        frame['status']='live'
        self.assertIs(feed(),frame)
        feed.worker.join(2)
        self.assertIs(feed(),frame)
        frame['generation']=2
        feed()
        feed.worker.join(2)
        self.assertEqual(feed()['session']['rainChances'][1],70)
        frame['session']['currentEventTime']=1
        self.assertIs(feed(),frame)
        feed.worker.join(2)
        self.assertEqual(feed()['session']['rainChances'][1],90)

    def test_delayed_response_of_previous_session_ignored(self):
        gate = threading.Event()
        frame = dict(status='live', generation=1, session=dict(session='PRACTICE1',
                     currentEventTime=30, gamePhase=5, trackName='Spa'))
        def slow(url):
            gate.wait(2)
            return forecast()
        feed = ForecastFeed(lambda:frame,'local',slow)
        feed()
        frame['session']['session']='RACE1'
        self.assertIs(feed(),frame)
        gate.set()
        feed.worker.join(2)
        self.assertIsNone(feed.values)


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.director = StoryDirector()
        self.key = ('live', 5)
        self.director.begin_live(self.key)
        self.queue = Mock()
        self.queue.quiet_seconds.return_value = 18
        self.queue.submit.return_value = True
        self.voice = VoiceEditorial(self.queue, clock=lambda:self.t)
        self.session = dict(session='PRACTICE1', trackName='Spa', gamePhase=5,
                          startEventTime=0, endEventTime=3600, raining=0, averagePathWetness=0)
        self.cars = [dict(driverName=name, carClass='GT3', position=i+1, slotId=i,
                          carNumber=str(50+i), frontCompound='Medium', rearCompound='Medium',
                          lapsCompleted=5, pitting=False, inGarageStall=False, focus=i==1)
                     for i,name in enumerate(('Ana','Luis','Sara'))]

    def step(self, t, **fields):
        self.t = t
        self.session.update(currentEventTime=t, **fields)
        data = build_story(self.session, self.cars, self.director)
        mark_scope(data)
        self.voice.observe(self.key,data)
        return data.get('weather',{})

    def lines(self, topic):
        return [call.args[1] for call in self.queue.submit.call_args_list if topic in call.args[0]]

    def stint(self, pace=100, ve=.685):
        self.session.update(session='RACE1',endEventTime=2640)
        for t in range(0,366,3):
            self.cars[1].update(lapsCompleted=t//100,veFraction=ve-t*.001,
                                lastLapTime=pace if t>=300 else 100)
            report = self.step(t,rainChances=(0,70,0,0,0) if t>=360 else None)
        return report

    def test_forecast_includes_nearby_energy_stop_in_one_message(self):
        report = self.stint()
        self.assertEqual(report['tyres'][0]['energyLaps'],3)
        lines = self.lines('rain_outlook')
        self.assertEqual(len(lines),1)
        self.assertIn('70 por ciento',lines[0])
        self.assertIn('Al número 51 de Luis le quedan unas 3 vueltas',lines[0])
        self.assertIn('podría aprovechar',lines[0])
        self.assertNotIn('Ana',lines[0])
        self.cars[1]['pitting'] = True
        report = self.step(366)
        self.assertFalse(any('energyLaps' in row for row in report['tyres']))
        self.assertEqual(len(self.lines('rain_outlook')),1)

    def test_do_not_suggest_waiting_beyond_available_energy(self):
        self.assertNotIn('energyLaps',self.stint(ve=.63)['tyres'][0])
        self.assertNotIn('aprovechar',self.lines('rain_outlook')[0])

    def test_uneven_laps_suppress_energy_advice(self):
        self.assertNotIn('energyLaps',self.stint(pace=150)['tyres'][0])
        self.assertNotIn('aprovechar',self.lines('rain_outlook')[0])

    def test_no_risan_rain_across_replay_or_missing_data(self):
        watch = RainWatch()
        s = SimpleNamespace(raining=0,average_path_wetness=0,narrator_conditions={'raining':0})
        watch.update(s,0)
        s.narrator_conditions['raining'] = .5
        watch.update(s,3)
        watch.update(None,6)
        watch.update(s,21)
        view = watch.snapshot(s,21)
        self.assertIsNone(view['alert'])
        self.assertIsNone(view['wetness'])
        s.narrator_conditions.clear()
        watch.update(s,24)
        self.assertIsNone(watch.snapshot(s,24))

    def test_no_overlay_energy_carryover_after_pit_or_missing_car(self):
        table = EnergyTable()
        car = SimpleNamespace(slot_id=1,driver_name='Ana',ve_available=True,pitting=False)
        for lap in range(4):
            car.laps_completed, car.ve_fraction = lap,.6-lap*.1
            table.update([car])
        self.assertEqual(table.rows([car])[0]['laps_left'],3)
        car.pitting = True
        table.update([car])
        self.assertIsNone(table.rows([car])[0]['laps_left'])
        table.update([])
        self.assertFalse(table.rows([car]))

    def test_live_poll_keeps_focus_and_speaks_one_stop(self):
        # Exercise the actual publication loop, including any post-processing
        # between build_story and mark_scope that unit tests of either can miss.
        frames = []
        for t in range(0,195,3):
            rows = [dict(c,pitting=(i==0 and 72<=t<99) or (i==1 and 126<=t<162))
                    for i,c in enumerate(self.cars)]
            frames.append(dict(schema='narrador.lmu.v1',status='live',generation=5,
                          instance='live',age_s=0,standings=rows,
                          session=dict(self.session,session='RACE1',currentEventTime=t)))
        stop, diagnostics, live = Mock(), Mock(), Mock()
        stop.is_set.side_effect = lambda: not frames
        live.preferences.return_value.language = 'es'
        self.queue.quiet_seconds.return_value = 0
        def observe(key, data):
            self.t = data['_sample']
            self.assertEqual(data['name'],'Luis')
            self.voice.observe(key,data)
        live.observe.side_effect = observe
        with patch.object(narrador,'STATE',{}), patch.object(narrador,'STAMP',0), patch.object(narrador,'PAUSED',False):
            narrador.poll(False,stop,provider=lambda:frames.pop(0),diagnostics=diagnostics,live_voice=live)
        self.assertEqual(live.observe.call_count,65)
        spoken = [c.args[1] for c in self.queue.submit.call_args_list]
        self.assertEqual(len(spoken),2,spoken)
        self.assertIn('entra en boxes',spoken[0])
        self.assertIn('vuelve a pista',spoken[1])

    def test_prediction_not_a_stop_order(self):
        self.session.update(rainChances=(0,70,0,0,0))
        self.assertEqual(self.step(300)['forecast']['minutes'],10)
        for t in range(303,387,3):
            report = self.step(t)
        self.assertEqual(report['tyres'][0]['kind'],'watch')
        lines = self.lines('rain_outlook')
        self.assertEqual(len(lines),1)
        self.assertIn('70 por ciento',lines[0])
        self.assertIn('10 minutos',lines[0])
        self.assertIn('51 de Luis',lines[0])
        self.assertNotIn('boxes',lines[0])
        self.assertNotIn('forecast',self.step(387,raining=.1))
        self.assertNotIn('tyres',self.step(390,raining=0,rainChances=None))

    def test_forecast_does_not_repeat_each_minute(self):
        self.session.update(rainChances=(0,70,0,0,0))
        for t in range(0,903,3):
            report = self.step(t)
        lines = self.lines('rain_outlook')
        self.assertEqual(len(lines),2)
        self.assertIn('15 minutos',lines[0])
        self.assertIn('5 minutos',lines[1])
        self.assertNotIn('forecast',report)
        self.assertNotIn('tyres',report)

    def test_after_rain_and_return_from_replay(self):
        self.session.update(raining=0,averagePathWetness=.56)
        for t in range(0,21,3):
            report = self.step(t)
        self.assertEqual(report['tyres'][0]['kind'],'slicks')
        self.director.pause_live(self.key[0], replay=True)
        self.director.begin_live(self.key)
        self.assertNotIn('tyres',self.step(24))
        for t in range(27,54,3):
            self.assertNotIn('tyres',self.step(t, averagePathWetness=.45))

    def test_real_wetness_confirmation_focus_and_stop(self):
        self.session.update(raining=.45, averagePathWetness=.38)
        self.cars[2].update(pitting=True)
        for t in range(0,15,3):
            self.assertNotIn('tyres',self.step(t))
        self.assertEqual([x['name'] for x in self.step(15)['tyres']],['Luis','Ana'])
        self.step(18)
        lines = self.lines('tyre_strategy')
        self.assertEqual(len(lines),1)
        self.assertIn('Luis',lines[0])
        self.assertNotIn('Ana',lines[0])
        self.assertIn('Podría',lines[0])
        self.cars[1].update(pitState='ENTERING')
        self.cars[0].update(frontCompound='Wet',rearCompound='Wet')
        self.assertNotIn('tyres',self.step(21))

    def test_camera_changes_do_not_repeat_the_same_strategy(self):
        for t in range(0,600,3):
            for i,c in enumerate(self.cars):
                c['focus'] = (t//30)%3 == i
            self.step(t,raining=.4,averagePathWetness=.5)
        self.assertEqual(len(self.lines('tyre_strategy')),1)

    def test_unknowns_and_intermittent_samples(self):
        for front, rear, actual in (('Soft', 'Wet','Soft'), ('Hard', '', 'Hard'),
                                    ('Intermediate','Intermediate',''), ('Wet','Wet','Hard')):
            self.assertIsNone(tyre_family(dict(frontCompound=front,rearCompound=rear,tyreCompound=actual)))
        self.assertEqual(tyre_family(dict(tyreCompound='Wets')), 'wet')
        for t in range(0,36,3):
            self.assertNotIn('tyres',self.step(t, raining=.7,averagePathWetness=None))
        for t in (40,44,55,60,65,66):
            self.assertNotIn('tyres',self.step(t, averagePathWetness=.6))
        self.assertNotIn('tyres',self.step(70,gamePhase=6))
        self.assertNotIn('tyres',self.step(72,gamePhase=5))

    def test_drying_and_only_explicit_requirement(self):
        self.cars[1].update(frontCompound='Wet',rearCompound='Wet')
        for t in range(0,45,3):
            self.assertNotIn('tyres',self.step(t))
        self.assertEqual(self.step(45)['tyres'][0]['kind'],'wets')
        report = self.step(48, rainChances=(0,80,0,0,0))
        self.assertNotIn('tyres',report)
        self.cars[1].update(forcedPitStop=True)
        self.step(51)
        self.assertEqual(self.step(54)['tyres'][0]['kind'],'forced')
        self.step(57)
        line = self.lines('required_stop')[0]
        self.assertIn('obligatoria',line)
        self.assertNotIn('lluvia',line)
        self.cars[1].update(pitting=True)
        self.assertFalse(any(c['kind']=='forced' for c in self.step(60).get('tyres',())))


if __name__ == '__main__':
    unittest.main()
