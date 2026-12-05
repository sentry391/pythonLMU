"""Regression coverage for live telemetry, editorial gates and settings."""
from unittest.mock import Mock, patch
from types import SimpleNamespace

from autopilot.race_monitors import FuelMonitor
from autopilot.driver_autopilot import DriverAutopilot
from incidents.models import DriverInfo, GameState
from models.driver_standing import DriverStanding
from services.race_data_service import RaceDataService
from services.settings_service import SettingsService


def test_unknown_consumption_does_not_trigger_half_tank_warning():
    monitor = FuelMonitor()
    driver = DriverInfo(id=2, fuel_liters=50, fuel_capacity=100)
    state = GameState(drivers=[driver])
    assert monitor.analyze(state) == []
    assert not monitor.get_snapshot(driver, state).is_critical


def test_missing_capacity_and_pit_data_do_not_trigger_fuel_warning():
    monitor = FuelMonitor()
    driver = DriverInfo(id=2, fuel_liters=1, fuel_capacity=0)
    state = GameState(drivers=[driver])
    assert monitor.analyze(state) == []
    driver.fuel_capacity = 100
    driver.is_pitting = True
    assert monitor.analyze(state) == []
    driver.is_pitting = False
    assert len(monitor.analyze(state)) == 1


def test_consumption_requires_two_lap_boundaries():
    monitor = FuelMonitor()
    driver = DriverInfo(id=2, fuel_liters=50, fuel_capacity=100, laps_completed=4)
    state = GameState(drivers=[driver])
    monitor.analyze(state)
    driver.laps_completed = 5
    driver.fuel_liters = 48
    monitor.analyze(state)
    assert monitor.get_snapshot(driver, state).consumption_per_lap == 0
    driver.laps_completed = 6
    driver.fuel_liters = 44
    monitor.analyze(state)
    assert monitor.get_snapshot(driver, state).consumption_per_lap == 4


def test_secondary_event_cannot_focus_when_disabled():
    pilot = SimpleNamespace(_active=False, _accident_autofocus_enabled=True,
                            _focus_on_car=Mock())
    DriverAutopilot._autofocus_violator(pilot, 3)
    pilot._focus_on_car.assert_not_called()


def test_secondary_event_respects_protected_shot():
    pilot = SimpleNamespace(_active=True, _accident_autofocus_enabled=True,
                            _impact_detected=False, _focus_on_car=Mock(),
                            _automatic_control_allowed=lambda: True,
                            sporting_replay_protection_remaining=lambda: 8)
    DriverAutopilot._autofocus_violator(pilot, 3)
    pilot._focus_on_car.assert_not_called()


def test_dorsal_does_not_use_model_year():
    assert DriverStanding(vehicle_name="2026 Porsche #51").display_car_number == "51"
    assert DriverStanding(vehicle_name="2026 Porsche", car_number=12).display_car_number == "12"
    assert DriverStanding(vehicle_name="2026 Porsche").display_car_number == "—"


def test_cached_standings_refresh_energy_and_class_gap():
    old = DriverStanding(slot_id=2, car_number="12", fuel_available=True)
    new = DriverStanding(slot_id=2, car_number="51", ve_fraction=0.6,
                         time_behind_class_leader=3.5, laps_behind_leader=1)
    RaceDataService._copy_standing_data(None, old, new)
    assert old.display_car_number == "51"
    assert not old.fuel_available
    assert old.ve_fraction == 0.6
    assert old.time_behind_class_leader == 3.5
    old.position = 2
    assert old.time_behind_leader_formatted == "+1L"


def test_identical_settings_do_not_replace_file(tmp_path):
    settings = SettingsService(str(tmp_path / "settings.json"))
    settings.save()
    with patch("services.settings_service.os.replace") as replace:
        settings.save()
        replace.assert_not_called()


def test_dashboard_shm_fallback_preserves_rest_and_recovers_telemetry():
    from main_imgui import BroadcastBackend
    original = DriverStanding(slot_id=7, driver_name="Driver", laps_completed=4,
                              position=2, best_lap_time=100, fuel_fraction=0.0,
                              fuel_available=True)
    sample = (100.0, {7: ("Driver", 4, 3.2, 1.5, 101.0, 99.0,
                           40.0, 80.0, 75.0, "Medium", "Hard")})
    row = BroadcastBackend._merge_scoring_fallback([original], sample, 100.5)[0]
    assert row.best_lap_time == 100
    assert row.time_behind_leader == 3.2
    assert row.fuel_fraction == 0.5 and row.fuel_available
    assert row.battery_percent == 75 and row.battery_available
    assert row.tire_compound_name_front == "Medium"
    assert row.tire_compound_name_rear == "Hard"
    assert original.fuel_fraction == 0
    assert original.tire_compound_name_front == ""


def test_dashboard_shm_fallback_rejects_wrong_driver_stale_clock_and_invalid_values():
    from main_imgui import BroadcastBackend
    original = DriverStanding(slot_id=7, driver_name="Driver", laps_completed=4)
    for timestamp, name, laps in ((100.0, "Other", 4), (90.0, "Driver", 4),
                                  (100.0, "Driver", 3)):
        sample = (timestamp, {7: (name, laps, 3.0, 2.0, 101.0, 100.0,
                                   40.0, 80.0, 75.0, "Medium", "Hard")})
        assert BroadcastBackend._merge_scoring_fallback([original], sample, 100.0)[0] is original
    invalid = (100.0, {7: ("Driver", 4, 0, 0, 0, 0, 90, 80, 110, "unknown", "?")})
    row = BroadcastBackend._merge_scoring_fallback([original], invalid, 100.0)[0]
    assert not row.fuel_available
    assert not row.battery_available
    assert not row.tire_compound_name_front
    assert not row.tire_compound_name_rear


def test_timed_session_scores_relative_pace_and_improving_laps():
    from models.race_car import RaceCar
    cars = [
        RaceCar(slot_id=1, car_class_raw="Hypercar", best_lap_time=100, speed=200),
        RaceCar(slot_id=2, car_class_raw="GT3", best_lap_time=120, speed=180),
        RaceCar(slot_id=3, car_class_raw="GT3", best_lap_time=121, speed=180,
                estimated_lap_time=119, current_sector_time_1=30, time_into_lap=35),
        RaceCar(slot_id=4, car_class_raw="Hypercar", best_lap_time=99, speed=0),
    ]
    scores = DriverAutopilot._timed_session_candidates(cars)
    assert scores[0].slot_id == 3
    assert {c.slot_id for c in scores} == {1, 2, 3}
    assert next(c.score for c in scores if c.slot_id == 2) >= next(c.score for c in scores if c.slot_id == 1)
