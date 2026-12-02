"""Tests for the incident detection engine.

Covers the mLastImpactMagnitude / mDentSeverity based detectors
(ImpactDetector, DamageDetector) and the freshness semantics of
DriverInfo.has_impact plus the mLastImpactPos mapping done by the
shared-memory reader.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import pytest

from incidents import config as C
from incidents.car_history import CarHistory
from incidents.detectors import DamageDetector, ImpactDetector
from incidents.models import (DriverInfo, GameState, IncidentType, RacePhase,
                              Severity, SurfaceType, Vector3)
from sharedmemory.lmu_shared_memory_reader import (LMUSharedMemoryReader,
                                                   ScoringInfo,
                                                   VehicleScoringData,
                                                   VehicleTelemetryData)


def _driver(**kwargs) -> DriverInfo:
    d = DriverInfo()
    d.id = 1
    d.speed = 150.0
    d.status = 0
    for k, v in kwargs.items():
        setattr(d, k, v)
    return d


def _state(game_time: float = 100.0) -> GameState:
    state = GameState()
    state.game_time = game_time
    state.game_phase = C.GREEN_FLAG_PHASE
    return state


# ---------------------------------------------------------------------------
# ImpactDetector
# ---------------------------------------------------------------------------

class TestImpactDetector:

    def test_below_min_magnitude_ignored(self):
        det = ImpactDetector()
        d = _driver(has_impact=True, last_impact_magnitude=0.05,
                    last_impact_et=12.0)
        hist = CarHistory(last_incident_time=-999.0)
        assert det.detect(1, d, hist, _state(12.5)) is None

    def test_no_impact_frame_ignored(self):
        det = ImpactDetector()
        d = _driver(has_impact=False, last_impact_magnitude=1.0,
                    last_impact_et=12.0)
        assert det.detect(1, d, CarHistory(), _state(12.5)) is None

    def test_severity_classification(self):
        # RAW scale (mLastImpactMagnitude): light tap ~2, hard hit >100.
        cases = [
            (2.12, Severity.LIGHT),
            (20.0, Severity.MODERATE),
            (100.0, Severity.SEVERE),
            (543.38, Severity.CRITICAL),
        ]
        for mag, expected in cases:
            det = ImpactDetector()
            d = _driver(has_impact=True, last_impact_magnitude=mag,
                        last_impact_et=12.0)
            inc = det.detect(1, d, CarHistory(), _state(12.5))
            assert inc is not None
            assert inc.type == IncidentType.IMPACT
            assert inc.severity == expected

    def test_world_pos_from_last_impact_pos(self):
        det = ImpactDetector()
        d = _driver(has_impact=True, last_impact_magnitude=1.5,
                    last_impact_et=12.0, last_impact_pos=Vector3(1.0, 2.0, 3.0))
        inc = det.detect(1, d, CarHistory(), _state(12.5))
        assert inc is not None
        assert inc.world_pos == Vector3(1.0, 2.0, 3.0)

    def test_game_time_uses_impact_et(self):
        det = ImpactDetector()
        d = _driver(has_impact=True, last_impact_magnitude=1.5,
                    last_impact_et=12.0)
        inc = det.detect(1, d, CarHistory(), _state(12.5))
        assert inc is not None
        assert inc.game_time == 12.0

    def test_hysteresis_deduplicates_same_et(self):
        det = ImpactDetector()
        d = _driver(has_impact=True, last_impact_magnitude=1.5,
                    last_impact_et=12.0)
        hist = CarHistory(last_incident_time=-999.0)
        assert det.detect(1, d, hist, _state(12.5)) is not None
        assert det.detect(1, d, hist, _state(12.6)) is None

    def test_new_et_reported_again(self):
        det = ImpactDetector()
        d = _driver(has_impact=True, last_impact_magnitude=1.5,
                    last_impact_et=12.0)
        hist = CarHistory(last_incident_time=-999.0)
        assert det.detect(1, d, hist, _state(12.5)) is not None
        d.last_impact_et = 14.0
        assert det.detect(1, d, hist, _state(14.2)) is not None


# ---------------------------------------------------------------------------
# DamageDetector
# ---------------------------------------------------------------------------

class TestDamageDetector:

    def test_low_dent_no_incident(self):
        det = DamageDetector()
        d = _driver(dent_severity=[0] * 8, has_detached_parts=False)
        assert det.detect(1, d, CarHistory(), _state()) is None

    def test_single_zone_is_light(self):
        det = DamageDetector()
        d = _driver(dent_severity=[2, 0, 0, 0, 0, 0, 0, 0],
                    has_detached_parts=False)
        inc = det.detect(1, d, CarHistory(), _state())
        assert inc is not None
        assert inc.type == IncidentType.DAMAGE
        assert inc.severity == Severity.LIGHT
        assert inc.description == "Structural damage"

    def test_three_zones_is_moderate(self):
        det = DamageDetector()
        dent = [3, 3, 3, 0, 0, 0, 0, 0]
        d = _driver(dent_severity=dent, has_detached_parts=False)
        inc = det.detect(1, d, CarHistory(), _state())
        assert inc is not None
        assert inc.severity == Severity.MODERATE
        assert inc.description == "Structural damage (3 zones)"

    def test_five_zones_is_severe(self):
        det = DamageDetector()
        dent = [3, 3, 3, 3, 3, 0, 0, 0]
        d = _driver(dent_severity=dent, has_detached_parts=False)
        inc = det.detect(1, d, CarHistory(), _state())
        assert inc is not None
        assert inc.severity == Severity.SEVERE

    def test_detached_parts_is_severe(self):
        det = DamageDetector()
        d = _driver(dent_severity=[1, 0, 0, 0, 0, 0, 0, 0],
                    has_detached_parts=True)
        inc = det.detect(1, d, CarHistory(), _state())
        assert inc is not None
        assert inc.severity == Severity.SEVERE
        assert "Detached part" in inc.description

    def test_detached_wheel_is_severe(self):
        det = DamageDetector()
        d = _driver(dent_severity=[1, 0, 0, 0, 0, 0, 0, 0],
                    has_detached_parts=False, wheel_detached=[False, True,
                                                              False, False])
        inc = det.detect(1, d, CarHistory(), _state())
        assert inc is not None
        assert inc.severity == Severity.SEVERE

    def test_debounce_seconds(self):
        det = DamageDetector()
        d = _driver(dent_severity=[5, 5, 5, 5, 5, 0, 0, 0],
                    has_detached_parts=False)
        hist = CarHistory()
        assert det.detect(1, d, hist, _state(100.0)) is not None
        assert det.detect(1, d, hist, _state(101.0)) is None
        assert det.detect(1, d, hist, _state(103.0)) is not None


# ---------------------------------------------------------------------------
# Shared-memory reader mapping / freshness
# ---------------------------------------------------------------------------

class TestReaderImpactMapping:

    @pytest.fixture
    def reader(self):
        return LMUSharedMemoryReader()

    def _build(self, reader, tv: VehicleTelemetryData,
               game_time: float) -> DriverInfo:
        sc = VehicleScoringData(slot_id=1, driver_name="A",
                                vehicle_class="Hypercar", position=1,
                                speed=150.0, laps_completed=1)
        si = ScoringInfo(current_et=game_time, game_phase=5)
        state = reader.build_game_state({1: sc}, si, {1: tv})
        return state.drivers[0]

    def test_last_impact_pos_mapped(self, reader):
        tv = VehicleTelemetryData(slot_id=1, last_impact_time=10.0,
                                  last_impact_magnitude=0.8,
                                  last_impact_pos=Vector3(1.0, 2.0, 3.0))
        d = self._build(reader, tv, 11.0)
        assert d.last_impact_pos == Vector3(1.0, 2.0, 3.0)

    def test_has_impact_fresh(self, reader):
        tv = VehicleTelemetryData(slot_id=1, last_impact_time=99.5,
                                  last_impact_magnitude=0.8)
        d = self._build(reader, tv, 100.0)
        assert d.has_impact is True

    def test_has_impact_stale(self, reader):
        tv = VehicleTelemetryData(slot_id=1, last_impact_time=50.0,
                                  last_impact_magnitude=0.8)
        d = self._build(reader, tv, 100.0)
        assert d.has_impact is False

    def test_has_impact_no_impact_yet(self, reader):
        tv = VehicleTelemetryData(slot_id=1, last_impact_time=0.0,
                                  last_impact_magnitude=0.0)
        d = self._build(reader, tv, 100.0)
        assert d.has_impact is False

    def test_damage_scaling(self, reader):
        # mDentSeverity is 0..2 per InternalsPlugin.hpp (0=none, 1=some, 2=more).
        tv = VehicleTelemetryData(
            slot_id=1,
            dent_severity=[2] * 8,
            has_detached_parts=False,
            last_impact_time=10.0,
        )
        d = self._build(reader, tv, 11.0)
        assert d.damage_max_impact == pytest.approx(1.0)
        assert d.damage_accumulated_impact == pytest.approx(1.0)

    def test_dent_severity_mapped(self, reader):
        tv = VehicleTelemetryData(slot_id=1, dent_severity=[2, 0, 4, 0, 0,
                                                            0, 0, 0])
        d = self._build(reader, tv, 11.0)
        assert list(d.dent_severity) == [2, 0, 4, 0, 0, 0, 0, 0]

    # -- Regression: axis convention (docs/InternalsPlugin.hpp, lines 184-260) --

    def test_axis_mapping_rfactor_convention(self, reader):
        # +x = left (lateral), +y = up (vertical), +z = back (longitudinal).
        tv = VehicleTelemetryData(
            slot_id=1,
            gx=2.0 * 9.81,   # lateral
            gy=0.0,
            gz=-9.81,        # longitudinal (braking)
            local_rot_x=0.1,
            local_rot_y=0.5,  # yaw rate
            local_rot_z=-0.3,
        )
        d = self._build(reader, tv, 11.0)
        assert d.g_force_lat == pytest.approx(2.0)    # from gx
        assert d.g_force_long == pytest.approx(-1.0)  # from gz
        assert d.yaw_rate == pytest.approx(0.5)       # from local_rot_y
        # Full local rotation vector must be preserved (old code dropped it).
        assert d.local_rot == Vector3(0.1, 0.5, -0.3)
        assert d.local_rot_accel == Vector3(
            tv.local_rot_accel_x, tv.local_rot_accel_y, tv.local_rot_accel_z)

    def test_heading_from_orientation_matrix(self, reader):
        # Car facing world +X: forward = -row2 of mOri (local -z in world).
        # forward_world = (-ori_xz, -ori_yz, -ori_zz) = (1, 0, 0).
        tv = VehicleTelemetryData(slot_id=1, ori_xz=-1.0, ori_zz=0.0)
        d = self._build(reader, tv, 11.0)
        assert d.yaw == pytest.approx(math.pi / 2.0)
        assert d.pitch == pytest.approx(0.0)
        assert d.roll == pytest.approx(0.0)

    def test_heading_survives_pitch_bank(self, reader):
        # Pure pitch (nose up) must not leak into yaw: forward world = (0, +y, z).
        tv = VehicleTelemetryData(slot_id=1, ori_yz=1.0, ori_zz=-1.0)
        d = self._build(reader, tv, 11.0)
        assert d.yaw == pytest.approx(0.0)  # ori_xz = 0 -> atan2(0, 1)
        assert d.pitch == pytest.approx(-math.pi / 2.0)

    def test_race_phase_negative_remaining_not_closing(self, reader):
        info = ScoringInfo(current_et=4000.0, end_et=3600.0,
                           session_time_remaining=10.0, game_phase=5)
        assert reader._race_phase(info) == RacePhase.MID_RACE

    def test_race_phase_closing_inside_window(self, reader):
        info = ScoringInfo(current_et=3550.0, end_et=3600.0,
                           session_time_remaining=10.0, game_phase=5)
        assert reader._race_phase(info) == RacePhase.CLOSING_LAPS

    def test_class_position_unset_not_leader(self, reader):
        from incidents.models import Category
        d = self._build(reader, VehicleTelemetryData(slot_id=1), 11.0)
        peer = DriverInfo(); peer.id = 2; peer.position = 0
        peer.category = d.category
        # position 0 (unset) must sort behind classified cars, not become leader.
        assert reader._class_position(peer, [d, peer]) == 2

    # -- Regression: impact magnitude change detection (!= instead of >) --

    def test_smaller_second_impact_still_detected(self, reader):
        reader._impact_cooldown = 0.0
        tv = VehicleTelemetryData(slot_id=1, last_impact_magnitude=543.0)
        reader._last_telemetry = {1: tv}
        first = reader.check_impacts()
        assert any(i["magnitude"] == 543.0 for i in first)
        tv.last_impact_magnitude = 5.0
        second = reader.check_impacts()
        assert any(i["magnitude"] == 5.0 for i in second)

    def test_dent_severity_mapped(self, reader):
        tv = VehicleTelemetryData(slot_id=1, dent_severity=[2, 0, 4, 0, 0,
                                                            0, 0, 0])
        d = self._build(reader, tv, 11.0)
        assert list(d.dent_severity) == [2, 0, 4, 0, 0, 0, 0, 0]