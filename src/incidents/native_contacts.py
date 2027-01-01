"""Read-only native LMU contact receiver; no replay or camera commands."""
from dataclasses import dataclass
import math
from models.driver_identity import clean_driver_name, driver_identity


@dataclass(frozen=True)
class NativeContact:
    player: str
    contact_with: str
    et: float
    participants: tuple = ()

    @property
    def key(self):
        return (self.player, self.contact_with, round(self.et, 6))


def parse_contacts(payload):
    if not isinstance(payload, list):
        return None
    result = []
    for row in payload:
        if not isinstance(row, dict):
            return None
        player, other, et = (row.get(k) for k in ("player", "contactWith", "et"))
        if (not isinstance(player, str) or not player.strip()
                or not isinstance(other, str) or not other.strip()
                or isinstance(et, bool) or not isinstance(et, (int, float))
                or not math.isfinite(et) or et < 0):
            return None
        result.append(NativeContact(clean_driver_name(player), clean_driver_name(other), float(et)))
    return sorted(result, key=lambda c: c.et)


class NativeContactTracker:
    """Baseline each session; emit only newly observed contacts.

    Keep native timestamps unchanged until the replay clock is validated.
    Grouping is provisional and per player, never by time alone across cars.
    """
    def __init__(self, gap_seconds=5.0):
        self.gap_seconds = gap_seconds
        self.reset()

    def reset(self):
        self.session_key = None
        self._seen = set()
        self._last = {}
        self._ready = False

    def ingest(self, payload, session_key, standings=()):
        return self.ingest_parsed(parse_contacts(payload), session_key, standings)

    def ingest_parsed(self, contacts, session_key, standings=()):
        """Accept a validated, sorted snapshot without parsing it twice."""
        if contacts is None or session_key is None:
            return []
        if not self._ready or session_key != self.session_key:
            self.reset()
            self.session_key = session_key
            self._seen = {c.key for c in contacts}
            self._ready = True
            return []
        updates = []
        for c in contacts:
            if c.key in self._seen:
                continue
            self._seen.add(c.key)
            group = contact_group(c, standings)
            previous = self._last.get(group)
            continuation = previous is not None and 0 <= c.et - previous.et <= self.gap_seconds
            if previous is None or c.et >= previous.et:
                self._last[group] = c
            updates.append((c, continuation))
        return updates


def resolve_player(player, standings):
    """Match exact normalized names only; ambiguous names are unresolved."""
    matches = {r.slot_id for r in standings
               if isinstance(r.driver_name, str)
               and driver_identity(r.driver_name) == driver_identity(player)
               and not getattr(r, "disconnected", False)}
    return next(iter(matches)) if len(matches) == 1 else None


def contact_group(contact, standings):
    """Reciprocal named contacts share a key only with uniquely resolved cars."""
    player = resolve_player(contact.player, standings)
    other = resolve_player(contact.contact_with, standings)
    if player is not None and other is not None and player != other:
        return ("pair", *sorted((player, other)))
    return ("single", contact.player.casefold(), contact.contact_with.casefold())
