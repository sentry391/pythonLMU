"""Optional, low-frequency LMU forecast for the embedded narrator only."""
import json
import math
import threading
import time
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler


class _LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def session_group(name):
    name = str(name).strip().upper()
    for prefix, key in (('PRACTICE', 'PRACTICE'), ('TESTDAY', 'PRACTICE'),
                        ('QUAL', 'QUALIFY'), ('HYPERPOLE', 'QUALIFY'),
                        ('WARMUP', 'WARMUP'), ('RACE', 'RACE')):
        if name.startswith(prefix):
            return key


def probabilities(payload, group):
    """Keep each percentage in its named slot even if an earlier reading is missing."""
    row = payload.get(group) if isinstance(payload, dict) else None
    if not isinstance(row, dict):
        return
    result = []
    for key in ('START', 'NODE_25', 'NODE_50', 'NODE_75', 'FINISH'):
        node = row.get(key)
        value = node.get('WNV_RAIN_CHANCE') if isinstance(node, dict) else None
        if isinstance(value, dict):
            value = value.get('currentValue')
        result.append(value if type(value) in (int, float) and 0 <= value <= 100 else None)
    if any(v is not None for v in result):
        return tuple(result)


def fetch_weather(base_url):
    opener = build_opener(ProxyHandler({}), _LocalOnly())
    with opener.open(base_url.rstrip('/') + '/rest/sessions/weather', timeout=1.5) as response:
        body = response.read(1_000_001)
    if len(body) <= 1_000_000:
        return json.loads(body)


class ForecastFeed:
    """One bounded request at a time, never on a camera, telemetry or voice thread."""
    def __init__(self, provider, base_url, fetch=fetch_weather, clock=time.monotonic):
        self.provider, self.url = provider, base_url
        self.fetch, self.clock = fetch, clock
        self.lock = threading.Lock()
        self.key = self.last = self.values = self.worker = None
        self.serial = 0
        self.next_read = self.expires = 0

    def _read(self, serial, group):
        try:
            values = probabilities(self.fetch(self.url), group)
        except Exception:
            # Missing or incompatible forecast must not disable live commentary.
            values = None
        with self.lock:
            if serial == self.serial:
                self.values = values
                self.expires = self.clock() + 75

    def __call__(self):
        frame = self.provider()
        if not isinstance(frame, dict) or frame.get('status') != 'live':
            return frame
        session = frame.get('session')
        if not isinstance(session, dict) or session.get('gamePhase') != 5:
            return frame
        group = session_group(session.get('session'))
        elapsed = session.get('currentEventTime')
        if not group or type(elapsed) not in (int, float) or not math.isfinite(elapsed):
            return frame
        key = (frame.get('instance'), frame.get('generation'), session.get('trackName'),
               session.get('session'), session.get('startEventTime'))
        with self.lock:
            now = self.clock()
            if key != self.key or (self.last is not None and elapsed < self.last):
                self.key, self.values, self.next_read = key, None, now
                self.serial += 1
            self.last = elapsed
            if now >= self.next_read and not (self.worker and self.worker.is_alive()):
                self.next_read = now + 60
                self.worker = threading.Thread(target=self._read, args=(self.serial, group),
                                               name='lmu-weather', daemon=True)
                try:
                    self.worker.start()
                except RuntimeError:
                    self.worker = None
            if self.values is not None and now < self.expires:
                return dict(frame, session=dict(session, rainChances=self.values))
        return frame
