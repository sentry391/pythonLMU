"""Read-only camera state sampling, independent of the control REST session."""
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

from loguru import logger


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_camera(opener, base_url):
    with opener.open(base_url.rstrip("/") +
                     "/rest/replay/CameraController/getCameraInfo", timeout=3) as response:
        if response.code != 200:
            raise ValueError(f"HTTP {response.code}")
        data = response.read(65537)
    if len(data) > 65536:
        raise ValueError("Camera response too large")
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise ValueError("Camera response is not an object")
    name, group = obj.get("cameraName"), obj.get("currentCameraGroup")
    if not all(isinstance(x, str) and x.strip() and len(x) <= 256 for x in (name, group)):
        raise ValueError("Missing or invalid camera name/group")
    return name, group


class CameraObserver:
    """One bounded-rate worker; never issues commands or drives the director.

    The output is wall-clock diagnostic samples, not video or verified focus.
    Context before and after each request lets offline analysis discard samples
    spanning a focus/session transition. No continuity is inferred over failures.
    """

    def __init__(self, base_url, context, directory="logs", interval=3.0):
        self._base_url = base_url
        self._context = context
        self._directory = Path(directory)
        self._interval = max(3.0, float(interval))
        self._stop = threading.Event()
        self._thread = None
        self._lifecycle = threading.Lock()

    def start(self):
        with self._lifecycle:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="CameraObserver", daemon=True)
            self._thread.start()

    def stop(self):
        with self._lifecycle:
            self._stop.set()
            if self._thread:
                self._thread.join(timeout=0.2)
                if self._thread.is_alive():
                    return False
                self._thread = None
            return True

    def _run(self):
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            path = self._directory / f"camera_observed_{stamp}.jsonl"
            opener = build_opener(ProxyHandler({}), _NoRedirect())
            logger.info("[CameraObserver] Recording {}", path)
            previous = None
            previous_context = None
            failures = 0
            origin = time.monotonic()
            seq = 0
            with path.open("x", encoding="utf-8", buffering=1) as out:
                out.write(json.dumps({"kind": "start", "schema_version": 1,
                                      "utc": utc_now(), "interval_s": self._interval}) + "\n")
                while not self._stop.is_set():
                    started = time.monotonic()
                    seq += 1
                    record = {"kind": "sample", "seq": seq, "request_utc": utc_now(),
                              "context_before": None, "context_after": None}
                    delay = self._interval
                    try:
                        record["context_before"] = self._context()
                        name, group = read_camera(opener, self._base_url)
                        record["camera_name"] = name
                        record["camera_group"] = group
                        record["context_after"] = self._context()
                        state = (name, group)
                        # A generation/driver transition during the request
                        # makes attribution uncertain, even if the name matches.
                        stable = record["context_before"] == record["context_after"]
                        record["context_stable"] = stable
                        comparable = (stable and previous is not None
                                      and previous_context == record["context_before"])
                        record["observed_change"] = state != previous if comparable else None
                        previous = state if stable else None
                        previous_context = record["context_after"] if stable else None
                        failures = 0
                    except Exception as exc:
                        record["error"] = f"{type(exc).__name__}: {exc}"[:300]
                        previous = previous_context = None
                        failures += 1
                        delay = min(30.0, max(10.0, self._interval * failures))
                    record["response_utc"] = utc_now()
                    record["elapsed_s"] = round(time.monotonic() - origin, 3)
                    record["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
                    out.write(json.dumps(record, ensure_ascii=False) + "\n")
                    # Delay after response: never overlap requests or catch up.
                    self._stop.wait(delay)
                out.write(json.dumps({"kind": "stop", "utc": utc_now()}) + "\n")
        except Exception as exc:
            logger.warning("[CameraObserver] Diagnostic stopped: {}", exc)
