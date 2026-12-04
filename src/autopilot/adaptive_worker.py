"""Optional spawned CPU worker for adaptive shadow learning.

Bounded nonblocking submissions: a slow or unavailable learner must not
stall the telemetry producer or the broadcast. No model is deployed.
"""
import multiprocessing as mp
from queue import Empty, Full
import time
import threading


def _worker(commands, results, stopped):
    try:
        import torch
        torch.set_num_threads(1)
        torch.set_num_interop_threads(1)
        from autopilot.adaptive_session import AdaptiveSession, ScratchLearner
        engine = AdaptiveSession(ScratchLearner)
        published = 0.0
        while not stopped.is_set():
            try:
                action, key, payload = commands.get(timeout=0.25)
            except Empty:
                continue
            if action == "reset":
                engine.reset(*key)
            elif engine.key == key:
                if action == "predict":
                    engine.predict(*payload)
                elif action == "resolve":
                    engine.resolve(*payload)
            now = time.monotonic()
            if now - published >= 1.0 or action == "reset":
                published = now
                try:
                    results.put_nowait({"status": "observing", **engine.stats()})
                except Full:
                    pass
    except Exception as exc:
        try:
            results.put({"status": "unavailable", "reason": str(exc)}, timeout=0.2)
        except Full:
            pass


class AdaptiveWorker:
    def __init__(self):
        self._lock = threading.Lock()
        self._context = mp.get_context("spawn")
        self._process = None
        self._commands = None
        self._results = None
        self._stopped = None
        self._key = None
        self.dropped = 0
        self._latest = {"status": "disabled"}

    def start(self):
        with self._lock:
            if self._process is not None:
                if self._process.is_alive():
                    return True
                self._stop_locked()
            try:
                return self._start_locked()
            except Exception as exc:
                for q in (self._commands, self._results):
                    if q is not None:
                        q.cancel_join_thread()
                        q.close()
                if self._process is not None:
                    self._process.close()
                self._process = self._commands = self._results = self._stopped = None
                self._key = None
                self._latest = {"status": "unavailable", "reason": str(exc)}
                return False

    def _start_locked(self):
        self.dropped = 0
        self._key = None
        self._commands = self._context.Queue(maxsize=256)
        self._results = self._context.Queue(maxsize=4)
        self._stopped = self._context.Event()
        self._process = self._context.Process(target=_worker, args=(self._commands, self._results, self._stopped), daemon=True)
        self._latest = {"status": "starting"}
        self._process.start()
        return True

    def _submit(self, action, key, payload):
        if self._process is None or not self._process.is_alive():
            return False
        try:
            self._commands.put_nowait((action, key, payload))
            return True
        except Full:
            self.dropped += 1
            return False

    def submit(self, action, mode, session_id, *payload):
        # Never wait for a UI lifecycle operation on the telemetry thread.
        if not self._lock.acquire(blocking=False):
            return False
        try:
            return self._submit_locked(action, mode, session_id, *payload)
        finally:
            self._lock.release()

    def _submit_locked(self, action, mode, session_id, *payload):
        key = (mode, session_id)
        if key != self._key:
            if not self._submit("reset", key, ()):
                return False
            self._key = key
        return self._submit(action, key, payload)

    def stats(self):
        with self._lock:
            return self._stats_locked()

    def _stats_locked(self):
        if self._results is not None:
            while True:
                try:
                    self._latest = self._results.get_nowait()
                except Empty:
                    break
        if self._process is not None and not self._process.is_alive() and self._latest.get("status") != "unavailable":
            self._latest = {"status": "stopped"}
        return {**self._latest, "queue_dropped": self.dropped}

    def stop(self):
        with self._lock:
            self._stop_locked()

    def _stop_locked(self):
        if self._process is None:
            self._latest = {"status": "disabled"}
            return
        self._stopped.set()
        self._process.join(timeout=1)
        if self._process.is_alive():
            self._process.terminate()
            self._process.join(timeout=1)
        if self._process.is_alive():
            self._process.kill()
            self._process.join()
        for q in (self._commands, self._results):
            q.cancel_join_thread()
            q.close()
        self._process.close()
        self._process = self._commands = self._results = self._stopped = None
        self._key = None
        self._latest = {"status": "disabled"}
