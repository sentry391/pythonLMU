"""Shared editorial session classification, independent of game phase."""
from enum import Enum
import re


class SessionMode(str, Enum):
    PRACTICE = "practice"
    QUALIFYING = "qualifying"
    RACE = "race"
    UNKNOWN = "unknown"

    @property
    def timed(self):
        return self in (SessionMode.PRACTICE, SessionMode.QUALIFYING)


def classify_session(session):
    """Classify LMU session names, including numbered sessions and warmup.

    Unknown data is not assumed to be a race for training purposes.
    """
    raw = getattr(session, "session", session)
    name = re.sub(r"[^a-z0-9]", "", str(raw or "").casefold())
    if name.startswith(("practice", "warmup", "testday")):
        return SessionMode.PRACTICE
    if name.startswith(("qualif", "hyperpole")):
        return SessionMode.QUALIFYING
    if name.startswith("race"):
        return SessionMode.RACE
    return SessionMode.UNKNOWN
