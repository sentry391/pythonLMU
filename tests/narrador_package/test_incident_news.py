import unittest
from narrador_lmu.incident_news import IncidentNews, validated_incidents
from narrador_lmu.narrador import build_incident_story
from narrador_lmu.bridge import decode_snapshot
from .test_bridge import PAYLOAD

class IncidentTests(unittest.TestCase):
    def setUp(self):
        self.cars=[dict(slotId=7,driverName='Driver',carClass='GT3')]
        self.event=dict(eventId='abc',slotId=7,driverName='Driver',eventTime=100,
                        source='REST+damage',severity='MODERATE',severityEstimated=True)
        self.session=dict(currentEventTime=104,_bridge_incidents=[self.event])
    def test_story_and_dedup(self):
        n=IncidentNews(); identity=('instance',1)
        row,car=n.choose(identity,self.session,self.cars)
        story=build_incident_story({},row,car)
        self.assertIn('daños físicos',story['story'])
        self.assertEqual(story['detail'],'Gravedad estimada')
        self.assertIsNotNone(n.choose(identity,dict(self.session,currentEventTime=110),self.cars))
        self.assertIsNone(n.choose(identity,dict(self.session,currentEventTime=114),self.cars))
    def test_long_incident_story_extends_window_without_sliding_deadline(self):
        n=IncidentNews(); identity=('instance',1)
        self.assertIsNotNone(n.choose(identity,self.session,self.cars))
        n.extend_reading_window(104,16)
        self.assertIsNotNone(n.choose(identity,dict(self.session,currentEventTime=116),self.cars))
        n.extend_reading_window(116,16)
        self.assertIsNone(n.choose(identity,dict(self.session,currentEventTime=120),self.cars))

    def test_reading_window_cannot_outlive_valid_incident(self):
        n=IncidentNews(); identity=('instance',1)
        self.assertIsNotNone(n.choose(identity,dict(self.session,currentEventTime=125),self.cars))
        n.extend_reading_window(125,20)
        self.assertIsNone(n.choose(identity,dict(self.session,currentEventTime=131),self.cars))

    def test_replay_does_not_repeat(self):
        n=IncidentNews();identity=('instance',1)
        n.choose(identity,self.session,self.cars)
        n.replay('instance',dict(kind='incident',driver_name='Driver',event_time=100))
        self.assertIsNone(n.choose(identity,dict(self.session,currentEventTime=105),self.cars))
    def test_validation(self):
        self.assertEqual(validated_incidents([self.event],131),[])
        self.assertEqual(validated_incidents([dict(self.event,source='unknown')],104),[])
        self.assertIsNone(IncidentNews().choose(('i',1),self.session,[dict(self.cars[0],driverName='Other')]))
    def test_optional_bridge(self):
        payload=dict(PAYLOAD,session=dict(PAYLOAD['session'],currentEventTime=104),incidents=[self.event])
        self.assertEqual(decode_snapshot(payload)[1]['_bridge_incidents'][0]['eventId'],'abc')
        self.assertEqual(decode_snapshot(PAYLOAD)[1]['_bridge_incidents'],[])
