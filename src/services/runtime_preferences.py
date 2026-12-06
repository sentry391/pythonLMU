"""Persistent user intent, not temporary worker state."""
KEYS = ("training_recording_requested", "adaptive_learning_requested",
        "director_driver_requested", "director_camera_requested")


class RuntimePreferences:
    def __init__(self, settings, mock=False):
        self.settings = settings
        self.mock = mock
        self.requested = {key: not mock and settings.get(key, False) is True for key in KEYS}
        self.pending = {key for key, enabled in self.requested.items() if enabled}

    def request(self, key, enabled):
        enabled = bool(enabled)
        self.requested[key] = enabled
        if enabled:
            self.pending.add(key)
        else:
            self.pending.discard(key)
        if not self.mock:
            self.settings.set(key, enabled)

    def take(self, key):
        if key not in self.pending:
            return False
        self.pending.remove(key)
        return True
