"""Optional speech scheduling; no audio backend or simulator dependency."""
from dataclasses import dataclass
import threading
import time


@dataclass(frozen=True)
class Speech:
    key: str
    text: str
    priority: int
    expires: float
    confirmed: bool = False


class VoiceQueue:
    """One speech worker. Engine must honor the cancellation event.

    submit() never performs synthesis. Higher numeric priority wins.
    Pending items expire; displayed keys are deduplicated for this lifecycle.
    """
    def __init__(self, engine, clock=time.monotonic):
        self.engine = engine
        self.clock = clock
        self._condition = threading.Condition()
        self._pending = []
        self._seen = {}
        self._quiet_since = self.clock()
        self._active = None
        self._cancel = None
        self._closed = False
        self._error = None
        self._counts = dict(started=0, completed=0, cancelled=0, failed=0)
        self._last_duration_ms = None
        self._last_started = None
        self._last_finished = None
        self._worker = threading.Thread(target=self._run, name="narrator-voice", daemon=True)
        self._worker.start()

    def submit(self, key, text, priority=0, ttl=20, confirmed=False):
        if not isinstance(key, str) or not key or not isinstance(text, str) or not text.strip():
            return False
        if not isinstance(priority, int) or not isinstance(ttl, (int, float)) or not 0 < ttl <= 60:
            return False
        with self._condition:
            if self._closed:
                return False
            now = self.clock()
            self._seen = {k:v for k,v in self._seen.items() if v[0] > now}
            self._pending = [item for item in self._pending if item.expires > now]
            if key in self._seen:
                # A continuously displayed story stays deduplicated.
                self._seen[key] = (now + 120, self._seen[key][1])
                return False
            if (self._active and self._active.key == key) or any(i.key == key for i in self._pending):
                return False
            item = Speech(key, text.strip()[:1000], priority, now + ttl, confirmed is True)
            self._pending.append(item)
            self._pending.sort(key=lambda i: -i.priority)
            self._pending = self._pending[:8]
            if item not in self._pending:
                return False
            if self._active and priority > self._active.priority:
                self._cancel.set()
            self._condition.notify()
            return True

    def _run(self):
        try:
            self._consume()
        finally:
            if hasattr(type(self.engine), "close"):
                self.engine.close()

    def _consume(self):
        while True:
            with self._condition:
                while not self._closed and not self._pending:
                    self._condition.wait()
                if self._closed:
                    return
                item = self._pending.pop(0)
                if item.expires <= self.clock():
                    continue
                cancel = threading.Event()
                self._active, self._cancel = item, cancel
                self._counts['started'] += 1
                self._last_started = dict(key=item.key, text=item.text, sequence=self._counts['started'])
                self._seen[item.key] = (self.clock() + 120, item.confirmed)
                if len(self._seen) > 256:
                    del self._seen[next(iter(self._seen))]
            error = None
            started = time.perf_counter()
            try:
                # Probe the class so dynamic proxies with only speak() keep their contract.
                if hasattr(type(self.engine), "speak_live"):
                    self.engine.speak_live(item.text, cancel, lambda: self.clock() >= item.expires)
                else:
                    self.engine.speak(item.text, cancel)
            except Exception as exc:
                error = type(exc).__name__
            finally:
                with self._condition:
                    self._error = error
                    self._last_duration_ms = round((time.perf_counter()-started)*1000, 1)
                    outcome = 'failed' if error else 'cancelled' if cancel.is_set() else 'completed'
                    self._counts[outcome] += 1
                    self._last_finished = dict(self._last_started, outcome=outcome,
                                               duration_ms=self._last_duration_ms)
                    metrics = getattr(self.engine, "metrics", None)
                    if isinstance(metrics, dict):
                        self._last_finished.update(metrics)
                    self._quiet_since = self.clock()
                    self._active = self._cancel = None

    def quiet_seconds(self):
        with self._condition:
            if self._closed or self._active or self._pending:
                return 0
            return self.clock() - self._quiet_since

    def retain_pending(self, key):
        """Keep only the current editorial story; do not interrupt active speech."""
        with self._condition:
            self._pending = [item for item in self._pending if item.key == key]

    def snapshot(self):
        with self._condition:
            return dict(active=self._active is not None, pending=len(self._pending),
                        error=self._error, closed=self._closed,
                        counts=dict(self._counts), last_duration_ms=self._last_duration_ms,
                        last_started=dict(self._last_started) if self._last_started else None,
                        last_finished=dict(self._last_finished) if self._last_finished else None)

    def clear(self, preserve_active_key=None, preserve_confirmed=False):
        """Discard queued items; retain only verified event keys within the same session."""
        with self._condition:
            self._quiet_since = self.clock()
            self._pending.clear()
            if preserve_confirmed:
                now = self.clock()
                self._seen = {k:v for k,v in self._seen.items() if v[1] and v[0] > now}
            else:
                self._seen.clear()
            if self._cancel is not None and (not self._active or self._active.key != preserve_active_key):
                self._cancel.set()

    def close(self, timeout=3):
        with self._condition:
            self._closed = True
            self._pending.clear()
            if self._cancel is not None:
                self._cancel.set()
            self._condition.notify_all()
        self._worker.join(timeout)
        return not self._worker.is_alive()

