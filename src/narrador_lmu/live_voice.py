"""Optional speech output; never control the simulator."""
from uuid import uuid4
from .voice_editorial import VoiceEditorial
from .voice_queue import VoiceQueue
from .local_voice import local_voice, voice_for_language


class LiveVoice:
    def __init__(self, preferences, engine=local_voice, queue_factory=VoiceQueue, obs_audio=None):
        self.preferences = preferences
        self.engine = engine
        self.obs_audio = obs_audio
        self.queue_factory = queue_factory
        self.queue = self.adapter = self.config = None
        self.error = None
        self.closing = False
        self.generation = 0
        self.run_id = uuid4().hex
        self.final_counts = dict(started=0, completed=0, cancelled=0, failed=0)

    def observe(self, identity, data):
        try:
            p = self.preferences()
            if p.mode not in ('voice', 'both'):
                if self.close():
                    self.error = None
                return
            if self.closing or self.config != p:
                if not self.close():
                    return
                options = {}
                if p.output == "obs":
                    if self.obs_audio is None:
                        raise RuntimeError("Fuente de audio no disponible")
                    options["obs"] = self.obs_audio
                self.queue = self.queue_factory(self.engine(self._voice_name(p), p.rate, p.volume, **options))
                self.adapter = VoiceEditorial(self.queue)
                self.config = p
                self.generation += 1
            self.adapter.observe(identity, data)
            self.error = self.queue.snapshot()['error']
        except Exception as exc:
            self.error = type(exc).__name__

    @staticmethod
    def _voice_name(p):
        """Risan Apps: con la voz en automático, se elige una del idioma del narrador."""
        return voice_for_language(p.voice, getattr(p, 'language', 'es'))

    def output_health(self, requested):
        """Read-only HTTP status; never start speech or wait for a worker."""
        queue, config = self.queue, self.config
        if self.closing or queue is None or config is None or config != requested:
            return "starting"
        if config.output == "obs" and not self.obs_audio.connected():
            return "failed"
        state = queue.snapshot()
        if self.error or state.get("error"):
            return "failed"
        if state.get("closed") or not state.get("counts", {}).get("completed", 0):
            return "starting"
        return "ready"

    def diagnostic_snapshot(self):
        state = self.queue.snapshot() if self.queue is not None else {}
        counts = dict(self.final_counts)
        for key in counts:
            counts[key] += state.get('counts', {}).get(key, 0)
        return dict(run_id=self.run_id, generation=self.generation, mode=self.config.mode if self.config else 'text',
                    output=self.config.output if self.config else None,
                    obs_connected=self.obs_audio.connected() if self.obs_audio is not None else False,
                    active=state.get('active', False), pending=state.get('pending', 0),
                    error=self.error or state.get('error'), counts=counts,
                    last_duration_ms=state.get('last_duration_ms'),
                    last_started=state.get('last_started'), last_finished=state.get('last_finished'))

    def reset(self):
        if self.adapter is not None:
            self.adapter.reset()

    def close(self):
        if self.queue is not None:
            self.closing = True
            if not self.queue.close(timeout=0):
                # Never wait for audio on the editorial worker.
                self.queue.clear()
                return False
            counts = self.queue.snapshot().get('counts', {})
            for key in self.final_counts:
                self.final_counts[key] += counts.get(key, 0)
            self.queue = self.adapter = self.config = None
        self.closing = False
        return True

