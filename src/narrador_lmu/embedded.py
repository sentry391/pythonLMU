"""Optional in-process runtime. One narrator per Python process."""
import os
import threading
from . import narrador


_owner_lock = threading.Lock()


class EmbeddedNarrator:
    def __init__(self, provider, settings_path=None, voice_preferences=None, obs_audio=None, session_log=None):
        if not callable(provider):
            raise TypeError('provider must be callable')
        self.provider = provider
        self.settings_path = settings_path
        self.server = None
        self._stop = None
        self._threads = []
        self._old_settings = None
        self.diagnostics = None
        self.session_log = session_log
        self.voice_preferences = voice_preferences
        self.obs_audio = obs_audio
        self.live_voice = None
        if voice_preferences is not None:
            from .live_voice import LiveVoice
            self.live_voice = LiveVoice(voice_preferences, obs_audio=obs_audio)

    def start(self):
        if self.server is not None:
            return
        if not _owner_lock.acquire(blocking=False):
            raise RuntimeError('Narrator already running in this process')
        try:
            # Risan Apps: con la opción de red local marcada, el texto del narrador
            # también se puede abrir desde el OBS de otro PC de casa.
            host = os.environ.get('LMU_NARRATOR_HOST', '127.0.0.1')
            self.server = narrador.ThreadingHTTPServer((host, 8765), narrador.Handler)
            self.server.source_mode = 'embedded'
            self.server.voice_preferences = self.voice_preferences
            self.server.live_voice = self.live_voice
            self.server.obs_audio = self.obs_audio
            self._old_settings = narrador.SETTINGS
            if self.settings_path is not None:
                from pathlib import Path
                narrador.SETTINGS = Path(self.settings_path)
            with narrador.LOCK:
                narrador.STATE, narrador.STAMP = {'status': 'waiting'}, 0.0
            self.diagnostics = narrador.NarratorDiagnostics(
                self.session_log.path if self.session_log is not None else
                narrador.SETTINGS.parent / 'logs' / 'narrator_diagnostics.json',
                session_log=self.session_log)
            self._stop = threading.Event()
            self._threads = [threading.Thread(target=self.server.serve_forever,
                                               name='narrator-http', daemon=True),
                             threading.Thread(target=narrador.poll,
                                              args=(False, self._stop),
                                              kwargs={'provider': self.provider, 'diagnostics': self.diagnostics, 'live_voice': self.live_voice},
                                              name='narrator-news', daemon=True)]
            for thread in self._threads:
                thread.start()
        except Exception:
            if self._stop is not None:
                self._stop.set()
            if self.server is not None:
                if self._threads and self._threads[0].is_alive():
                    self.server.shutdown()
                self.server.server_close()
            if self._old_settings is not None:
                narrador.SETTINGS = self._old_settings
            self.server = None
            _owner_lock.release()
            raise

    def stop(self):
        if self.server is None:
            return
        self._stop.set()
        if self.obs_audio is not None:
            self.obs_audio.disconnect()
        self.server.shutdown()
        self.server.server_close()
        for thread in self._threads:
            thread.join(timeout=5)
        if any(thread.is_alive() for thread in self._threads):
            raise RuntimeError('Narrator worker has not stopped; retry stop before restart')
        if self.live_voice is not None:
            if not self.live_voice.close():
                # The speech engine handles cancellation independently.
                self.live_voice.reset()
        with narrador.LOCK:
            narrador.STATE, narrador.STAMP = {'status': 'waiting'}, 0.0
        narrador.SETTINGS = self._old_settings
        self.server = None
        self._threads = []
        _owner_lock.release()
