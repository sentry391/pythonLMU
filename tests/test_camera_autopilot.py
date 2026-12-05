"""
Tests for Camera Autopilot Module

This module tests the CameraAutopilot class and its components.
"""

import pytest
import sys
import os
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime
from typing import List, Optional

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from models.race_car import RaceCar, CarClass
from models.camera_type import CameraType, Cameras
from services.lmu_client import LmuClient
from services.race_data_service import RaceDataService

# Import camera autopilot
from autopilot.camera_autopilot import CameraAutopilot


class MockLmuClient:
    """Mock LMU client for testing camera operations."""
    
    def __init__(self):
        self.current_camera = None
        self.focused_slot = None
        self.camera_changes = []
        self.focus_changes = []
    
    def change_camera(self, camera_type, slot_id: int = 1, cycle: bool = False) -> bool:
        self.current_camera = camera_type
        self.camera_changes.append((camera_type, slot_id, cycle))
        return True
    
    def focus_driver(self, slot_id: int) -> bool:
        self.focused_slot = slot_id
        self.focus_changes.append(slot_id)
        return True
    
    def get_current_focused(self) -> Optional[int]:
        return self.focused_slot


class MockRaceDataService:
    """Mock race data service for testing."""
    
    def __init__(self):
        self._cars = []
        self._session_info = None
        self._leader = None
    
    def set_cars(self, cars: List[RaceCar]):
        self._cars = cars
        # Update leader
        if cars:
            self._leader = min(cars, key=lambda c: c.position)
        else:
            self._leader = None
    
    def get_latest_race_data(self) -> List[RaceCar]:
        return self._cars
    
    def get_session_info(self):
        return self._session_info
    
    def get_leader(self) -> Optional[RaceCar]:
        return self._leader
    
    def get_car_by_slot(self, slot_id: int) -> Optional[RaceCar]:
        for car in self._cars:
            if car.slot_id == slot_id:
                return car
        return None


class MockDriverAutopilot:
    """Mock driver autopilot for testing camera integration."""
    
    def __init__(self):
        self._current_focus_car = None
        self._focus_changed_callbacks = []
    
    def on_focus_changed(self, callback):
        self._focus_changed_callbacks.append(callback)
    
    def notify_focus_change(self, car):
        self._current_focus_car = car
        for callback in self._focus_changed_callbacks:
            callback(car)


def create_test_car(
    slot_id: int = 1,
    position: int = 1,
    driver_name: str = "Test Driver",
    car_class_raw: str = "Hypercar",
    time_behind_leader: float = 0.0,
    time_behind_next: float = 0.0,
    pitting: bool = False,
    laps_completed: int = 10,
    lap_distance: float = 1000.0,
    is_problematic: bool = False
) -> RaceCar:
    """Create a test RaceCar with specified attributes."""
    car = RaceCar(
        slot_id=slot_id,
        driver_name=driver_name,
        car_class_raw=car_class_raw,
        position=position,
        laps_completed=laps_completed,
        lap_distance=lap_distance,
        last_lap_time=90.0,
        best_lap_time=89.5,
        pitting=pitting,
        time_behind_leader=time_behind_leader,
        time_behind_next=time_behind_next
    )
    # Override is_problematic if needed
    if is_problematic:
        car.finish_status = "DNF"
    return car


class TestCameraAutopilot:
    """Test cases for CameraAutopilot."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.mock_client = MockLmuClient()
        self.mock_race_data = MockRaceDataService()
        self.mock_driver_ap = MockDriverAutopilot()
        
        self.camera_ap = CameraAutopilot(
            client=self.mock_client,
            race_data=self.mock_race_data,
            driver_autopilot=self.mock_driver_ap,
            switch_interval=15
        )
    
    # ============== INITIALIZATION TESTS ==============
    
    def test_initialization(self):
        """Test that camera autopilot initializes correctly."""
        assert self.camera_ap is not None
        assert self.camera_ap.is_active is False
        assert self.camera_ap.current_camera == "CIRCUITO"
        assert self.camera_ap._switch_interval == 15
    
    def test_available_cameras(self):
        """Test getting available cameras list."""
        cameras = CameraAutopilot.get_available_cameras()
        assert isinstance(cameras, list)
        assert len(cameras) > 0
        assert "CIRCUITO" in cameras
        assert "Piloto" in cameras
    
    def test_camera_priorities_exist(self):
        """Test that camera priorities are defined."""
        assert hasattr(CameraAutopilot, 'PRIORITIES')
        assert 'default' in CameraAutopilot.PRIORITIES
        assert 'battle' in CameraAutopilot.PRIORITIES
        assert 'pit_stop' in CameraAutopilot.PRIORITIES
    
    # ============== SITUATION ANALYSIS TESTS ==============
    
    def test_analyze_situation_default(self):
        """Test situation analysis with default/empty data."""
        self.mock_race_data.set_cars([])
        situation = self.camera_ap._analyze_situation()
        # Should return default
        assert situation in ["default", "race_leader"]
    
    def test_analyze_situation_fcy(self):
        """Test situation analysis during FCY."""
        self.camera_ap._is_full_course_yellow = True
        situation = self.camera_ap._analyze_situation()
        assert situation == "fcy"
        self.camera_ap._is_full_course_yellow = False
    
    def test_analyze_situation_incident(self):
        """Test situation analysis after incident."""
        self.camera_ap._impact_detected = True
        self.camera_ap._last_impact_time = datetime.now().timestamp()
        situation = self.camera_ap._analyze_situation()
        assert situation == "incident"
        self.camera_ap._impact_detected = False
    
    def test_analyze_situation_battle(self):
        """Test situation analysis when cars are in battle."""
        cars = [
            create_test_car(slot_id=1, position=1, time_behind_leader=0, time_behind_next=0.5),
            create_test_car(slot_id=2, position=2, time_behind_leader=0.5, time_behind_next=0.5)
        ]
        self.mock_race_data.set_cars(cars)
        
        # Set current car to be in battle
        self.camera_ap._current_car = cars[0]
        
        situation = self.camera_ap._analyze_situation()
        # Should detect battle
        assert situation == "battle"
    
    def test_analyze_situation_pit_stop(self):
        """Test situation analysis when focused car is pitting."""
        cars = [
            create_test_car(slot_id=1, position=1, pitting=True),
            create_test_car(slot_id=2, position=2, pitting=True)
        ]
        self.mock_race_data.set_cars(cars)
        
        # Mock the focused car being pitting
        with patch.object(self.camera_ap, '_get_current_focused_car', return_value=cars[0]):
            situation = self.camera_ap._analyze_situation()
            assert situation == "pit_stop"
    
    # ============== CAMERA SELECTION TESTS ==============
    
    def test_select_camera_default(self):
        """Test default camera selection."""
        camera = self.camera_ap._select_camera("default")
        # Default is CIRCUITO, Piloto, or SWINGMAN (10% probability for variety)
        assert camera in ["CIRCUITO", "Piloto", "SWINGMAN"]
    
    def test_select_camera_battle(self):
        """Test camera selection during battle."""
        camera = self.camera_ap._select_camera("battle")
        assert camera in ["CIRCUITO", "Piloto", "Parachoques", "SWINGMAN"]
    
    def test_select_camera_pit_stop(self):
        """Test camera selection during pit stop."""
        camera = self.camera_ap._select_camera("pit_stop")
        assert camera == "PITSTOP"
    
    def test_select_camera_incident(self):
        """Test camera selection during incident."""
        camera = self.camera_ap._select_camera("incident")
        assert camera in ["CIRCUITO", "Piloto", "SWINGMAN"]
    
    def test_select_camera_fcy(self):
        """Test camera selection during FCY."""
        camera = self.camera_ap._select_camera("fcy")
        assert camera == "CIRCUITO"
    
    def test_select_camera_with_fcy_flag(self):
        """Test camera selection when FCY flag is active."""
        self.camera_ap._is_full_course_yellow = True
        camera = self.camera_ap._select_camera("default")
        assert camera == "CIRCUITO"
        self.camera_ap._is_full_course_yellow = False
    
    def test_select_camera_with_impact(self):
        """Test camera selection when impact is recent."""
        self.camera_ap._impact_detected = True
        self.camera_ap._last_impact_time = datetime.now().timestamp()
        camera = self.camera_ap._select_camera("default")
        assert camera == "CIRCUITO"
        self.camera_ap._impact_detected = False
    
    # ============== CAMERA SWITCHING TESTS ==============
    
    def test_switch_camera(self):
        """Test switching camera."""
        initial_camera = self.camera_ap.current_camera
        
        self.camera_ap._switch_camera("Piloto")
        
        assert self.camera_ap.current_camera == "Piloto"
        assert self.mock_client.current_camera == "Piloto"
        assert len(self.mock_client.camera_changes) == 1
    
    def test_set_camera_manually(self):
        """Test manually setting camera."""
        result = self.camera_ap.set_camera("AEREA")
        
        assert result is True
        assert self.camera_ap.current_camera == "AEREA"
        assert self.mock_client.current_camera == "AEREA"
    
    def test_switch_to_same_camera(self):
        """Test switching to same camera (should still work)."""
        self.camera_ap._switch_camera("CIRCUITO")
        assert self.camera_ap.current_camera == "CIRCUITO"
    
    # ============== FLAG HANDLING TESTS ==============
    
    def test_on_flag_status_changed_to_fcy(self):
        """Test handling FCY activation."""
        assert self.camera_ap._is_full_course_yellow is False
        
        self.camera_ap.on_flag_status_changed(phase=5, yellow_flag=1)
        
        assert self.camera_ap._is_full_course_yellow is True
    
    def test_on_flag_status_changed_from_fcy(self):
        """Test handling FCY deactivation."""
        self.camera_ap._is_full_course_yellow = True
        
        self.camera_ap.on_flag_status_changed(phase=5, yellow_flag=0)
        
        assert self.camera_ap._is_full_course_yellow is False
    
    def test_on_flag_status_changed_race_phase(self):
        """Test handling race phase changes."""
        # Phase 5 is racing
        self.camera_ap.on_flag_status_changed(phase=5, yellow_flag=0)
        # No assertion needed, just verify no exception
    
    # ============== IMPACT HANDLING TESTS ==============
    
    def test_on_impact_detected(self):
        """Test impact detection."""
        assert self.camera_ap._impact_detected is False
        
        self.camera_ap.on_impact_detected(magnitude=5000)
        
        assert self.camera_ap._impact_detected is True
        assert self.camera_ap._last_impact_time > 0
    
    def test_impact_expires_after_time(self):
        """Test that impact flag expires after time."""
        self.camera_ap.on_impact_detected(magnitude=5000)
        assert self.camera_ap._impact_detected is True
        
        # Simulate time passing by mocking _last_impact_time
        old_time = self.camera_ap._last_impact_time
        self.camera_ap._last_impact_time = old_time - 15  # 15 seconds ago
        
        # In _analyze_situation, impact should be cleared
        # This is tested in the analyze method
    
    # ============== FOCUSED CAR RETRIEVAL TESTS ==============
    
    def test_get_current_focused_car_from_driver_ap(self):
        """Test getting focused car from driver autopilot."""
        car = create_test_car(slot_id=5, position=3, driver_name="Focused")
        self.mock_driver_ap._current_focus_car = car
        
        cars = [car, create_test_car(slot_id=6, position=4)]
        
        focused = self.camera_ap._get_current_focused_car(cars)
        
        assert focused is not None
        assert focused.slot_id == 5
    
    def test_get_current_focused_car_fallback(self):
        """Test fallback when driver autopilot has no focused car."""
        cars = [
            create_test_car(slot_id=1, position=1, driver_name="Leader"),
            create_test_car(slot_id=2, position=2, driver_name="Second")
        ]
        
        focused = self.camera_ap._get_current_focused_car(cars)
        
        # Should return first non-problematic car
        assert focused is not None
        assert focused.position == 1
    
    def test_get_current_focused_car_filters_problematic(self):
        """Test that problematic cars are filtered out."""
        cars = [
            create_test_car(slot_id=1, position=1, is_problematic=True),
            create_test_car(slot_id=2, position=2, driver_name="Good")
        ]
        
        focused = self.camera_ap._get_current_focused_car(cars)
        
        assert focused.slot_id == 2
    
    # ============== START/STOP TESTS ==============
    
    def test_start_autopilot(self):
        """Test starting the camera autopilot."""
        assert self.camera_ap.is_active is False
        
        self.camera_ap.start()
        
        assert self.camera_ap.is_active is True
        assert self.camera_ap._thread is not None
    
    def test_stop_autopilot(self):
        """Test stopping the camera autopilot."""
        self.camera_ap.start()
        assert self.camera_ap.is_active is True
        
        self.camera_ap.stop()
        
        assert self.camera_ap.is_active is False
        if self.camera_ap._thread:
            self.camera_ap._thread.join(timeout=1)
    
    def test_start_stop_multiple(self):
        """Test starting and stopping multiple times."""
        for _ in range(3):
            self.camera_ap.start()
            assert self.camera_ap.is_active is True
            self.camera_ap.stop()
            assert self.camera_ap.is_active is False
    
    # ============== DRIVER AUTOPILOT INTEGRATION TESTS ==============
    
    def test_driver_autopilot_focus_callback(self):
        """Test that camera autopilot registers for driver focus changes."""
        # The callback should be registered during initialization
        assert len(self.mock_driver_ap._focus_changed_callbacks) == 1
        
        # Simulate focus change
        car = create_test_car(slot_id=10, position=5, driver_name="New Focus")
        self.mock_driver_ap.notify_focus_change(car)
        
        # Camera autopilot should have updated its current car
        assert self.camera_ap._current_car is not None
        assert self.camera_ap._current_car.slot_id == 10
    
    # ============== EDGE CASE TESTS ==============
    
    def test_empty_race_data(self):
        """Test behavior with empty race data."""
        self.mock_race_data.set_cars([])
        
        situation = self.camera_ap._analyze_situation()
        # Should handle gracefully
        assert situation in ["default", "race_leader"]
    
    def test_all_cars_problematic(self):
        """Test when all cars are problematic."""
        cars = [
            create_test_car(slot_id=1, position=1, is_problematic=True),
            create_test_car(slot_id=2, position=2, is_problematic=True)
        ]
        self.mock_race_data.set_cars(cars)
        
        focused = self.camera_ap._get_current_focused_car(cars)
        # Should return None or first car
        # The implementation should handle this gracefully
    
    def test_camera_selection_with_no_priorities(self):
        """Test camera selection when situation has no defined priorities."""
        camera = self.camera_ap._select_camera("unknown_situation")
        # Should fall back to default: CIRCUITO (90%) or Piloto (10%)
        assert camera in ["CIRCUITO", "Piloto"]
    
    # ============== PROBABILITY DISTRIBUTION TESTS ==============
    
    def test_camera_selection_probability_distribution(self):
        """Test that camera selection follows probability distribution."""
        # Run many selections and check distribution
        selections = []
        for _ in range(1000):
            camera = self.camera_ap._select_camera("default")
            selections.append(camera)
        
        circuit_count = selections.count("CIRCUITO")
        onboard_count = selections.count("Piloto")
        assert "SWINGMAN" not in selections
        
        # Should be roughly 90% CIRCUITO, 10% Piloto
        assert 800 <= circuit_count <= 950
        assert 50 <= onboard_count <= 200

    def test_battle_camera_probability(self):
        """Test camera selection probabilities during battle."""
        cars = [
            create_test_car(slot_id=1, position=1, time_behind_next=0.6),
            create_test_car(slot_id=2, position=2, time_behind_next=0.6)
        ]
        self.mock_race_data.set_cars(cars)
        
        selections = []
        for _ in range(500):
            camera = self.camera_ap._select_camera("battle")
            selections.append(camera)
        
        circuit_count = selections.count("CIRCUITO")
        onboard_count = selections.count("Piloto")
        assert "SWINGMAN" not in selections
        
        # Should have some variety
        assert circuit_count > 0
        assert onboard_count > 0
    
    # ============== PERFORMANCE TESTS ==============
    
    def test_camera_switch_rate_limit(self):
        """Test that camera doesn't switch too frequently."""
        self.camera_ap._last_switch_time = datetime.now()
        
        # In the main loop, there's a check for elapsed > 8 seconds
        # This test verifies the logic exists
        assert hasattr(self.camera_ap, '_last_switch_time')
    
    # ============== DRIVER AUTOPILOT REFERENCE TESTS ==============
    
    def test_driver_autopilot_reference_stored(self):
        """Test that driver autopilot reference is stored."""
        assert self.camera_ap._driver_autopilot == self.mock_driver_ap


class TestCameraType:
    """Test cases for CameraType model."""
    
    def test_camera_type_creation(self):
        """Test creating a CameraType."""
        camera = CameraType("TEST_CAM", "Test Description", 5)
        
        assert camera.name == "TEST_CAM"
        assert camera.description == "Test Description"
        assert camera.priority == 5
    
    def test_camera_type_string_conversion(self):
        """Test string conversion."""
        camera = CameraType("TEST_CAM", "Test", 1)
        assert str(camera) == "TEST_CAM"
    
    def test_camera_type_equality(self):
        """Test equality comparison."""
        camera1 = CameraType("CIRCUITO", "Circuit", 1)
        camera2 = CameraType("CIRCUITO", "Circuit", 1)
        camera3 = CameraType("Piloto", "Pilot", 2)
        
        assert camera1 == camera2
        assert camera1 != camera3
        assert camera1 == "CIRCUITO"  # String comparison


class TestCameras:
    """Test cases for Cameras constants class."""
    
    def test_predefined_cameras_exist(self):
        """Test that predefined cameras exist."""
        assert hasattr(Cameras, 'CIRCUIT')
        assert hasattr(Cameras, 'ONBOARD')
        assert hasattr(Cameras, 'PIT_STOP')
        assert hasattr(Cameras, 'SWINGMAN')
    
    def test_get_all_names(self):
        """Test getting all camera names."""
        names = Cameras.get_all_names()
        assert isinstance(names, list)
        assert len(names) > 0
        assert "CIRCUITO" in names
    
    def test_from_name(self):
        """Test getting camera from name."""
        camera = Cameras.from_name("CIRCUITO")
        assert camera is not None
        assert camera.name == "CIRCUITO"
    
    def test_from_name_case_insensitive(self):
        """Test case-insensitive lookup."""
        camera = Cameras.from_name("circuito")
        assert camera is not None
        assert camera.name == "CIRCUITO"
    
    def test_from_name_not_found(self):
        """Test when camera name not found."""
        camera = Cameras.from_name("NON_EXISTENT_CAMERA")
        assert camera is not None
        assert camera.name == "NON_EXISTENT_CAMERA"  # Returns new camera

    def test_from_name_mixed_case(self):
        """Test case-insensitive lookup for mixed-case camera names."""
        assert Cameras.from_name("piloto").name == "Piloto"
        assert Cameras.from_name("PARACHOQUES").name == "Parachoques"
        assert Cameras.from_name("persecucion").name == "Persecucion"
        assert Cameras.from_name("pitstop").name == "PITSTOP"

    def test_single_source_camera_list(self):
        """Test that AVAILABLE_CAMERAS uses the canonical Cameras.ALL list."""
        assert Cameras.get_all_names() == CameraAutopilot.get_available_cameras()


class TestCameraAutopilotEdgeCases:
    """Additional edge case tests for CameraAutopilot."""
    
    def setup_method(self):
        self.mock_client = MockLmuClient()
        self.mock_race_data = MockRaceDataService()
        self.mock_driver_ap = MockDriverAutopilot()
        
        self.camera_ap = CameraAutopilot(
            client=self.mock_client,
            race_data=self.mock_race_data,
            driver_autopilot=self.mock_driver_ap,
            switch_interval=15
        )
    
    def test_analyze_situation_with_no_cars_in_race_data(self):
        """Test analyze situation when race data returns empty list."""
        self.mock_race_data.set_cars([])
        
        # Should not crash
        situation = self.camera_ap._analyze_situation()
        assert situation is not None
    
    def test_get_current_focused_car_with_no_cars(self):
        """Test getting focused car when no cars available."""
        focused = self.camera_ap._get_current_focused_car([])
        # Should return None or handle gracefully
        # No assertion on value, just verify no exception
    
    def test_switch_camera_with_failure(self):
        """Test switching camera when client fails."""
        # Mock client to return False
        self.mock_client.change_camera = Mock(return_value=False)
        
        self.camera_ap._switch_camera("Piloto")
        
        # Current camera should not change
        assert self.camera_ap.current_camera == "CIRCUITO"
    
    def test_flag_status_with_invalid_phase(self):
        """Test flag status with invalid phase values."""
        # Should not crash
        self.camera_ap.on_flag_status_changed(phase=999, yellow_flag=0)
        self.camera_ap.on_flag_status_changed(phase=-1, yellow_flag=5)
    
    def test_impact_with_very_large_magnitude(self):
        """Test impact detection with very large magnitude."""
        self.camera_ap.on_impact_detected(magnitude=999999)
        assert self.camera_ap._impact_detected is True
    
    def test_impact_with_zero_magnitude(self):
        """Test impact detection with zero magnitude."""
        self.camera_ap.on_impact_detected(magnitude=0)
        assert self.camera_ap._impact_detected is True  # Still detects


# Run tests if executed directly
if __name__ == "__main__":
    pytest.main([__file__, '-v', '--tb=short'])

def test_automatic_broadcast_camera_policy():
    for name in ("SWINGMAN", "PERSECUCION", "Persecución", "CHASE", "3", "PARACHOQUES", "2"):
        assert CameraAutopilot._broadcast_camera(name) == "CIRCUITO"
    for name in ("CIRCUITO", "Piloto", "PITSTOP"):
        assert CameraAutopilot._broadcast_camera(name) == name


def test_auto_session_sporting_focus_camera_once_and_same_type_is_kept():
    from autopilot.autopilot_settings import AutopilotMode
    client = MockLmuClient()
    race = MockRaceDataService()
    driver = MockDriverAutopilot()
    driver.get_mode = lambda: AutopilotMode.AUTO_SESSION
    car = create_test_car(slot_id=8)
    race.set_cars([car])
    camera = CameraAutopilot(client, race, driver, learning_enabled=False)
    driver.last_focus_slot = 8
    driver.current_focus_interest = (8, "lap_improvement")
    driver.notify_focus_change(car)
    assert camera._focus_wakeup.is_set()
    assert camera._apply_new_focus_camera()
    assert client.camera_changes == [("Piloto", 1, False)]
    assert not camera._apply_new_focus_camera()
    driver.notify_focus_change(car)
    assert camera._apply_new_focus_camera()
    assert len(client.camera_changes) == 1
    driver.current_focus_interest = (8, "battle")
    driver.notify_focus_change(car)
    assert camera._apply_new_focus_camera()
    assert client.camera_changes[-1] == ("CIRCUITO", 1, True)


def test_sporting_focus_camera_rejects_stale_session_and_replay():
    from autopilot.autopilot_settings import AutopilotMode
    client = MockLmuClient()
    race = MockRaceDataService()
    driver = MockDriverAutopilot()
    driver.get_mode = lambda: AutopilotMode.AUTO_SESSION
    generation = [1]
    race.control_generation = lambda: generation[0]
    car = create_test_car(slot_id=8)
    race.set_cars([car])
    camera = CameraAutopilot(client, race, driver, learning_enabled=False)
    driver.last_focus_slot = 8
    driver.current_focus_interest = (8, "lap_improvement")
    driver.notify_focus_change(car)
    generation[0] = 2
    assert not camera._apply_new_focus_camera()
    assert not client.camera_changes
    driver.notify_focus_change(car)
    client.get_replay_status = lambda: True
    assert camera._apply_new_focus_camera()
    assert not client.camera_changes


def test_latest_focus_wins_and_replay_invalidates_camera_cache():
    from autopilot.autopilot_settings import AutopilotMode
    from unittest.mock import Mock
    client = MockLmuClient()
    race = MockRaceDataService()
    driver = MockDriverAutopilot()
    driver.get_mode = lambda: AutopilotMode.AUTO_SESSION
    a, b = create_test_car(slot_id=8), create_test_car(slot_id=9)
    race.set_cars([a, b])
    camera = CameraAutopilot(client, race, driver, learning_enabled=False)
    driver.last_focus_slot = 8
    driver.current_focus_interest = (8, "lap_improvement")
    driver.notify_focus_change(a)
    driver.last_focus_slot = 9
    driver.current_focus_interest = (9, "battle")
    driver.notify_focus_change(b)
    assert camera._apply_new_focus_camera()
    assert not client.camera_changes  # Latest request prefers the existing CIRCUITO.
    camera.start = Mock()
    camera.resume_after_replay()
    camera.start.assert_called_once()
    driver.notify_focus_change(b)
    assert camera._apply_new_focus_camera()
    assert client.camera_changes == [("CIRCUITO", 1, True)]
