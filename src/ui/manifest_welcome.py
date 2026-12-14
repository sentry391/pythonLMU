"""Startup manifesto reader, independent of the simulator and the GUI."""
import math
import sys
from pathlib import Path


def load_manifest(paths=None):
    if paths is None:
        paths = (Path(__file__).resolve().parents[2] / "manifest.md",
                 Path(sys.prefix) / "share" / "lmu-broadcasting" / "manifest.md")
    for path in paths:
        try:
            content = Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        if content.strip():
            return content
    return ""


class ManifestWelcome:
    """Start the clock only when the welcome is actually displayed."""
    def __init__(self, content, duration=30.0):
        self.content = content
        self.duration = duration
        self.pending = bool(content)
        self.active = bool(content)
        self.timed = True
        self.started = None

    def open(self, timed=False):
        self.pending = self.active = bool(self.content)
        self.timed = timed
        self.started = None

    def displayed(self, now):
        if self.started is None:
            self.started = now

    def keep_reading(self):
        self.timed = False

    def remaining(self, now):
        if not self.timed:
            return None
        elapsed = 0 if self.started is None else max(0, now - self.started)
        return max(0, math.ceil(self.duration - elapsed))

    def expired(self, now):
        return self.active and self.started is not None and self.remaining(now) == 0

    def close(self):
        self.active = self.pending = False
