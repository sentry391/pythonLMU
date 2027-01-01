"""One physical collision, one replay, both cars in the live and replay stories."""
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from incidents.incident_detector import IncidentDetector
from incidents.incident_fusion import add_incident, editorial_candidate
from incidents.models import DriverInfo, DriverStatus, GameState, Incident, IncidentType, ReplayState, Vector3
from incidents.multi_car import MultiCarDetector
from incidents.native_contacts import NativeContact
from incidents.participants import native_pair
from incidents.replay_manager import ReplayIncidentEvent, ReplayManager
from incidents.replay_target import capture_incident_target
from services.narrator_bridge import narrator_incidents
from narrador_lmu.bridge import decode_snapshot
from narrador_lmu.incident_news import IncidentNews
from narrador_lmu.narrador import build_incident_story, build_replay_story, mark_scope
from narrador_lmu.voice_editorial import VoiceEditorial


def accident(slot, t, x):
    return Incident(driver_id=slot, type=IncidentType.ACCIDENT, game_time=t,
                    world_pos=Vector3(x, 0, 0), modifiers=[IncidentType.IMPACT],
                    replay_priority=slot)


def entry(slot, name, model, number):
    return SimpleNamespace(slot_id=slot, driver_name=name, vehicle_name=model,
                           display_car_number=number, disconnected=False, suspended=False)


class CollisionTest(unittest.TestCase):
    def setUp(self):
        self.rows = [entry(0, "Inés#120", "Porsche 911 #92", "92"),
                     entry(80, "Juan", "Ferrari 296", "51")]
        self.cache = SimpleNamespace(get_narrator_snapshot=lambda: (4, 0, None, self.rows))

    def test_delayed_second_impact_one_replay_both_names_even_after_slot_reuse(self):
        detector = MultiCarDetector()
        self.assertEqual(detector.update([accident(0, 10, 300)], 10), [])
        self.assertEqual(detector.update([], 10.6), [])
        self.assertEqual(detector.update([accident(80, 10.9, 305)], 10.9), [])
        event, = detector.update([], 11.6)
        capture_incident_target(self.cache, event)
        manager = ReplayManager()
        manager.queue_incident(ReplayIncidentEvent.from_incident(event, event.driver_name))
        extra = accident(event.involved_drivers[0], 11, 306)
        capture_incident_target(self.cache, extra)
        manager.queue_incident(ReplayIncidentEvent.from_incident(extra, extra.driver_name))
        chosen, = manager.get_queue()
        cars = [dict(slotId=r.slot_id, driverName=r.driver_name, carClass="GT3") for r in self.rows]
        identity, session, cars = decode_snapshot(dict(schema="narrador.lmu.v1", status="live",
            age_s=0, generation=4, instance="a", standings=cars, session=dict(currentEventTime=12),
            incidents=narrator_incidents([event], 4, 12)))
        row, subject = IncidentNews().choose(identity, session, cars)
        partner = next(c for c in cars if c is not subject)
        live = build_incident_story(dict(status="live", focus_slot=partner['slotId'],
            focus=partner['driverName']), row, subject)
        mark_scope(live)
        self.assertEqual(live["scope"], "focus")
        self.rows[0].driver_name = "Replacement"
        manager._state = ReplayState.PLAYING
        manager._current_event = chosen
        manager._last_status = True
        manager._last_status_observed = time.monotonic()
        replay = build_replay_story(manager.narrator_replay_snapshot())
        self.assertIn("Inés", replay['replay_driver'])
        self.assertIn("Juan", replay['replay_driver'])
        queue = Mock()
        adapter = VoiceEditorial(queue)
        for key, story in [(identity, live), (("a", None), replay)]:
            adapter.observe(key, story)
            speech = queue.submit.call_args.args[1]
            self.assertIn("Porsche 911 número 92 de Inés", speech)
            self.assertIn("Ferrari 296 número 51 de Juan", speech)
            for excluded in ("Replacement", "#120", "otro punto"):
                self.assertNotIn(excluded, speech)

    def test_native_pair_before_between_or_after_both_physical_reports(self):
        for order in ("NAB", "ANB", "ABN", "BAN"):
            rows, manager = [], ReplayManager()
            contact = NativeContact("Inés#120", "Juan", 10.5)
            group = ("pair", 0, 80)
            for step in order:
                if step == "N":
                    manager.record_native_contact(contact, False, 0, 4, group)
                    add_incident(rows, Incident(type=IncidentType.IMPACT, driver_id=0,
                        driver_name=contact.player, native_unverified=True, native_group=group,
                        participants=native_pair(contact, 0, group), replay_generation=4,
                        game_time=contact.et, native_last_et=contact.et))
                    continue
                event = accident(0, 10, 0) if step == "A" else accident(80, 11, 0)
                capture_incident_target(self.cache, event)
                add_incident(rows, event)
                manager.queue_incident(ReplayIncidentEvent.from_incident(event, event.driver_name))
            item, = [r for r in rows if editorial_candidate(r)]
            queued, = manager.get_queue()
            for obj in (item, queued):
                self.assertEqual(obj.driver_id, 80)
                self.assertEqual({c.vehicle for c in obj.participants}, {"Ferrari 296", "Porsche 911 #92"})

    def test_separate_locations_or_missing_positions_are_not_evidence(self):
        for left, right in [(0, 0), (50, 900)]:
            self.assertEqual(len(MultiCarDetector().group(
                [accident(0, 10, left), accident(80, 10, right)])), 2)
        self.assertEqual(len(MultiCarDetector().group([accident(0, 10, 50), accident(80, 13, 51)])), 2)

    def test_single_damaged_car_keeps_the_other_contact_participant(self):
        detector = IncidentDetector()
        a, b = [DriverInfo(id=i, name=str(i), speed=110, status=DriverStatus.RUNNING,
                           world_pos=Vector3(x, 0, 0)) for i, x in [(0, 100), (80, 103)]]
        state = GameState(game_phase=5, drivers=[a, b], game_time=9.9)
        detector.analyze(state)
        for car in (a, b):
            car.has_impact = True
            car.last_impact_et = 10
            car.last_impact_magnitude = 50
        state.game_time = 10
        detector.analyze(state)
        a.dent_severity[0] = 2
        state.game_time = 10.2
        self.assertEqual(detector.analyze(state), [])
        state.game_time = 10.9
        event, = detector.analyze(state)
        self.assertEqual(event.driver_id, 0)
        self.assertEqual(event.involved_drivers, [80])

    def test_new_generation_or_reused_slot_never_suppressed(self):
        first = accident(0, 10, 100)
        first.involved_drivers = [80]
        capture_incident_target(self.cache, first)
        for generation, name in [(5, "Juan"), (4, "Alba")]:
            manager = ReplayManager()
            manager.queue_incident(ReplayIncidentEvent.from_incident(first, first.driver_name))
            second = accident(80, 10, 100)
            second.driver_name, second.replay_generation = name, generation
            manager.queue_incident(ReplayIncidentEvent.from_incident(second, name))
            self.assertEqual(len(manager.get_queue()), 2)

    def test_slow_damage_confirmation_keeps_both_names_from_the_impact(self):
        for distance in (4, 800):
            detector = IncidentDetector()
            a, b = [DriverInfo(id=i, name=str(i), speed=110, status=DriverStatus.RUNNING,
                               world_pos=Vector3(x, 0, 0)) for i, x in [(0, 100), (80, 100+distance)]]
            state = GameState(game_phase=5, drivers=[a, b], game_time=9.9)
            detector.analyze(state)
            events = []
            for t in (10, 10.1, 10.65, 11, 11.6, 12.2, 12.9, 14):
                state.game_time = t
                for car, hit, damage in ((a, 10, 10.1), (b, 11, 12.2)):
                    car.has_impact = hit <= t <= hit + 2
                    car.last_impact_et = hit
                    car.last_impact_magnitude = 50
                    if t >= damage:
                        car.dent_severity[0] = 2
                events.extend(detector.analyze(state))
            if distance == 4:
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0].involved_drivers, [80])
            else:
                self.assertEqual(len(events), 2)
                self.assertTrue(all(not event.involved_drivers for event in events))

    def test_native_contact_enriches_but_never_queues_on_its_own(self):
        from services.native_contact_monitor import NativeContactMonitor
        client, manager = Mock(), ReplayManager()
        race = Mock()
        session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=8)
        race.get_narrator_snapshot.return_value = (4, .1, session, self.rows)
        monitor = NativeContactMonitor(client, race, lambda: True, on_contact=manager.record_native_contact)
        client.get_native_incidents.return_value = []
        monitor.poll()
        session.current_event_time = 11
        client.get_native_incidents.return_value = [
            {"player": "Inés#120", "contactWith": "Juan", "et": 10.0}]
        monitor.poll()
        self.assertEqual(manager.get_queue(), [])
        event = accident(80, 10, 10)
        capture_incident_target(self.cache, event)
        manager.queue_incident(ReplayIncidentEvent.from_incident(event, event.driver_name))
        queued, = manager.get_queue()
        self.assertEqual({car.number for car in queued.participants}, {"51", "92"})
