"""MultiCarDetector (port of broadcast/MultiCarDetector.h/cpp).

Groups incidents that happened at nearly the same time AND close together in
space into a single multi-car incident. Time-only grouping can merge two
unrelated accidents in different sectors; adding spatial proximity avoids that.
"""
from __future__ import annotations

from typing import List

from incidents import config as C
from incidents.models import Incident, IncidentType, length


class MultiCarDetector:
    def group(self, incidents: List[Incident]) -> List[Incident]:
        result: List[Incident] = []
        if not incidents:
            return result

        incidents = sorted(incidents, key=lambda i: i.game_time)

        used = [False] * len(incidents)

        for i in range(len(incidents)):
            if used[i]:
                continue

            cluster = [incidents[i]]
            used[i] = True

            for j in range(i + 1, len(incidents)):
                if used[j]:
                    continue
                a = incidents[i]
                b = incidents[j]
                same_time = abs(a.game_time - b.game_time) < C.GROUPING_TIME_WINDOW
                if not same_time:
                    continue
                near = length(a.world_pos - b.world_pos) < C.GROUPING_DISTANCE_METERS
                if not near:
                    continue
                cluster.append(incidents[j])
                used[j] = True

            if len(cluster) >= C.MULTICAR_MIN_CARS:
                primary = cluster[0]
                kept = primary
                # Copy to avoid mutating the source objects.
                kept = Incident(
                    id=primary.id, type=primary.type, severity=primary.severity,
                    driver_id=primary.driver_id, game_time=primary.game_time,
                    description=primary.description, location=primary.location,
                    magnitude=primary.magnitude, active=primary.active,
                    involved_drivers=list(primary.involved_drivers),
                    telemetry_snapshot=primary.telemetry_snapshot,
                    impact_vector=primary.impact_vector, score=primary.score,
                    replay_priority=primary.replay_priority,
                    world_pos=primary.world_pos, modifiers=list(primary.modifiers))
                for c in cluster:
                    if c.type == IncidentType.ACCIDENT:
                        kept.type = IncidentType.ACCIDENT
                        if "Accident:" not in kept.description:
                            kept.description = "Accident: " + kept.description
                        break
                kept.involved_drivers = []
                for k in range(len(cluster)):
                    if cluster[k].driver_id != primary.driver_id:
                        kept.involved_drivers.append(cluster[k].driver_id)
                kept.description = f"{kept.description} ({len(cluster)} cars involved)"

                max_mag = kept.magnitude
                game_time = kept.game_time
                for c in cluster:
                    if c.magnitude > max_mag:
                        max_mag = c.magnitude
                        if length(c.world_pos) > 0.0:
                            kept.world_pos = c.world_pos
                    if c.game_time < game_time:
                        game_time = c.game_time
                kept.magnitude = max_mag
                kept.game_time = game_time
                result.append(kept)
            else:
                result.append(cluster[0])
                for k in range(1, len(cluster)):
                    result.append(cluster[k])

        return result
