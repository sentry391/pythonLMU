"""Bounded aggregate diagnostics for LmuClient HTTP calls (no new requests)."""
import threading
import time
from urllib.parse import urlsplit


def endpoint_label(method, url):
    # Never retain host, credentials, query strings, driver IDs or seek times.
    path = urlsplit(url).path.split("/")
    parts = [p for p in path if p]
    if len(parts) < 3 or parts[0].lower() != "rest":
        return method.upper() + " other"
    label = "/".join(parts[:3]).lower()
    if label == "rest/watch/focus":
        label += "/camera" if len(parts) >= 6 else "/driver" if len(parts) == 4 else "/current"
    elif label == "rest/replay/cameracontroller" and len(parts) >= 4:
        label += "/getCameraInfo" if parts[3].lower() == "getcamerainfo" else "/other"
    return method.upper() + " /" + label


class RestMetrics:
    def __init__(self, clock=time.monotonic, interval=30.0, sink=None):
        self.clock, self.interval = clock, interval
        self.sink = sink
        self._lock = threading.Lock()
        self._started = None
        self._rows = {}

    def record(self, method, url, elapsed, response):
        now = self.clock()
        label = endpoint_label(method, url)
        status = getattr(response, "status_code", None)
        body = getattr(response, "content", None)
        size = len(body) if isinstance(body, (bytes, bytearray)) else 0
        with self._lock:
            if self._started is None:
                self._started = now-max(0.0, elapsed)
            if label not in self._rows and len(self._rows) >= 63:
                label = "other"
            row = self._rows.setdefault(label, dict(calls=0, failures=0, bytes=0,
                                                      total_ms=0.0, max_ms=0.0))
            row["calls"] += 1
            row["failures"] += int(response is None or isinstance(status, int) and status >= 400)
            row["bytes"] += size
            ms = max(0.0, elapsed)*1000
            row["total_ms"] += ms
            row["max_ms"] = max(row["max_ms"], ms)
            if now-self._started < self.interval:
                return
            seconds = now-self._started
            rows, self._rows = self._rows, {}
            self._started = now
        for row in rows.values():
            row["mean_ms"] = round(row["total_ms"]/row["calls"], 2)
            row["max_ms"] = round(row["max_ms"], 2)
            row["total_ms"] = round(row["total_ms"], 2)
        report = dict(window_seconds=round(seconds, 3),
                      total_calls=sum(r["calls"] for r in rows.values()),
                      calls_per_second=round(sum(r["calls"] for r in rows.values())/seconds, 3),
                      endpoints=rows)
        if self.sink is None:
            from incidents.diagnostics import shared_diagnostics
            shared_diagnostics().record("rest_request_window", **report)
        else:
            self.sink(report)


rest_metrics = RestMetrics()
