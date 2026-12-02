"""Incident Score Engine (port of broadcast/IncidentScoreEngine.h/cpp).

Weighted numeric score in the range 0-100 plus a replay priority (0-100).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from incidents import config as C
from incidents.models import (DriverInfo, DriverStatus, GameState, Incident,
                              IncidentType, Severity)


def _clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


@dataclass
class IncidentScoreResult:
    score: float = 0.0
    severity: Severity = Severity.LIGHT
    replay_priority: float = 0.0


class IncidentScoreEngine:
    def evaluate(self, inc: Incident, driver: Optional[DriverInfo],
                 state: GameState, *, damage_delta: Optional[float] = None,
                 new_detached: Optional[bool] = None,
                 physical_impact: bool = True) -> IncidentScoreResult:
        result = IncidentScoreResult()

        damage_factor = 0.0
        detached_factor = 0.0
        if driver is not None:
            damage_factor = _clamp01(driver.damage_accumulated_impact / C.MECH_DAMAGE_SEVERE)
            detached_factor = 1.0 if driver.has_detached_parts else 0.0
            if not detached_factor:
                for d in driver.wheel_detached:
                    if d:
                        detached_factor = 1.0
                        break

        if damage_delta is not None:
            damage_factor = _clamp01(damage_delta / C.MECH_DAMAGE_SEVERE)
        if new_detached is not None:
            detached_factor = float(new_detached)

        blocked_factor = 0.0
        if driver is not None and driver.speed < C.MECH_STOPPED_SPEED and \
                not driver.is_pitting and driver.status == DriverStatus.RUNNING:
            blocked_factor = 1.0

        evidence = set(inc.modifiers) | {inc.type}
        stopped_factor = float(bool(evidence & {IncidentType.MECHANICAL, IncidentType.SLOW_CAR, IncidentType.STOPPED}))
        spin_factor = float(IncidentType.SPIN in evidence)
        off_track_factor = float(IncidentType.OFF_TRACK in evidence)
        wheel_lock_factor = float(IncidentType.WHEEL_LOCK in evidence)

        impact_factor = self.magnitude_to_score(inc.magnitude) if physical_impact else 0.0

        total_weight = (C.SCORE_WEIGHT_IMPACT + C.SCORE_WEIGHT_DAMAGE +
                        C.SCORE_WEIGHT_DETACHED + C.SCORE_WEIGHT_OFFTRACK +
                        C.SCORE_WEIGHT_STOPPED + C.SCORE_WEIGHT_SPIN +
                        C.SCORE_WEIGHT_WHEEL_LOCK + C.SCORE_WEIGHT_TRACK_BLOCKING)

        weighted = 0.0
        weighted += impact_factor * C.SCORE_WEIGHT_IMPACT
        weighted += damage_factor * C.SCORE_WEIGHT_DAMAGE
        weighted += detached_factor * C.SCORE_WEIGHT_DETACHED
        weighted += off_track_factor * C.SCORE_WEIGHT_OFFTRACK
        weighted += stopped_factor * C.SCORE_WEIGHT_STOPPED
        weighted += spin_factor * C.SCORE_WEIGHT_SPIN
        weighted += wheel_lock_factor * C.SCORE_WEIGHT_WHEEL_LOCK
        weighted += blocked_factor * C.SCORE_WEIGHT_TRACK_BLOCKING
        if total_weight > 0.0:
            weighted /= total_weight

        score = weighted * 100.0

        if inc.type == IncidentType.MECHANICAL:
            score = max(score, 45.0)
        if inc.involved_drivers:
            score = max(score, 50.0)

        result.score = max(0.0, min(score, 100.0))

        if inc.type == IncidentType.ACCIDENT and physical_impact:
            if inc.magnitude >= C.IMPACT_SEVERE_MAX:
                result.severity = Severity.CRITICAL
            elif inc.magnitude >= C.IMPACT_MODERATE_MAX:
                result.severity = Severity.SEVERE
            elif inc.magnitude >= C.IMPACT_LIGHT_MAX:
                result.severity = Severity.MODERATE
            else:
                result.severity = Severity.LIGHT
        elif result.score >= C.SCORE_SEVERE_MAX:
            result.severity = Severity.CRITICAL
        elif result.score >= C.SCORE_ACCIDENT_MAX:
            result.severity = Severity.SEVERE
        elif result.score >= C.SCORE_INCIDENT_MAX:
            result.severity = Severity.MODERATE
        else:
            result.severity = Severity.LIGHT

        if inc.type == IncidentType.ACCIDENT:
            if detached_factor:
                result.severity = max(result.severity, Severity.SEVERE)
            elif (spin_factor and IncidentType.DAMAGE in evidence) or (not physical_impact and inc.magnitude >= 0.7):
                result.severity = max(result.severity, Severity.MODERATE)
        result.replay_priority = self.severity_to_priority(
            inc.type, result.severity, bool(inc.involved_drivers))
        return result

    @staticmethod
    def score_label(score: float) -> str:
        if score >= C.SCORE_SEVERE_MAX:
            return "Critical accident"
        if score >= C.SCORE_ACCIDENT_MAX:
            return "Severe accident"
        if score >= C.SCORE_INCIDENT_MAX:
            return "Accident"
        if score >= C.SCORE_MINOR_MAX:
            return "Incident"
        return "Minor event"

    @staticmethod
    def magnitude_to_score(magnitude: float) -> float:
        if magnitude <= 0.0:
            return 0.0
        return _clamp01(magnitude / C.IMPACT_SEVERE_MAX)

    @staticmethod
    def severity_to_priority(type_: IncidentType, sev: Severity, multi_car: bool) -> float:
        if multi_car:
            return C.REPLAY_PRIORITY_MULTICAR

        if type_ == IncidentType.SPIN:
            return C.REPLAY_PRIORITY_SPIN
        if type_ == IncidentType.OFF_TRACK:
            if sev == Severity.SEVERE or sev == Severity.CRITICAL:
                return C.REPLAY_PRIORITY_MAJOR_OFFTRACK
            return C.REPLAY_PRIORITY_OFFTRACK
        if type_ in (IncidentType.MECHANICAL, IncidentType.SLOW_CAR):
            return C.REPLAY_PRIORITY_MECHANICAL
        if type_ == IncidentType.WHEEL_LOCK:
            return C.REPLAY_PRIORITY_WHEEL_LOCK
        if type_ == IncidentType.PIT_STOP:
            return C.REPLAY_PRIORITY_PIT

        if sev == Severity.CRITICAL:
            return C.REPLAY_PRIORITY_CRITICAL
        if sev == Severity.SEVERE:
            return C.REPLAY_PRIORITY_MAJOR
        if sev == Severity.MODERATE:
            return C.REPLAY_PRIORITY_ACCIDENT
        return C.REPLAY_PRIORITY_MINOR
