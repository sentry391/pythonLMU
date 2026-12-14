"""IncidentClassifier (port of broadcast/IncidentClassifier.h/cpp).

The incident system exposes exactly ONE public concept: ACCIDENT, with a
severity of LIGHT/MODERATE/SEVERE/CRITICAL. Everything the detectors produce
(impact, off-track, spin, damage, mechanical, wheel loss, stopped) is treated
as EVIDENCE that decides whether there is an accident and how severe it is.
No other incident type is ever emitted. The recent-impact window and episode
cooldown keep an ongoing incident from being re-emitted every frame.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from incidents import config as C
from incidents.diagnostics import shared_diagnostics
from incidents.models import (DriverInfo, DriverStatus, GameState, Incident,
                              IncidentType, Severity, Vector3, length)
from incidents.score_engine import IncidentScoreEngine


def _has_detached_state(d: DriverInfo) -> bool:
    if d.has_detached_parts:
        return True
    for w in d.wheel_detached:
        if w:
            return True
    return False


def _dent_max_of(d: DriverInfo) -> int:
    return max(d.dent_severity) if d.dent_severity else 0


def _modifier_name(t: IncidentType) -> str:
    names = {
        IncidentType.IMPACT: "Impact",
        IncidentType.OFF_TRACK: "Off-track",
        IncidentType.MECHANICAL: "Mechanical",
        IncidentType.SPIN: "Spin",
        IncidentType.DAMAGE: "Damage",
        IncidentType.STOPPED: "Stopped",
        IncidentType.WHEEL_LOCK: "Wheel-lock",
    }
    return names.get(t, "")


def _primary_rank(t: IncidentType) -> int:
    if t == IncidentType.ACCIDENT:
        return C.PRIMARY_PRIORITY_ACCIDENT
    if t == IncidentType.OFF_TRACK:
        return C.PRIMARY_PRIORITY_OFFTRACK
    if t == IncidentType.MECHANICAL:
        return C.PRIMARY_PRIORITY_MECHANICAL
    return C.PRIMARY_PRIORITY_SPIN


@dataclass
class EmitStamp:
    time: float = 0.0
    rank: int = 0
    impact_et: Optional[float] = None
    recovered: bool = False


class IncidentClassifier:
    def __init__(self) -> None:
        self._last_emit: Dict[int, EmitStamp] = {}
        self._score_engine = IncidentScoreEngine()
        self._damage_baseline = {}
        self._recent_damage = {}
        self._pending_impacts = {}

    def reset(self) -> None:
        self._last_emit.clear()
        self._pending_impacts.clear()
        self._damage_baseline.clear()
        self._recent_damage.clear()

    def reset_driver(self, driver_id: int) -> None:
        self._last_emit.pop(driver_id, None)
        self._pending_impacts.pop(driver_id, None)
        self._damage_baseline.pop(driver_id, None)
        self._recent_damage.pop(driver_id, None)

    def reseed_damage(self) -> None:
        self._pending_impacts.clear()
        self._damage_baseline.clear()
        self._recent_damage.clear()

    def _update_damage(self, state: GameState) -> None:
        active = {d.id for d in state.drivers}
        for slot in list(self._damage_baseline):
            if slot not in active:
                self._damage_baseline.pop(slot, None)
                self._recent_damage.pop(slot, None)
        for d in state.drivers:
            snapshot = (d.damage_accumulated_impact, tuple(d.dent_severity),
                        d.has_detached_parts, tuple(d.wheel_detached))
            previous = self._damage_baseline.get(d.id)
            self._damage_baseline[d.id] = snapshot
            if previous is None or d.is_pitting or d.in_garage_stall or d.pit_state in (2, 3, 4):
                self._recent_damage.pop(d.id, None)
                continue
            delta = max(0.0, snapshot[0] - previous[0])
            dent = any(new >= C.DAMAGE_DENT_SEVERE and new > old
                       for new, old in zip(snapshot[1], previous[1]))
            detached = ((snapshot[2] and not previous[2]) or
                        any(new and not old for new, old in zip(snapshot[3], previous[3])))
            old = self._recent_damage.get(d.id)
            if old and state.game_time - old[0] > C.IMPACT_FRESH_SECONDS:
                self._recent_damage.pop(d.id, None)
                old = None
            if delta > 0 or dent or detached:
                self._recent_damage[d.id] = (
                    state.game_time, delta + (old[1] if old else 0.0),
                    dent or bool(old and old[2]), detached or bool(old and old[3]))

    def process(self, raw: List[Incident], state: GameState) -> List[Incident]:
        out: List[Incident] = []
        drivers: Dict[int, DriverInfo] = {d.id: d for d in state.drivers}
        self._update_damage(state)
        # Track recovery even on frames without new evidence.
        for driver_id in list(self._last_emit):
            d = drivers.get(driver_id)
            if d is not None and d.speed >= 40.0 and d.status == DriverStatus.RUNNING:
                self._last_emit[driver_id].recovered = True
        # Keep rejected impacts briefly, so delayed damage or spin can
        # corroborate them without treating every raw contact as an accident.
        raw = list(raw)
        fresh_slots = {e.driver_id for e in raw if e.type == IncidentType.IMPACT}
        spin_slots = {e.driver_id for e in raw
                      if e.type == IncidentType.SPIN and e.magnitude >= C.SPIN_PRIMARY_MIN_MAGNITUDE}
        stop_slots = {e.driver_id for e in raw if e.type == IncidentType.ACCIDENT}
        for slot, (et, events) in list(self._pending_impacts.items()):
            if (slot not in drivers or slot in fresh_slots
                    or not 0 <= state.game_time-et <= C.IMPACT_FRESH_SECONDS):
                self._pending_impacts.pop(slot, None)
                continue
            damage = self._recent_damage.get(slot)
            if (slot in spin_slots or slot in stop_slots
                    or (damage and damage[0] >= et and (damage[2] or damage[3]))):
                raw.extend(events)
                self._pending_impacts.pop(slot, None)
        if not raw:
            return out

        raw = sorted(raw, key=lambda e: e.driver_id)

        i = 0
        while i < len(raw):
            id_ = raw[i].driver_id
            j = i
            while j < len(raw) and raw[j].driver_id == id_:
                j += 1

            has_impact = False
            has_raw_accident = False
            has_off_track = False
            has_mechanical = False
            has_spin = False
            has_damage = False
            has_stopped = False
            has_wheel_lock = False
            is_car_contact = False
            involved = set()
            physical_impact = False
            heuristic_mag = 0.0
            impact_mag = 0.0
            impact_time = 0.0
            spin_mag = 0.0
            impact_pos = Vector3()
            src: Optional[Incident] = None
            src_type = IncidentType.UNKNOWN

            for k in range(i, j):
                e = raw[k]
                if e.type in (IncidentType.IMPACT, IncidentType.ACCIDENT):
                    has_impact = True
                    if e.involved_drivers:
                        is_car_contact = True
                        involved.update(e.involved_drivers)
                    if e.type == IncidentType.IMPACT:
                        physical_impact = True
                    else:
                        heuristic_mag = max(heuristic_mag, e.magnitude)
                    if e.type == IncidentType.ACCIDENT:
                        has_raw_accident = True
                    if e.type == IncidentType.IMPACT and e.magnitude > impact_mag:
                        impact_mag = e.magnitude
                        if length(e.world_pos) > 0.0:
                            impact_pos = e.world_pos
                    if e.game_time > impact_time:
                        impact_time = e.game_time
                    if e.type == IncidentType.ACCIDENT or \
                            (src_type != IncidentType.ACCIDENT and src is None):
                        src = e
                        src_type = e.type
                elif e.type == IncidentType.OFF_TRACK:
                    has_off_track = True
                    if src is None:
                        src = e
                        src_type = e.type
                elif e.type == IncidentType.MECHANICAL:
                    has_mechanical = True
                    if src is None:
                        src = e
                        src_type = e.type
                elif e.type == IncidentType.SPIN:
                    has_spin = True
                    spin_mag = max(spin_mag, e.magnitude)
                    if src is None:
                        src = e
                        src_type = e.type
                elif e.type == IncidentType.DAMAGE:
                    has_damage = True
                    if src is None:
                        src = e
                        src_type = e.type
                elif e.type == IncidentType.STOPPED:
                    has_stopped = True
                    if src is None:
                        src = e
                        src_type = e.type
                elif e.type == IncidentType.WHEEL_LOCK:
                    has_wheel_lock = True
                    if src is None:
                        src = e
                        src_type = e.type

            d: Optional[DriverInfo] = drivers.get(id_)

            damage = self._recent_damage.get(id_)
            if damage and abs(state.game_time - damage[0]) > C.IMPACT_FRESH_SECONDS:
                damage = None
            damage_delta = damage[1] if damage else 0.0
            new_dent = bool(damage and damage[2])
            detached_state = bool(damage and damage[3])
            strong_damage = damage_delta >= C.ACCIDENT_CORROBORATION_DAMAGE or new_dent
            real_body_damage = new_dent or detached_state
            stopped_state = has_stopped or (d is not None and
                d.speed < C.STOPPED_SPEED and not d.is_pitting and
                d.status == DriverStatus.RUNNING)

            primary = IncidentType.UNKNOWN
            mag = 0.0
            ignore_reason = None

            if has_impact:
                # SDK magnitude and contact multiplicity are not consequences.
                eligible = (has_raw_accident or real_body_damage
                            or (has_spin and spin_mag >= C.SPIN_PRIMARY_MIN_MAGNITUDE))
                if eligible:
                    primary = IncidentType.ACCIDENT
                    mag = impact_mag if physical_impact else heuristic_mag
                else:
                    ignore_reason = "IMPACT_WITHOUT_SIGNIFICANT_CONSEQUENCES"
                    impacts = [e for e in raw[i:j] if e.type == IncidentType.IMPACT]
                    impacts = [e for e in impacts
                               if 0 <= state.game_time-e.game_time <= C.IMPACT_FRESH_SECONDS
                               and (self._last_emit.get(id_) is None
                                    or self._last_emit[id_].impact_et is None
                                    or e.game_time > self._last_emit[id_].impact_et + C.IMPACT_HYSTERESIS_SECONDS)]
                    if impacts:
                        self._pending_impacts[id_] = (max(e.game_time for e in impacts), impacts)
            elif real_body_damage and (has_off_track or has_stopped or
                    (has_spin and spin_mag >= C.SPIN_PRIMARY_MIN_MAGNITUDE)):
                # Independent physical corroboration when LMU supplies no impact ET.
                primary = IncidentType.ACCIDENT
                mag = max(spin_mag, 0.7)
                shared_diagnostics().record('accident_fallback', slot=id_,
                    game_time=state.game_time, new_dent=new_dent, new_detached=detached_state,
                    evidence=[e.type.name for e in raw[i:j]])

            if primary == IncidentType.UNKNOWN:
                if ignore_reason is None:
                    if has_off_track:
                        ignore_reason = "OFFTRACK_WITHOUT_IMPACT"
                    elif has_mechanical:
                        ignore_reason = "MECHANICAL_WITHOUT_IMPACT"
                    elif has_spin:
                        ignore_reason = "SPIN_WITHOUT_IMPACT"
                    elif has_stopped:
                        ignore_reason = "STOPPED_WITHOUT_IMPACT"
                    else:
                        ignore_reason = "NO_PRIMARY_EVENT"
                shared_diagnostics().record("classifier_rejected", slot=id_,
                    game_time=state.game_time, reason=ignore_reason,
                    impact_magnitude=impact_mag, evidence=[e.type.name for e in raw[i:j]])
                i = j
                continue

            rank = _primary_rank(primary)
            stamp = self._last_emit.get(id_)
            # A stationary/slow car with old damage is not a new accident.
            # A fresh physical impact is still eligible (including secondary collisions).
            impact_et = max((e.game_time for e in raw[i:j]
                             if e.type == IncidentType.IMPACT), default=None)
            if stamp is not None and not stamp.recovered:
                fresh_impact = impact_et is not None and (
                    impact_et > stamp.time + C.IMPACT_HYSTERESIS_SECONDS
                    if stamp.impact_et is None else
                    impact_et > stamp.impact_et + C.IMPACT_HYSTERESIS_SECONDS)
                if not fresh_impact:
                    i = j
                    continue
            if (stamp is not None and impact_et is not None and
                    stamp.impact_et is not None and
                    impact_et <= stamp.impact_et + C.IMPACT_HYSTERESIS_SECONDS):
                i = j
                continue
            if stamp is not None and \
                    (state.game_time - stamp.time) < C.EPISODE_MIN_INTERVAL and \
                    rank >= stamp.rank:
                i = j
                continue

            inc = Incident()
            inc.type = primary
            inc.driver_id = id_
            inc.game_time = impact_time if impact_time > 0.0 else (src.game_time if src else state.game_time)
            inc.magnitude = mag
            inc.active = True
            inc.involved_drivers = sorted(involved - {id_})
            if length(impact_pos) > 0.0:
                inc.world_pos = impact_pos
            elif d is not None:
                inc.world_pos = d.world_pos
            elif src is not None:
                inc.world_pos = src.world_pos

            if physical_impact:
                inc.modifiers.append(IncidentType.IMPACT)
            if has_off_track:
                inc.modifiers.append(IncidentType.OFF_TRACK)
            if has_mechanical:
                inc.modifiers.append(IncidentType.MECHANICAL)
            if has_spin:
                inc.modifiers.append(IncidentType.SPIN)
            if strong_damage or detached_state:
                inc.modifiers.append(IncidentType.DAMAGE)
            if detached_state and IncidentType.DAMAGE not in inc.modifiers:
                inc.modifiers.append(IncidentType.DAMAGE)
            if has_stopped:
                inc.modifiers.append(IncidentType.STOPPED)
            if has_wheel_lock:
                inc.modifiers.append(IncidentType.WHEEL_LOCK)

            desc = "Accident"
            if physical_impact:
                desc += f" (SDK magnitude {impact_mag:.1f})"
            if inc.modifiers:
                desc += " +"
                for m in inc.modifiers:
                    desc += f" {_modifier_name(m)}"
            inc.description = desc

            res = self._score_engine.evaluate(inc, d, state,
                                              damage_delta=damage_delta,
                                              new_detached=detached_state,
                                              physical_impact=physical_impact)
            from incidents.consequence_severity import assess_physical_severity
            proposed, reasons = assess_physical_severity(
                new_dent=new_dent, new_detached=detached_state,
                damage_delta=damage_delta, spin=spin_mag >= C.SPIN_PRIMARY_MIN_MAGNITUDE,
                off_track=has_off_track, stopped=has_stopped,
                driver_available=d is not None, damage_observed=damage is not None)
            shared_diagnostics().record(
                "severity_shadow", slot=id_, game_time=state.game_time,
                event_time=inc.game_time, legacy_severity=res.severity.name,
                proposed_severity=proposed, reasons=reasons,
                impact_magnitude=impact_mag if physical_impact else None,
                new_dent=new_dent, new_detached=detached_state,
                damage_delta=damage_delta, spin_magnitude=spin_mag,
                off_track=has_off_track, stopped=has_stopped,
                speed=d.speed if d is not None else None,
                involved_slots=list(inc.involved_drivers), mode="shadow")
            self._recent_damage.pop(id_, None)
            inc.score = res.score
            # Do not let an uncalibrated SDK magnitude determine public severity.
            # Critical needs richer post-event evidence; reserve it for a future
            # independently verified consequence policy.
            inc.severity = (Severity.SEVERE if detached_state or
                            (new_dent and (has_raw_accident or spin_mag >= C.SPIN_PRIMARY_MIN_MAGNITUDE))
                            else Severity.MODERATE)
            inc.replay_priority = self._score_engine.severity_to_priority(
                inc.type, inc.severity, bool(inc.involved_drivers))
            shared_diagnostics().record("severity_applied", slot=id_,
                game_time=state.game_time, event_time=inc.game_time,
                legacy_severity=res.severity.name, severity=inc.severity.name,
                new_dent=new_dent, new_detached=detached_state,
                sudden_stop=has_raw_accident, spin_magnitude=spin_mag)

            self._last_emit[id_] = EmitStamp(state.game_time, rank, impact_et)
            out.append(inc)
            i = j

        return out
