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
