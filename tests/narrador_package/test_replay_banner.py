import unittest
from narrador_lmu.bridge import decode_snapshot, BridgeUnavailable
from narrador_lmu.narrador import build_replay_story


class ReplayTests(unittest.TestCase):
    def test_decodes_incident_without_live_data(self):
        payload = dict(schema='narrador.lmu.v1', instance='a', status='replay',
                       replay=dict(kind='incident', driver_name='María García', event_time=42, age_s=.3))
        identity, session, event = decode_snapshot(payload)
        self.assertEqual(identity, ('a', None))
        self.assertIsNone(session)
        story = build_replay_story(event)
        self.assertEqual(story['status'], 'replay')
        self.assertEqual(story['replay_kind'], 'incident')
        self.assertEqual(story['replay_driver'], 'María García')
        self.assertIn('María García', story['story'])
        self.assertEqual(story['metric'], '00:00:42')
        for field in ('ve', 'rank', 'focus', 'category'):
            self.assertNotIn(field, story)

    def test_rejects_bad_replay(self):
        for event in (None, {}, dict(kind='manual', age_s=6), dict(kind='manual', age_s=True), dict(kind='bad', age_s=0)):
            with self.subTest(event=event), self.assertRaises(BridgeUnavailable):
                decode_snapshot(dict(schema='narrador.lmu.v1', instance='a', status='replay', replay=event))

    def test_unknown_subject_and_manual(self):
        for kind in ('manual', 'external'):
            story = build_replay_story(dict(kind=kind, driver_name='No atribuir', event_time=42))
            self.assertEqual(story['name'], 'Repetición')
            self.assertEqual(story['replay_kind'], kind)
            self.assertEqual(story['replay_driver'], '')
            self.assertNotIn('No atribuir', story['story'])
            self.assertEqual(story['metric'], '')
        story = build_replay_story(dict(kind='incident'))
        self.assertEqual(story['name'], 'Repetición')

    def test_demo_clearly_labelled(self):
        self.assertEqual(build_replay_story(dict(kind='incident'), demo=True)['status'], 'demo_replay')

    def test_replay_context_uses_only_incident_severity(self):
        event = dict(kind='incident', driver_name='Driver', event_time=100, severity='SEVERE')
        self.assertEqual(build_replay_story(event)['replay_context'], 'Accidente · Grave')
        event.update(severity='MODERATE', severity_estimated=True)
        self.assertIn('estimada', build_replay_story(event)['replay_context'])
        event['kind']='manual'
        self.assertEqual(build_replay_story(event)['replay_context'], '')
