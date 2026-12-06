"""VE availability is preserved independently of its numeric value."""
import pytest
from models.driver_standing import DriverStanding
from models.race_car import RaceCar
from services.race_data_service import RaceDataService


@pytest.mark.parametrize("fraction,available", [(0.0, False), (0.0, True), (0.63, True)])
def test_virtual_energy_roundtrip(fraction, available):
    standing = DriverStanding(slot_id=4, driver_name="Driver", car_class="GT3",
                             ve_fraction=fraction, ve_available=available)
    car = standing.to_race_car()
    assert car.ve_fraction == fraction
    assert car.ve_available is available
    restored = DriverStanding.from_race_car(car)
    assert restored.ve_fraction == fraction
    assert restored.ve_available is available


def test_virtual_energy_in_place_copy_clears_unavailable():
    old = RaceCar(slot_id=4, driver_name="Driver", car_class_raw="GT3",
                  ve_fraction=0.63, ve_available=True)
    new = RaceCar(slot_id=4, driver_name="Driver", car_class_raw="GT3")
    RaceDataService._copy_car_data(None, old, new)
    assert old.ve_fraction == 0.0
    assert old.ve_available is False


def test_dashboard_energy_columns_and_sort():
    from ui.imgui_dashboard import ImGuiDashboard, STANDINGS_COLS
    labels = [label for label, _ in STANDINGS_COLS]
    assert len(labels) == 16
    assert labels[-2:] == ["Tyre", "VE"]
    row = DriverStanding(slot_id=4, driver_name="Driver", car_class="GT3",
                         ve_fraction=0.0, ve_available=True)
    assert ImGuiDashboard._col_sort_val(None, row, 15) == 0.0
    row.ve_available = False
    assert ImGuiDashboard._col_sort_val(None, row, 15) == -1.0
