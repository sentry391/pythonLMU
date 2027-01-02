"""Simulated paired boards with real editorial selection and no audio devices."""
from unittest import TestCase
from unittest.mock import Mock, patch

from narrador_lmu.narrador import StoryDirector, build_replay_story, build_story, mark_scope
from narrador_lmu.voice_editorial import VoiceEditorial


class TyreBroadcast(TestCase):
    def setUp(self):
        self.director = StoryDirector()
        self.key = ('feed', 7)
        self.now = 0
        self.queue = Mock()
        self.queue.submit.return_value = True
        self.queue.quiet_seconds.return_value = 40
        self.voice = VoiceEditorial(self.queue, clock=lambda:self.now)
        self.session = dict(session='PRACTICE1', trackName='Spa', startEventTime=0,
                            gamePhase=5, raining=.6, averagePathWetness=.55)
        self.cars = [dict(driverName=name, carClass='GT3', position=i+1, slotId=i,
                          carNumber=str(50+i), frontCompound='Medium', rearCompound='Medium',
                          lapsCompleted=5, pitting=False, inGarageStall=False, focus=i==1)
                     for i,name in enumerate(('Ana','Luis','Sara'))]

    def step(self, t, replay=False):
        self.now = t
        if replay:
            self.director.pause_live(self.key[0], replay=True)
            data = build_replay_story(dict(kind='manual', age_s=0))
            self.voice.observe((self.key[0],None), data)
        else:
            self.director.begin_live(self.key)
            self.session.update(currentEventTime=t)
            data = build_story(self.session,self.cars,self.director)
            mark_scope(data)
            self.voice.observe(self.key,data)
        return data

    def lines(self, topic='tyre_strategy'):
        return [c.args[1] for c in self.queue.submit.call_args_list if topic in c.args[0]]

    def run_replay(self):
        for t in range(0,261,3):
            self.step(t, replay=t>=240)
        self.assertEqual(len(self.lines()),1)

    def test_return_needs_new_readings_but_not_new_advice(self):
        self.run_replay()
        for t in range(261,276,3):
            self.assertNotIn('tyres',self.step(t)['weather'])
        for t in range(276,450,3):
            self.assertEqual(len(self.step(t)['weather']['tyres']),3)
        self.assertEqual(len(self.lines()),1)

    def test_race_replay_does_not_repeat_drying_advice(self):
        self.session.update(session='RACE1',raining=0,averagePathWetness=.01)
        for car in self.cars:
            car.update(frontCompound='Wet',rearCompound='Wet')
        self.run_replay()
        for t in range(261,450,3):
            self.step(t)
        self.assertEqual(len(self.lines()),1)

    def test_real_change_allows_new_advice(self):
        self.run_replay()
        self.session.update(raining=0,averagePathWetness=0)
        for t in range(261,300,3):
            self.step(t)
        self.session.update(raining=.6,averagePathWetness=.6)
        for t in range(300,375,3):
            self.step(t)
        self.assertEqual(len(self.lines()),2)

    def test_new_generation_is_independent(self):
        self.run_replay()
        self.key = ('feed', 8)
        for t in range(261,330,3):
            self.step(t)
        self.assertEqual(len(self.lines()),2)

    def test_new_drivers_after_replay_can_receive_advice(self):
        self.run_replay()
        for c in self.cars:
            c['driverName'] += ' Nuevo'
        for t in range(261,330,3):
            self.step(t)
        self.assertEqual(len(self.lines()),2)

    def test_no_driver_advice_on_a_camera_cut(self):
        for t in range(0,54,3):
            for i,c in enumerate(self.cars):
                c['focus'] = i == (t//3)%3
            self.step(t)
        self.assertFalse(self.lines())
        for t in range(54,75,3):
            self.step(t)
        self.assertEqual(len(self.lines()),1)
        self.assertIn('Sara',self.lines()[0])

    def test_expired_checkpoint_rechecks_advice(self):
        with patch('narrador_lmu.narrador.time.monotonic', side_effect=lambda:self.now):
            self.run_replay()
            for t in range(261,375,3):
                self.step(t,replay=True)
            for t in range(375,430,3):
                self.step(t)
        self.assertEqual(len(self.lines()),2)

    def test_first_switch_enriches_existing_exit_in_both_languages(self):
        from narrador_lmu.idioma import localize
        self.session.update(raining=.15, averagePathWetness=.22)
        for t in range(60,102,3):
            self.cars[1]['pitting'] = 72 <= t < 93
            if t >= 78:
                self.cars[1].update(frontCompound='Wet',rearCompound='Wet')
            data = self.step(t)
        self.assertEqual(data['title'],'SALIDA DE BOXES')
        self.assertIn('primer cambio a neumáticos de lluvia', data['story'])
        self.assertIn('first switch to wet tyres', localize(data,'en')['story'])
        self.assertEqual(len([c for c in self.queue.submit.call_args_list
                              if 'primer cambio' in c.args[1]]),1)
        self.cars[1]['focus'],self.cars[0]['focus'] = False,True
        for t in range(102,144,3):
            self.cars[0]['pitting'] = 108 <= t < 135
            if t>=135:
                self.cars[0].update(frontCompound='Wet', rearCompound='Wet')
            data=self.step(t)
        self.assertEqual(data['title'],'SALIDA DE BOXES')
        self.assertNotIn('primer cambio',data['story'])

    def test_simultaneous_switch_does_not_invent_an_order(self):
        for t in range(60,102,3):
            for car in self.cars:
                car['pitting'] = 72 <= t < 93
                if t>=93:
                    car.update(frontCompound='Wet',rearCompound='Wet')
            data = self.step(t)
        self.assertEqual(data['title'],'SALIDA DE BOXES')
        self.assertNotIn('primer cambio',data['story'])

    def compare_laps(self, interrupt=None):
        self.session.update(raining=.15,averagePathWetness=.18)
        self.cars[1].update(frontCompound='Wet',rearCompound='Wet')
        self.cars[2]['carClass']='Hypercar'
        self.queue.quiet_seconds.return_value = 27
        for t in range(0,304,3):
            for i,c in enumerate(self.cars):
                c.update(lapsCompleted=t//90,lastLapTime=[91.2,90,94][i])
            if interrupt:
                interrupt(t,self.cars)
            self.step(t)
        return self.lines('tyre_pace')

    def test_confirmed_comparison_names_both_drivers(self):
        lines = self.compare_laps()
        self.assertEqual(len(lines),1)
        for phrase in ('Luis','Ana','lluvia','seco','un segundo y 200 milisegundos','más rápido'):
            self.assertIn(phrase,lines[0])
        self.assertNotIn('Sara',lines[0])

    def test_no_comparison_after_pit(self):
        self.assertFalse(self.compare_laps(lambda t,c:c[0].update(pitting=120<=t<156)))

    def test_no_comparison_through_telemetry_gap(self):
        def partial(t,cars):
            cars[0]['frontCompound'] = '' if 150<=t<168 else 'Soft'
        self.assertFalse(self.compare_laps(partial))

    def test_no_comparison_if_order_of_times_reverses(self):
        def swap(t,cars):
            if t>=270:
                cars[0]['lastLapTime']=89
        self.assertFalse(self.compare_laps(swap))

    def test_no_comparison_between_classes(self):
        self.cars[0]['carClass']='Hypercar'
        self.assertFalse(self.compare_laps())

    def test_no_comparison_on_repeated_camera_cuts(self):
        def cuts(t,cars):
            for i,c in enumerate(cars):
                c['focus'] = (t//3)%2 == i
        self.assertFalse(self.compare_laps(cuts))

    def test_second_split_and_single_announcement_per_lap(self):
        self.queue.quiet_seconds.return_value = 15
        self.cars[1].update(bestLapTime=90, timeIntoLap=72, currentSectorTime1=25,
                            currentSectorTime2=60, lastSectorTime2=60.35)
        for t in range(0,21,3):
            self.step(t)
        self.assertEqual(len(self.lines('sector')),1)
        self.assertIn('segundo sector',self.lines('sector')[0])
        self.assertIn('350 milisegundos',self.lines('sector')[0])

    def test_no_sector_call_for_stale_second_split(self):
        self.cars[1].update(bestLapTime=90, timeIntoLap=31, currentSectorTime1=25,
                            currentSectorTime2=60, lastSectorTime2=60.35)
        for t in range(0,21,3):
            self.step(t)
        self.assertFalse(self.lines('sector'))

    def test_approach_needs_pace_and_closing_interval(self):
        from narrador_lmu.camera_notes import camera_notes
        group = [dict(c,rank=i+1,name=c['driverName'],cls='GT3',slot=i)
                 for i,c in enumerate(self.cars)]
        a,b = group[:2]
        pace = dict(kind='pace',subject=b,rival=a,value=.55)
        gain = dict(kind='closing',subject=b,rival=a,value=.8,gap=2.1,seconds=15)
        def messages(events):
            return list(camera_notes(b,group,lambda c:True,{},events,[],[]))[0][1][0]
        self.assertNotIn('podría',messages([pace]))
        self.assertIn('podría',messages([pace,gain]))
        self.assertNotIn('podría',messages([pace,dict(gain,gap=3.0)]))

    def test_drying_context_has_start_and_end(self):
        self.session.update(raining=0,averagePathWetness=.54)
        for t in range(0,40,3):
            if t >= 30:
                self.session.update(averagePathWetness=.42)
            data = self.step(t)
        note = next(n for n in data['_commentary'] if n.kind=='wet')
        self.assertIn('del 54 al 42 por ciento',note.lines[0])
