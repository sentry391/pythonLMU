"""Sporting regressions from the Beta 9 review. No simulator or voice backend."""
import unittest
from unittest.mock import patch

from autopilot.autopilot_settings import AutopilotSettings
from autopilot.battle_tracker import BattleTracker
from autopilot.editorial_monitor import EditorialMonitor
from autopilot.overtake_predictor import OvertakePredictor
from models.race_car import RaceCar
from narrador_lmu.narrador import build_story, DEMO_SESSION, StoryDirector
from narrador_lmu.secondary_news import class_gap


def car(slot, position, gap, lap=10, cls='GT3'):
    return RaceCar(slot_id=slot, driver_name=f'Pilot {slot}', car_class_raw=cls,
                   position=position, laps_completed=lap, time_behind_leader=gap,
                   lap_distance=800, speed=160)


def row(c):
    return dict(slotId=c.slot_id, driverName=c.driver_name, carClass=c.car_class_raw,
                position=c.position, lapsCompleted=c.laps_completed,
                timeBehindLeader=c.time_behind_leader, lapsBehindLeader=c.laps_behind_leader,
                timeBehindNext=c.time_behind_next, lapsBehindNext=c.laps_behind_next,
                underYellow=c.under_yellow)


class DuelTests(unittest.TestCase):
    def setUp(self):
        self.tracker = BattleTracker()

    def update(self, a, b, gap=.4):
        self.tracker.update_battles([car(0, 1, 0, a), car(2, 2, gap, b)])
        return self.tracker.get_battle_for_car(0)

    def test_intervening_rival_releases_old_pair_immediately(self):
        self.update(10, 10, .6)
        self.tracker.update_battles([car(0,1,0), car(3,2,.1), car(2,3,.6)])
        self.assertEqual(self.tracker.get_battle_for_car(0).car2_id, 3)
        self.assertIsNone(self.tracker.get_battle_for_car(2))
        self.assertEqual(self.tracker.get_pack_size(0), 3)

    def test_interleaved_class_and_order_reversal_keep_identity(self):
        old = self.update(10, 10)
        self.tracker.update_battles([car(2,1,0), car(3,2,.1,cls='Hypercar'), car(0,3,.4)])
        self.assertIs(self.tracker.get_battle_for_car(0), old)
        self.assertIsNone(self.tracker.get_battle_for_car(3))

    def test_confirmed_laps_and_closing_reach_configured_threshold(self):
        for lap in range(10, 14):
            for _ in range(4):
                battle = self.update(lap, lap, .47)
                self.assertEqual(battle.laps_battling, lap-10)
        threshold = AutopilotSettings().cooldown_intensity_threshold
        self.assertLess(battle.intensity_score, threshold)
        for gap in (.14, .12, .10):
            battle = self.update(13, 13, gap)
        self.assertGreaterEqual(battle.intensity_score, threshold)
        self.assertEqual(self.update(13, 13, .7).laps_battling, 0)

    def test_split_crossing_is_silent_and_counted_only_once(self):
        with patch('autopilot.battle_tracker.monotonic', side_effect=[0,1,2,3,4,5,8,9]):
            self.update(10, 10)
            self.assertIsNone(self.update(11,10))
            self.assertIsNone(self.update(11,10))
            self.assertEqual(self.update(11,11).laps_battling, 1)
            self.assertIsNone(self.update(12,11))
            self.assertIsNone(self.update(12,11))
            self.assertIsNone(self.update(12,11))
            self.assertEqual(self.update(12,12).laps_battling, 0)

    def test_gaps_resets_pits_and_driver_changes_break_continuity(self):
        self.update(10,10)
        self.assertEqual(self.update(11,11).laps_battling, 1)
        self.assertEqual(self.update(15,15).laps_battling, 0)
        self.assertEqual(self.update(2,2).laps_battling, 0)
        self.update(3,3)
        b = car(2,2,.4,4)
        b.driver_name = 'Substitute'
        self.tracker.update_battles([car(0,1,0,4),b])
        self.assertEqual(self.tracker.get_battle_for_car(2).laps_battling, 0)
        b.pitting = True
        self.tracker.update_battles([car(0,1,0,4),b])
        self.assertFalse(self.tracker.get_all_active_battles())
        self.update(5,5)
        self.tracker.update_battles([])
        self.assertEqual(self.update(6,6).laps_battling, 0)

    def test_direct_time_without_leader_reference_is_shared_including_slot_zero(self):
        a,b = car(0,1,0), car(2,2,0)
        b.time_behind_next = .35
        self.tracker.update_battles([a,b])
        self.assertEqual(self.tracker.get_battle_for_car(0).average_gap, .35)
        self.assertEqual(class_gap(row(a), row(b)), .35)
        self.assertEqual(build_story(DEMO_SESSION, [row(a),row(b)], StoryDirector())['metric'], '0,35 s')
        self.assertEqual(list(EditorialMonitor._pairs({'GT3':[a,b]}).values()), [.35])
        predictor = OvertakePredictor()
        predictor.get_all_predictions([a,b])
        self.assertEqual(predictor._gap_history[2,0][-1].gap, .35)
        b.under_yellow = True
        predictor.get_all_predictions([a,b])
        self.assertFalse(predictor._gap_history)
        self.tracker.update_battles([a,b])
        self.assertIsNone(self.tracker.get_battle_for_car(0))
        self.assertNotIn('LUCHA', build_story(DEMO_SESSION,[row(a),row(b)],StoryDirector())['title'])

    def test_interleaved_category_requires_valid_common_reference(self):
        a,b=car(0,1,0),car(2,3,.9)
        b.time_behind_next=.08
        self.assertEqual(self.tracker._get_gap(a,b), .9)
        self.assertEqual(class_gap(row(a),row(b)), .9)
        for attr,value in [('laps_behind_leader',1),('laps_completed',9),
                           ('time_behind_leader',float('nan')),('time_behind_leader',0)]:
            other = car(2,3,.9)
            other.time_behind_next=.08
            setattr(other,attr,value)
            self.assertEqual(self.tracker._get_gap(a,other),0)
            self.assertIsNone(class_gap(row(a),row(other)))

    def test_invalid_direct_gap_and_lap_conflict(self):
        a,b=car(0,1,0),car(2,2,.6)
        b.time_behind_next=0
        self.assertEqual(class_gap(row(a),row(b)), .6)
        b.laps_behind_next=1
        self.assertIsNone(class_gap(row(a),row(b)))
        self.assertEqual(self.tracker._get_gap(a,b),0)


class FocusTests(unittest.TestCase):
    def story(self, focus, gap=1.1, at=0, director=None, first=.9):
        cars=[car(0,1,0,cls='Hypercar'),car(1,2,first,cls='Hypercar'),
              car(2,3,12),car(3,4,12+gap)]
        data=[dict(row(c),hasFocus=c.slot_id in focus) for c in cars]
        return build_story(dict(DEMO_SESSION,currentEventTime=5000+at), data,
                           director or StoryDirector())

    def test_both_rivals_qualify_and_ambiguous_focus_is_ignored(self):
        for slot in (2,3):
            self.assertEqual(self.story([slot])['category'],'GT3')
        for slots in ([],[2,3],[0]):
            self.assertEqual(self.story(slots)['category'],'Hypercar')
        self.assertEqual(self.story([2],first=.2)['category'],'Hypercar')

    def test_focus_does_not_interrupt_reading_or_block_rotation(self):
        d=StoryDirector()
        self.assertEqual(self.story([2],director=d)['category'],'GT3')
        for t in (3,6,9):
            self.assertEqual(self.story([0],at=t,director=d)['category'],'GT3')
        self.assertEqual(self.story([2],at=12,director=d)['category'],'Hypercar')

    def test_camera_does_not_demote_a_lead_battle_to_a_lower_position(self):
        for slot in (1, 2):
            cars = [car(0,1,0), car(1,2,.75), car(2,3,1.35)]
            data = [dict(row(c), focus=c.slot_id == slot) for c in cars]
            result = build_story(DEMO_SESSION, data, StoryDirector())
            self.assertEqual(result['title'], 'LUCHA POR EL LIDERATO')

    def test_confirmed_approach_outranks_focus(self):
        d=StoryDirector()
        for t,gap in [(0,1.8),(3,1.6),(6,1.4)]:
            event=self.story([2],gap=1.30 if t<6 else 1.15,at=t,director=d,first=gap)
        self.assertEqual(event['category'],'Hypercar')
        self.assertEqual(event['title'],'RECORTA DISTANCIAS')


class ShotProtectionTests(unittest.TestCase):
    def test_slot_zero_gets_the_same_minimum_shot(self):
        from datetime import datetime
        from types import SimpleNamespace
        from autopilot.driver_autopilot_core import DriverAutopilotCore
        pilot = SimpleNamespace(_last_focus_slot=0, _last_focus_change_time=datetime.now(),
                                _random_mode=False, _get_min_stay_time=lambda: 5,
                                _sporting_shot_minimum=lambda slot: 12)
        self.assertFalse(DriverAutopilotCore._should_change_car(pilot, 0, 3, 100, 40))

    def test_parallel_reads_do_not_count_the_same_lap_twice(self):
        from concurrent.futures import ThreadPoolExecutor
        tracker = BattleTracker()
        tracker.update_battles([car(0,1,0),car(1,2,.25)])
        def refresh(_):
            tracker.update_battles([car(0,1,0,11),car(1,2,.25,11)])
            return tracker.get_battle_for_car(0).laps_battling
        with ThreadPoolExecutor(max_workers=3) as executor:
            self.assertEqual(list(executor.map(refresh, range(60))), [1]*60)
