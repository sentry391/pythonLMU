"""Replay timing diagnostics. Estimated cursor is never treated as measured."""
import time
import uuid


class ReplayTimeline:
    def __init__(self):
        self.begin(None)

    def begin(self, incident_et):
        self.replay_id = uuid.uuid4().hex
        self.incident_et = incident_et
        self.selected_at = time.monotonic()
        self.seek_et = None
        self.seek_at = None
        self.play_at = None
        self.last_sample = None

    def seek(self, target):
        self.seek_et = target
        self.seek_at = time.monotonic()

    def start_playing(self):
        self.play_at = time.monotonic()
        self.last_sample = None

    def sample_due(self):
        now = time.monotonic()
        if self.last_sample is None or now-self.last_sample >= 1:
            self.last_sample = now
            return True
        return False

    def fields(self):
        now = time.monotonic()
        # The game might advance during focusing, pause, or use other playback
        # speeds. This is a nominal 1x estimate, not the actual replay cursor.
        estimate = self.seek_et + now-self.seek_at if self.seek_at is not None else None
        return dict(replay_id=self.replay_id, incident_et=self.incident_et,
                    requested_seek_et=self.seek_et,
                    estimated_cursor_et=estimate,
                    estimated_offset_from_incident=estimate-self.incident_et
                    if estimate is not None and self.incident_et is not None else None,
                    observed_cursor_et=None,
                    cursor_source="unverified_nominal_1x" if estimate is not None else "unknown",
                    seconds_since_selection=now-self.selected_at,
                    seconds_since_playback=now-self.play_at if self.play_at is not None else None)
