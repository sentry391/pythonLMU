"""Optional speech output; never control the simulator."""
from .voice_editorial import VoiceEditorial
from .voice_queue import VoiceQueue
from .windows_voice import WindowsVoice


class LiveVoice:
    def __init__(self, preferences, engine=WindowsVoice, queue_factory=VoiceQueue):
        self.preferences = preferences
        self.engine = engine
        self.queue_factory = queue_factory
        self.queue = self.adapter = self.config = None
        self.error = None

    def observe(self, identity, data):
        try:
            p = self.preferences()
            if p.mode not in ('voice', 'both'):
                self.close()
                return
            if self.config != p:
                if not self.close():
                    return
                self.queue = self.queue_factory(self.engine(p.voice, p.rate, p.volume))
                self.adapter = VoiceEditorial(self.queue)
                self.config = p
            self.adapter.observe(identity, data)
            self.error = self.queue.snapshot()['error']
        except Exception as exc:
            self.error = type(exc).__name__

    def reset(self):
        if self.adapter is not None:
            self.adapter.reset()

    def close(self):
        if self.queue is not None:
            if not self.queue.close(timeout=0):
                # Never wait for audio on the editorial worker.
                self.queue.clear()
                return False
            self.queue = self.adapter = self.config = None
        return True
