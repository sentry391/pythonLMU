import copy
import unittest
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from narrador_lmu.bridge import decode_snapshot, read_bridge, BridgeUnavailable
from narrador_lmu.narrador import build_story, DEMO_SESSION, DEMO_CARS, StoryDirector


PAYLOAD = dict(schema='narrador.lmu.v1', instance='instance-a', generation=1,
               status='live', age_s=.5, session=DEMO_SESSION, standings=DEMO_CARS)


class BridgeTests(unittest.TestCase):
    def test_decodes_and_builds_story(self):
        identity, session, cars = decode_snapshot(PAYLOAD)
        self.assertEqual(identity, ('instance-a', 1))
        story = build_story(session, cars, StoryDirector())
        self.assertIn('María García', story['story'])
        self.assertIn('Daniel Martín', story['story'])

    def test_blocks_replay_and_unknown(self):
        for status in ('waiting', 'not_live', None):
            with self.subTest(status=status), self.assertRaises(BridgeUnavailable):
                decode_snapshot(dict(PAYLOAD, status=status))

    def test_rejects_bad_schema(self):
        with self.assertRaises(BridgeUnavailable):
            decode_snapshot(dict(PAYLOAD, schema='future'))

    def test_rejects_bad_age(self):
        for age in (-1, 3.1, float('nan'), True):
            with self.subTest(age=age), self.assertRaises(BridgeUnavailable):
                decode_snapshot(dict(PAYLOAD, age_s=age))

    def test_preserves_unknown_and_zero_ve(self):
        payload = copy.deepcopy(PAYLOAD)
        payload['standings'][1].pop('veFraction')
        _, session, cars = decode_snapshot(payload)
        self.assertEqual(build_story(session, cars)['ve'], '—')
        cars[1]['veFraction'] = 0
        self.assertEqual(build_story(session, cars)['ve'], '0%')

    def test_http_local_only(self):
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                data = json.dumps(PAYLOAD).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers(); self.wfile.write(data)
            def log_message(self, *args):
                pass
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                self.assertEqual(read_bridge(server.server_port)[0], ('instance-a', 1))
                self.assertEqual(seen, ['/api/narrator/v1'])
            finally:
                server.shutdown(); worker.join()
