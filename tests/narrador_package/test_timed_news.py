import unittest
from narrador_lmu.narrador import build_story, StoryDirector, DEMO_SESSION, DEMO_CARS, timed_voice_variant
from narrador_lmu.timed_news import fmt_lap


def board(best=231.2, lap=24, rank=2, **changes):
    a,b = [dict(c) for c in DEMO_CARS]
    a.update(bestLapTime=230.1,lastLapTime=230.1,position=2 if rank==1 else 1)
    b.update(bestLapTime=best,lastLapTime=best,lapsCompleted=lap,position=rank)
    b.update(changes)
    return [a,b]


def read(d,t,cars=None,**session):
    return build_story(dict(DEMO_SESSION,**{'session':'QUALIFY1','currentEventTime':t,**session}),board() if cars is None else cars,d)


class TimedTests(unittest.TestCase):
    def test_existing_best_not_news(self):
        d=StoryDirector()
        for t in (10,13,16):
            self.assertEqual(read(d,t)['title'],'TIEMPOS DE SESIÓN')

    def test_session_comparison_does_not_repeat_header(self):
        result=read(StoryDirector(),10)
        self.assertEqual(result['title'],'TIEMPOS DE SESIÓN')
        self.assertIn('1,10 s',result['story'])
        self.assertNotIn(result['metric'],result['story'])
        self.assertNotIn('ocupa la P',result['story'])
        self.assertTrue(result['story'].startswith(('Está a ', 'Supera el mejor tiempo de ')))

    def test_personal_confirmed_and_expiry(self):
        d=StoryDirector();read(d,10)
        self.assertEqual(read(d,13,board(230.5,25))['title'],'TIEMPOS DE SESIÓN')
        news=read(d,16,board(230.5,25))
        self.assertEqual(news['title'],'MEJOR VUELTA PERSONAL')
        self.assertIn('María García',news['story'])
        self.assertIn('0,70 s',news['story'])
        self.assertEqual(news['metric'],'3:50,500')
        self.assertEqual(read(d,25,board(230.5,25))['title'],'MEJOR VUELTA PERSONAL')
        self.assertEqual(read(d,28,board(230.5,25))['title'],'TIEMPOS DE SESIÓN')

    def test_personal_best_spoken_uses_unrounded_gain_and_clear_sequence(self):
        d=StoryDirector()
        read(d,10,board(231.2,24))
        read(d,13,board(230.957,25))
        result=read(d,16,board(230.957,25))
        self.assertEqual(result['title'],'MEJOR VUELTA PERSONAL')
        self.assertIn('0,24 s',result['story'])
        self.assertIn('3:50,957.', result['voice_story'])
        self.assertIn('243 ms.', result['voice_story'])
        self.assertLess(result['voice_story'].index('3:50,957'), result['voice_story'].index('243 ms.'))
        self.assertNotIn('del mejor tiempo de su categoría', result['voice_story'])
        self.assertIn('del mejor tiempo de su categoría', result['story'])

    def test_class_best(self):
        d=StoryDirector();read(d,10);read(d,13,board(229.9,25,1))
        news=read(d,16,board(229.9,25,1))
        self.assertEqual(news['title'],'MEJOR VUELTA DE CATEGORÍA')
        self.assertEqual(news['rank'],'P1')
        self.assertIn('GT3',news['story'])

    def test_first_lap(self):
        d=StoryDirector();read(d,10,board(0,0));read(d,13,board(231.2,1))
        result=read(d,16,board(231.2,1))
        self.assertEqual(result['title'],'PRIMER TIEMPO REGISTRADO')
        self.assertIn(result['metric'],result['voice_story'])
        self.assertNotIn('del mejor tiempo de su categoría',result['voice_story'])

    def test_invalid_or_unconfirmed_time(self):
        for changed in (board(230.5,24),board(230.5,26),board(230.5,25,lastLapTime=231.1),board(230.5,25,pitting=True),board(230.5,25,underYellow=True),board(230.5,25,driverName='Otro')):
            d=StoryDirector();read(d,10);read(d,13,changed)
            self.assertEqual(read(d,16,changed)['title'],'TIEMPOS DE SESIÓN')

    def test_frozen_clock(self):
        d=StoryDirector();read(d,10);read(d,13,board(230.5,25))
        self.assertEqual(read(d,13,board(230.5,25))['title'],'TIEMPOS DE SESIÓN')

    def test_reset_after_discontinuity(self):
        for t,session in ((40,{}),(5,{}),(16,{'trackName':'Otro'}),(16,{'yellowFlagState':'FCY'}),(16,{'session':'PRACTICE1'})):
            d=StoryDirector();read(d,10);read(d,13,board(230.5,25))
            self.assertEqual(read(d,t,board(230.5,25),**session)['title'],'TIEMPOS DE SESIÓN')

    def test_invalid_rival_time_no_record(self):
        d=StoryDirector();read(d,10);cars=board(229.9,25,1);cars[0]['bestLapTime']=None
        read(d,13,cars)
        self.assertEqual(read(d,16,cars)['title'],'MEJOR VUELTA PERSONAL')

    def test_class_best_not_across_categories(self):
        d=StoryDirector();old=board();old[0]['carClass']='Hypercar'
        read(d,10,old)
        new=board(230.5,25);new[0]['carClass']='Hypercar'
        read(d,13,new)
        self.assertEqual(read(d,16,new)['title'],'MEJOR VUELTA DE CATEGORÍA')

    def test_grid_gain_not_race(self):
        def three(changed):
            cars=board(230.5 if changed else 232,25 if changed else 24,2 if changed else 3)
            cars.append(dict(DEMO_CARS[0],slotId=8,driverName='Ana Ruiz',position=3 if changed else 2,bestLapTime=231,lastLapTime=231))
            return cars
        for mode,expected in [('QUALIFY1','MEJORA EN CLASIFICACIÓN'),('PRACTICE1','MEJOR VUELTA PERSONAL')]:
            d=StoryDirector();read(d,10,three(False),session=mode);read(d,13,three(True),session=mode)
            result=read(d,16,three(True),session=mode)
            self.assertEqual(result['title'],expected)
            if mode.startswith('QUAL'): self.assertIn('P3 a P2',result['story'])

    def test_personal_best_includes_verified_category_gap(self):
        d=StoryDirector()
        read(d,10)
        read(d,13,board(230.5,25))
        result=read(d,16,board(230.5,25))
        self.assertIn('0,40 s del mejor tiempo de su categoría', result['story'])

    def test_unknown_category_time_suppresses_gap(self):
        d=StoryDirector()
        initial=board()
        initial.append(dict(DEMO_CARS[0],slotId=8,driverName='Otro',position=3,bestLapTime=None))
        read(d,10,initial)
        updated=board(230.5,25)
        updated.append(dict(initial[-1]))
        read(d,13,updated)
        result=read(d,16,updated)
        self.assertEqual(result['title'],'MEJOR VUELTA PERSONAL')
        self.assertNotIn('del mejor tiempo de su categoría',result['story'])

    def test_consecutive_personal_improvements(self):
        d=StoryDirector()
        read(d,10,board(232,24))
        read(d,13,board(231.5,25))
        read(d,16,board(231.5,25))
        read(d,19,board(231,26))
        result=read(d,22,board(231,26))
        self.assertIn('Encadena 2 vueltas de mejora personal',result['story'])
        self.assertIn('ganancia total de 1,00 s',result['story'])

    def test_nonconsecutive_improvements_do_not_form_streak(self):
        d=StoryDirector()
        read(d,10,board(232,24))
        read(d,13,board(231.5,25))
        read(d,16,board(231.5,25))
        read(d,19,board(231.5,26,lastLapTime=232))
        read(d,22,board(231,27))
        result=read(d,25,board(231,27))
        self.assertEqual(result['title'],'MEJOR VUELTA PERSONAL')
        self.assertNotIn('Encadena',result['story'])

    def test_class_record_includes_verified_margin(self):
        d=StoryDirector()
        read(d,10)
        read(d,13,board(229.9,25,1))
        result=read(d,16,board(229.9,25,1))
        self.assertEqual(result['title'],'MEJOR VUELTA DE CATEGORÍA')
        self.assertIn('segundo mejor tiempo de la categoría por 0,20 s',result['story'])
        self.assertIn('Ventaja de 0,20 s sobre el segundo.',result['voice_story'])

    def test_single_timed_driver_has_no_runner_up_margin(self):
        d=StoryDirector()
        old=board()
        old[0]['carClass']='Hypercar'
        read(d,10,old)
        new=board(230.5,25)
        new[0]['carClass']='Hypercar'
        read(d,13,new)
        result=read(d,16,new)
        self.assertEqual(result['title'],'MEJOR VUELTA DE CATEGORÍA')
        self.assertNotIn('segundo mejor tiempo',result['story'])

    def test_simultaneous_improvements_are_shown_in_sequence(self):
        d=StoryDirector()
        initial=board()
        updated=board(230.5,25)
        updated[0].update(bestLapTime=229.9,lastLapTime=229.9,
                          lapsCompleted=initial[0]['lapsCompleted']+1)
        read(d,10,initial)
        read(d,13,updated)
        first=read(d,16,updated)
        self.assertEqual(first['title'],'MEJOR VUELTA DE CATEGORÍA')
        for t in (19,22,25):
            read(d,t,updated)
        second=read(d,28,updated)
        self.assertEqual(second['title'],'MEJOR VUELTA PERSONAL')
        self.assertEqual(second['name'],'María García')

    def test_waiting_news_is_discarded_when_no_longer_valid(self):
        d=StoryDirector()
        initial=board()
        updated=board(230.5,25)
        updated[0].update(bestLapTime=229.9,lastLapTime=229.9,
                          lapsCompleted=initial[0]['lapsCompleted']+1)
        read(d,10,initial)
        read(d,13,updated)
        self.assertEqual(read(d,16,updated)['title'],'MEJOR VUELTA DE CATEGORÍA')
        later=[dict(c) for c in updated]
        later[1].update(lapsCompleted=26,lastLapTime=231.5)
        for t in (19,22,25,28):
            result=read(d,t,later)
        self.assertEqual(result['title'],'TIEMPOS DE SESIÓN')

    def test_interrupted_timed_news_can_resume(self):
        d=StoryDirector()
        read(d,10)
        read(d,13,board(230.5,25))
        self.assertEqual(read(d,16,board(230.5,25))['title'],'MEJOR VUELTA PERSONAL')
        d.timed.defer_hidden_story()
        self.assertIsNone(d.timed.current)
        self.assertEqual(read(d,19,board(230.5,25))['title'],'MEJOR VUELTA PERSONAL')

    def test_repeated_interruptions_do_not_extend_original_expiry(self):
        d=StoryDirector()
        read(d,10)
        read(d,13,board(230.5,25))
        for t in range(16,47,3):
            self.assertEqual(read(d,t,board(230.5,25))['title'],'MEJOR VUELTA PERSONAL')
            d.timed.defer_hidden_story()
        self.assertEqual(read(d,49,board(230.5,25))['title'],'TIEMPOS DE SESIÓN')

    def test_interrupted_story_cannot_resume_after_new_lap(self):
        d=StoryDirector()
        read(d,10)
        read(d,13,board(230.5,25))
        read(d,16,board(230.5,25))
        d.timed.defer_hidden_story()
        self.assertEqual(read(d,19,board(230.5,26,lastLapTime=231))['title'],'TIEMPOS DE SESIÓN')

    def test_rounding(self):
        self.assertEqual(fmt_lap(119.9999),'2:00,000')

if __name__=='__main__':unittest.main()


class TimedVoiceVariantsTests(unittest.TestCase):
    def test_variants_are_stable_and_preserve_exact_facts(self):
        forms = set()
        for millis in range(100, 160):
            name, category, metric = 'Piloto', 'LMP2_ELMS', f'1:38,{millis}'
            text = timed_voice_variant('personal', name, category, metric, 243)
            self.assertEqual(text, timed_voice_variant('personal', name, category, metric, 243))
            for fact in (name, category, metric, '243 ms'):
                self.assertIn(fact, text)
            forms.add(text.replace(metric, 'LAP'))
        self.assertEqual(len(forms), 3)

    def test_first_and_class_record_retain_lap_and_category(self):
        for kind in ('first', 'class_best'):
            text = timed_voice_variant(kind, 'Piloto', 'GT3', '1:45,123')
            for fact in ('Piloto', 'GT3', '1:45,123'):
                self.assertIn(fact, text)
