"""Group correlated accidents across telemetry frames."""
from __future__ import annotations

from dataclasses import replace
from typing import List

from incidents import config as C
from incidents.models import Incident, IncidentType, length


class MultiCarDetector:
    def __init__(self):
        self._pending = []
        self._recent = []

    def reset(self):
        self._pending.clear()
        self._recent.clear()

    def discard_pending(self):
        self._pending.clear()

    @staticmethod
    def _participants(incident):
        return {incident.driver_id, *incident.involved_drivers} - {-1}

    @classmethod
    def _related(cls, a, b):
        if abs(a.game_time - b.game_time) > C.GROUPING_TIME_WINDOW:
            return False
        if cls._participants(a) & cls._participants(b):
            return True
        return (length(a.world_pos) > 0 and length(b.world_pos) > 0
                and length(a.world_pos - b.world_pos) < C.GROUPING_DISTANCE_METERS)

    @classmethod
    def _merge(cls, cluster):
        primary = max(cluster, key=lambda e: (e.severity, e.score,
                    IncidentType.IMPACT in e.modifiers, e.magnitude, -e.game_time))
        participants = set().union(*(cls._participants(e) for e in cluster))
        modifiers = sorted({m for e in cluster for m in e.modifiers})
        description = primary.description
        if len(participants) > 1:
            description += f" ({len(participants)} cars involved)"
        return replace(primary, game_time=min(e.game_time for e in cluster),
                       severity=max(e.severity for e in cluster),
                       score=max(e.score for e in cluster),
                       involved_drivers=sorted(participants - {primary.driver_id}),
                       modifiers=modifiers, description=description)

    def group(self, incidents: List[Incident]) -> List[Incident]:
        """Immediate grouping for callers that already have a complete batch."""
        clusters = []
        for incident in sorted(incidents, key=lambda e: e.game_time):
            matches = [c for c in clusters if any(self._related(e, incident) for e in c)]
            # Keep the total temporal span bounded, even in a chain reaction.
            combined = [incident] + [e for c in matches for e in c]
            if matches and max(e.game_time for e in combined) - min(e.game_time for e in combined) <= C.GROUPING_TIME_WINDOW:
                for cluster in matches:
                    clusters.remove(cluster)
                clusters.append(combined)
            else:
                clusters.append([incident])
        return [self._merge(c) for c in clusters]

    def update(self, incidents: List[Incident], now: float) -> List[Incident]:
        """Hold a short window to collect late participants before publication."""
        self._recent = [(e, t) for e, t in self._recent if now - t <= 3.0]
        for incident in incidents:
            if any(self._related(incident, e) for e, _ in self._recent):
                continue
            self._pending.append((incident, now))
        # Wait until the newest arrival in a cluster has had time to correlate.
        groups = []
        for entry in sorted(self._pending, key=lambda item: item[0].game_time):
            incident, _ = entry
            matching = [g for g in groups if any(self._related(incident, e) for e, _ in g)]
            combined = [entry] + [item for g in matching for item in g]
            times = [e.game_time for e, _ in combined]
            if matching and max(times) - min(times) <= C.GROUPING_TIME_WINDOW:
                for g in matching:
                    groups.remove(g)
                groups.append(combined)
            else:
                groups.append([entry])
        ready = []
        self._pending = []
        for group in groups:
            if now - max(t for _, t in group) >= C.GROUPING_TIME_WINDOW:
                merged = self._merge([e for e, _ in group])
                ready.append(merged)
                self._recent.extend((e, now) for e, _ in group)
            else:
                self._pending.extend(group)
        return sorted(ready, key=lambda e: e.game_time)
