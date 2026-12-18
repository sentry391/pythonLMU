import threading
from narrador_lmu.voice_queue import VoiceQueue


class Engine:
    def __init__(self):
        self.started = threading.Event()
        self.finished = threading.Event()
        self.calls = []
        self.cancelled = False

    def speak(self, text, cancel):
        self.calls.append(text)
        if text == "normal":
            self.started.set()
            self.cancelled = cancel.wait(2)
        else:
            self.finished.set()


def test_priority_interrupts_and_duplicates_are_rejected():
    engine = Engine()
    queue = VoiceQueue(engine)
    try:
        assert queue.submit("a", "normal")
        assert engine.started.wait(2)
        assert not queue.submit("a", "normal")
        assert queue.submit("b", "incident", priority=10)
        assert engine.finished.wait(2)
        assert engine.cancelled
        assert engine.calls == ["normal", "incident"]
    finally:
        assert queue.close()


def test_clear_cancels_and_discards_pending():
    engine = Engine()
    queue = VoiceQueue(engine)
    try:
        assert queue.submit("a", "normal")
        assert engine.started.wait(2)
        assert queue.submit("b", "waiting")
        queue.clear()
        assert queue.snapshot()["pending"] == 0
    finally:
        assert queue.close()
    assert engine.calls == ["normal"]
    assert engine.cancelled


def test_invalid_input_and_closed_queue():
    queue = VoiceQueue(Engine())
    assert not queue.submit("", "hello")
    assert not queue.submit("a", " ")
    assert not queue.submit("a", "hello", ttl=0)
    assert queue.close()
    assert not queue.submit("a", "hello")


def test_diagnostics_record_exact_started_text_and_cancellation():
    engine = Engine()
    queue = VoiceQueue(engine)
    try:
        assert queue.submit("a", "normal")
        assert engine.started.wait(2)
        snapshot = queue.snapshot()
        assert snapshot["last_started"] == dict(key="a", text="normal", sequence=1)
        assert snapshot["last_finished"] is None
        snapshot["last_started"]["text"] = "modified outside queue"
        assert queue.snapshot()["last_started"]["text"] == "normal"
    finally:
        assert queue.close()
    finished = queue.snapshot()["last_finished"]
    assert finished["key"] == "a"
    assert finished["text"] == "normal"
    assert finished["outcome"] == "cancelled"
    assert finished["duration_ms"] >= 0



def test_matched_incident_finishes_before_replay_without_stale_pending():
    class ControlledEngine:
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()
        calls = []
        cancelled = None

        def speak(self, text, cancel):
            self.calls.append(text)
            if text == "incident":
                self.started.set()
                self.release.wait(2)
                self.cancelled = cancel.is_set()
            else:
                self.finished.set()

    engine = ControlledEngine()
    queue = VoiceQueue(engine)
    try:
        assert queue.submit("a", "incident", priority=100)
        assert engine.started.wait(2)
        assert queue.submit("stale", "stale")
        queue.clear(preserve_active_key="a")
        assert queue.snapshot()["pending"] == 0
        assert queue.submit("b", "replay", priority=100)
        engine.release.set()
        assert engine.finished.wait(2)
        assert engine.cancelled is False
        assert engine.calls == ["incident", "replay"]
    finally:
        engine.release.set()
        assert queue.close()


def test_confirmed_seen_history_and_continuous_story_deduplication():
    class ImmediateEngine:
        def speak(self, text, cancel):
            pass

    import time
    now = [0.0]
    queue = VoiceQueue(ImmediateEngine(), clock=lambda: now[0])

    def wait_done(count):
        deadline = time.monotonic() + 2
        while queue.snapshot()["counts"]["completed"] < count:
            assert time.monotonic() < deadline
            time.sleep(.001)

    try:
        assert queue.submit("lap", "lap", confirmed=True)
        wait_done(1)
        now[0] = 100
        assert not queue.submit("lap", "lap", confirmed=True)
        now[0] = 200
        assert not queue.submit("lap", "lap", confirmed=True)
        assert queue.submit("manual", "replay")
        wait_done(2)
        queue.clear(preserve_confirmed=True)
        assert not queue.submit("lap", "lap", confirmed=True)
        assert queue.submit("manual", "replay")
        wait_done(3)
        assert queue.submit("different-lap", "new lap", confirmed=True)
        wait_done(4)
        queue.clear()
        assert queue.submit("lap", "lap", confirmed=True)
        wait_done(5)
    finally:
        assert queue.close()
