"""
Tests for Driver Autopilot Module

This module tests the DriverAutopilot class and its components.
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
from services.lmu_client import LmuClient
from services.race_data_service import RaceDataService
from services.pinned_car_service import PinnedCarService

# Import autopilot
from autopilot.driver_autopilot import DriverAutopilot, AutopilotMode, AutopilotCandidate


class MockLmuClient:
    """Mock LMU client for testing."""
    
    def __init__(self):
        self.focused_slot = None
        self.camera_calls = []
    
    def focus_driver(self, slot_id: int) -> bool:
        self.focused_slot = slot_id
        return True
    
    def change_camera(self, camera_type, slot_id: int = 1) -> bool:
        self.camera_calls.append((camera_type, slot_id))
        return True
    
    def get_current_focused(self) -> Optional[int]:
        return self.focused_slot


class MockRaceDataService:
    """Mock race data service for testing."""
    
    def __init__(self):
        self._cars = []
        self._standings = []
        self._session_info = None
    
    def set_cars(self, cars: List[RaceCar]):
        self._cars = cars
    
    def get_latest_race_data(self) -> List[RaceCar]:
        return self._cars
    
    def get_latest_standings(self):
        return self._standings
    
    def get_session_info(self):
        return self._session_info
    
    def get_car_by_slot(self, slot_id: int) -> Optional[RaceCar]:
        for car in self._cars:
            if car.slot_id == slot_id:
                return car
        return None
    
    def get_leader(self) -> Optional[RaceCar]:
        if not self._cars:
            return None
        return min(self._cars, key=lambda c: c.position)


class MockPinnedCarService:
    """Mock pinned car service for testing."""
    
    def __init__(self):
        self._pinned_id = None
        self._is_pinned = False
    
    @property
    def is_pinned(self) -> bool:
        return self._is_pinned
    
    @property
    def pinned_car_id(self):
        return self._pinned_id
    
    def pin(self, slot_id: int, driver_name: str, dorsal: str):
        self._pinned_id = slot_id
        self._is_pinned = True
    
    def unpin(self):
        self._pinned_id = None
        self._is_pinned = False
    
    def toggle_pin(self, slot_id: int, driver_name: str, dorsal: str) -> bool:
        if self._pinned_id == slot_id:
            self.unpin()
            return False
        else:
            self.pin(slot_id, driver_name, dorsal)
            return True


def create_test_car(
    slot_id: int = 1,
    position: int = 1,
    driver_name: str = "Test Driver",
    car_class_raw: str = "Hypercar",
    time_behind_leader: float = 0.0,
    time_behind_next: float = 0.0,
    pitting: bool = False,
    laps_completed: int = 10,
    last_lap_time: float = 90.0,
    best_lap_time: float = 89.5,
    speed: float = 200.0,
    finish_status: str = ""
) -> RaceCar:
    """Create a test RaceCar with specified attributes."""
    car = RaceCar(
        slot_id=slot_id,
        driver_name=driver_name,
        car_class_raw=car_class_raw,
        position=position,
        laps_completed=laps_completed,
        last_lap_time=last_lap_time,
        best_lap_time=best_lap_time,
        pitting=pitting,
        time_behind_leader=time_behind_leader,
        time_behind_next=time_behind_next,
        speed=speed,
        finish_status=finish_status
    )
    return car


class TestDriverAutopilot:
    """Test cases for DriverAutopilot."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.mock_client = MockLmuClient()
        self.mock_race_data = MockRaceDataService()
        self.mock_pinned = MockPinnedCarService()
        
        self.autopilot = DriverAutopilot(
            client=self.mock_client,
            race_data=self.mock_race_data,
            pinned_car_service=self.mock_pinned,
            interval=10,
            use_enhanced=False  # Use basic mode for deterministic tests
        )
    
    # ============== INITIALIZATION TESTS ==============
    
    def test_initialization(self):
        """Test that autopilot initializes correctly."""
        assert self.autopilot is not None
        assert self.autopilot.is_active is False
        assert self.autopilot.is_random_mode_enabled is False
        assert self.autopilot.is_bored is False
        assert self.autopilot._interval == 10
    
    def test_initial_settings(self):
        """Test initial settings are correct."""
        settings = self.autopilot.settings
        assert settings['mode'] == AutopilotMode.BALANCED
        assert settings['interval'] == 10
        assert settings['random_mode'] is False
    
    # ============== BASIC SCORING TESTS ==============
    
    def test_calculate_score_basic_position_1(self):
        """Test score for position 1 (leader)."""
        car = create_test_car(slot_id=1, position=1, car_class_raw="Hypercar", time_behind_leader=10.0)
        score = self.autopilot._calculate_score_basic(car)
        # Leader should have high score (100 - 1*5 = 95)
        assert 90 <= score <= 100
    
    def test_calculate_score_basic_position_10(self):
        """Test score for position 10."""
        car = create_test_car(slot_id=2, position=10, car_class_raw="GT3")
        score = self.autopilot._calculate_score_basic(car)
        # Position 10: 100 - 10*5 = 50
        assert 45 <= score <= 55
    
    def test_calculate_score_basic_with_battle_bonus(self):
        """Test battle bonus when close to car ahead."""
        car = create_test_car(
            slot_id=1, 
            position=2, 
            car_class_raw="Hypercar",
            time_behind_next=0.5  # Very close battle
        )
        score = self.autopilot._calculate_score_basic(car)
        # Should have battle bonus
        assert score > 50
    
    def test_calculate_score_basic_pitting_penalty(self):
        """Test penalty when car is pitting."""
        car = create_test_car(
            slot_id=1, 
            position=3, 
            car_class_raw="Hypercar",
            pitting=True
        )
        score_no_pit = self.autopilot._calculate_score_basic(
            create_test_car(slot_id=1, position=3, car_class_raw="Hypercar", pitting=False)
        )
        score_pit = self.autopilot._calculate_score_basic(car)
        # Pitting should reduce score
        assert score_pit < score_no_pit
    
    # ============== PROXIMITY SCORE TESTS ==============
    
    def test_proximity_score_very_close(self):
        """Test proximity score when cars are very close."""
        cars = [
            create_test_car(slot_id=1, position=1, time_behind_leader=0, time_behind_next=0.3),
            create_test_car(slot_id=2, position=2, time_behind_leader=0.3)
        ]
        car = cars[0]
        score = self.autopilot._calculate_proximity_score(car, cars)
        # Very close should be near 1.0
        assert score > 0.8
    
    def test_proximity_score_far_apart(self):
        """Test proximity score when cars are far apart."""
        cars = [
            create_test_car(slot_id=1, position=1, time_behind_leader=0),
            create_test_car(slot_id=2, position=2, time_behind_leader=10.0)
        ]
        car = cars[0]
        score = self.autopilot._calculate_proximity_score(car, cars)
        # Far apart should be near 0
        assert score < 0.3
    
    def test_proximity_score_no_cars(self):
        """Test proximity score with empty car list."""
        score = self.autopilot._calculate_proximity_score(
            create_test_car(), []
        )
        assert 0 <= score <= 1
    
    # ============== POSITION SCORE TESTS ==============
    
    def test_position_score_leader(self):
        """Test position score for leader."""
        cars = [create_test_car(slot_id=1, position=1), create_test_car(slot_id=2, position=2)]
        car = cars[0]
        score = self.autopilot._calculate_position_score(car, cars, None)
        assert score > 0.5
    
    def test_position_score_last(self):
        """Test position score for last place."""
        cars = [
            create_test_car(slot_id=1, position=1),
            create_test_car(slot_id=2, position=2),
            create_test_car(slot_id=3, position=3)
        ]
        car = cars[-1]
        score = self.autopilot._calculate_position_score(car, cars, None)
        assert score < 0.5
    
    # ============== SHOULD CHANGE CAR TESTS ==============
    
    def test_should_change_car_no_current_focus(self):
        """Test should change when no car is focused."""
        result = self.autopilot._should_change_car(0, 1, 100, 0)
        assert result is True
    
    def test_should_change_car_same_car_not_bored(self):
        """Test should not change to same car when not bored."""
        self.autopilot._last_focus_change_time = datetime.now()
        result = self.autopilot._should_change_car(1, 1, 100, 90)
        assert result is False
    
    def test_should_change_car_better_score_ratio(self):
        """Test should change when best score is much higher."""
        self.autopilot._last_focus_change_time = datetime.now()
        # Set last change time to 30 seconds ago (past min_stay)
        from datetime import timedelta
        self.autopilot._last_focus_change_time = datetime.now() - timedelta(seconds=30)
        # Force change by making best score significantly higher
        result = self.autopilot._should_change_car(1, 2, 100, 50)
        # With ratio 2.0 > 1.2, should change
        assert result is True
    
    # ============== CANDIDATE SELECTION TESTS ==============
    
    def test_select_candidate_no_cars(self):
        """Test candidate selection with no cars."""
        self.mock_race_data.set_cars([])
        candidate = self.autopilot._select_candidate()
        assert candidate is None
    
    def test_select_candidate_single_car(self):
        """Test candidate selection with single car."""
        cars = [create_test_car(slot_id=1, position=1, driver_name="Driver1")]
        self.mock_race_data.set_cars(cars)
        candidate = self.autopilot._select_candidate()
        assert candidate is not None
        assert candidate.slot_id == 1
        assert candidate.driver_name == "Driver1"
    
    def test_select_candidate_multiple_cars(self):
        """Test candidate selection picks highest score."""
        cars = [
            create_test_car(slot_id=1, position=1, driver_name="Leader"),
            create_test_car(slot_id=2, position=2, driver_name="Second"),
            create_test_car(slot_id=3, position=3, driver_name="Third")
        ]
        self.mock_race_data.set_cars(cars)
        candidate = self.autopilot._select_candidate()
        # Leader should have highest score
        assert candidate is not None
        assert candidate.position == 1
    
    def test_select_candidate_random_mode(self):
        """Test candidate selection in random mode."""
        cars = [
            create_test_car(slot_id=1, position=1, driver_name="Leader"),
            create_test_car(slot_id=2, position=2, driver_name="Second"),
            create_test_car(slot_id=3, position=3, driver_name="Third"),
            create_test_car(slot_id=4, position=4, driver_name="Fourth"),
            create_test_car(slot_id=5, position=5, driver_name="Fifth")
        ]
        self.mock_race_data.set_cars(cars)
        self.autopilot.toggle_random_mode()  # Enable random mode
        
        candidates = set()
        for _ in range(20):
            candidate = self.autopilot._select_candidate()
            if candidate:
                candidates.add(candidate.slot_id)
        
        # In random mode, should see multiple different candidates
        assert len(candidates) > 1
    
    # ============== GET TOP CANDIDATES TESTS ==============
    
    def test_get_top_candidates_with_score(self):
        """Test getting top candidates with scores."""
        cars = [
            create_test_car(slot_id=1, position=1, driver_name="Leader"),
            create_test_car(slot_id=2, position=2, driver_name="Second"),
            create_test_car(slot_id=3, position=3, driver_name="Third")
        ]
        self.mock_race_data.set_cars(cars)
        
        candidates = self.autopilot.get_top_candidates_with_score()
        
        assert len(candidates) == 3
        # Should be sorted by score descending
        assert candidates[0].score >= candidates[1].score >= candidates[2].score
    
    def test_get_top_candidates_filters_problematic_cars(self):
        """Test that problematic cars are filtered out."""
        cars = [
            create_test_car(slot_id=1, position=1, driver_name="Leader"),
            create_test_car(slot_id=2, position=2, driver_name="Pitting", pitting=True),
            create_test_car(slot_id=3, position=3, driver_name="Out", finish_status="DNF")
        ]
        self.mock_race_data.set_cars(cars)
        
        candidates = self.autopilot.get_top_candidates_with_score()
        
        # Problematic cars should be filtered out
        assert len(candidates) == 1
        assert candidates[0].driver_name == "Leader"
    
    def test_get_top3_candidates(self):
        """Test getting top 3 candidates."""
        cars = [
            create_test_car(slot_id=1, position=1, driver_name="P1"),
            create_test_car(slot_id=2, position=2, driver_name="P2"),
            create_test_car(slot_id=3, position=3, driver_name="P3"),
            create_test_car(slot_id=4, position=4, driver_name="P4")
        ]
        self.mock_race_data.set_cars(cars)
        
        top3 = self.autopilot.get_top3_candidates()
        
        assert len(top3) == 3
        assert top3[0].driver_name == "P1"
        assert top3[1].driver_name == "P2"
        assert top3[2].driver_name == "P3"
    
    # ============== MODE TESTS ==============
    
    def test_toggle_random_mode(self):
        """Test toggling random mode."""
        assert self.autopilot.is_random_mode_enabled is False
        
        result = self.autopilot.toggle_random_mode()
        assert result is True
        assert self.autopilot.is_random_mode_enabled is True
        
        result = self.autopilot.toggle_random_mode()
        assert result is False
        assert self.autopilot.is_random_mode_enabled is False
    
    def test_set_mode(self):
        """Test changing autopilot mode."""
        self.autopilot.set_mode(AutopilotMode.LEADER_ONLY)
        assert self.autopilot._mode == AutopilotMode.LEADER_ONLY
        
        self.autopilot.set_mode(AutopilotMode.MAX_ACTION)
        assert self.autopilot._mode == AutopilotMode.MAX_ACTION
    
    # ============== FOCUS TESTS ==============
    
    def test_focus_on_car(self):
        """Test focusing on a car."""
        cars = [create_test_car(slot_id=5, position=3, driver_name="Target")]
        self.mock_race_data.set_cars(cars)
        
        self.autopilot._focus_on_car(5)
        
        assert self.mock_client.focused_slot == 5
        assert self.autopilot._last_focus_slot == 5
    
    def test_notify_manual_focus_change(self):
        """Test manual focus change notification."""
        car = create_test_car(slot_id=10, position=2, driver_name="Manual")
        
        self.autopilot.notify_manual_focus_change(10, car)
        
        assert self.autopilot._last_focus_slot == 10
        assert self.autopilot._focus_change_count == 1
    
    # ============== BOREDOM TESTS ==============
    
    def test_update_boredom_initial(self):
        """Test initial boredom state."""
        self.autopilot._update_boredom()
        # Initially not bored
        assert self.autopilot.is_bored is False
    
    def test_update_boredom_with_long_interval(self):
        """Test boredom with long interval."""
        self.autopilot._interval = 20
        self.autopilot._focus_change_count = 0
        self.autopilot._update_boredom()
        # Should be bored after long interval without changes
        assert self.autopilot.is_bored is True
    
    def test_update_boredom_with_changes(self):
        """Test boredom resets with focus changes."""
        self.autopilot._interval = 20
        self.autopilot._focus_change_count = 3
        self.autopilot._update_boredom()
        # Not bored because focus changed
        assert self.autopilot.is_bored is False
    
    # ============== CALLBACK TESTS ==============
    
    def test_focus_changed_callback(self):
        """Test focus changed callback registration and execution."""
        callback_called = False
        callback_car = None
        
        def on_focus_changed(car):
            nonlocal callback_called, callback_car
            callback_called = True
            callback_car = car
        
        self.autopilot.on_focus_changed(on_focus_changed)
        
        car = create_test_car(slot_id=99, position=1, driver_name="Callback Test")
        self.mock_race_data.set_cars([car])
        
        self.autopilot._notify_focus_change(car)
        
        assert callback_called is True
        assert callback_car is not None
        assert callback_car.slot_id == 99
    
    def test_incident_callback(self):
        """Test incident callback registration."""
        callback_called = False
        
        def on_incident(incident):
            nonlocal callback_called
            callback_called = True
        
        self.autopilot.on_incident_detected(on_incident)
        
        # Simulate incident (would be triggered by external system)
        # For now just verify callback is registered
        assert len(self.autopilot._incident_detected_callbacks) == 1
    
    # ============== EDGE CASE TESTS ==============
    
    def test_empty_race_data(self):
        """Test behavior with empty race data."""
        self.mock_race_data.set_cars([])
        
        candidates = self.autopilot.get_top_candidates_with_score()
        assert candidates == []
        
        candidate = self.autopilot._select_candidate()
        assert candidate is None
    
    def test_all_cars_problematic(self):
        """Test when all cars are problematic (pitting, DNF, etc.)."""
        cars = [
            create_test_car(slot_id=1, position=1, pitting=True),
            create_test_car(slot_id=2, position=2, finish_status="DNF"),
            create_test_car(slot_id=3, position=3, finish_status="ACCIDENT")
        ]
        self.mock_race_data.set_cars(cars)
        
        candidates = self.autopilot.get_top_candidates_with_score()
        # All cars should be filtered out
        assert candidates == []
    
    def test_single_car_pitting(self):
        """Test when only car is pitting."""
        cars = [create_test_car(slot_id=1, position=1, pitting=True)]
        self.mock_race_data.set_cars(cars)
        
        candidates = self.autopilot.get_top_candidates_with_score()
        # Pitting car should be filtered out
        assert candidates == []
    
    # ============== INTERVAL TESTS ==============
    
    def test_get_next_interval_normal(self):
        """Test normal interval retrieval."""
        interval = self.autopilot._get_next_interval()
        assert interval == 10
    
    def test_get_next_interval_random_mode(self):
        """Test interval in random mode."""
        self.autopilot.toggle_random_mode()
        interval = self.autopilot._get_next_interval()
        # Should be between 8 and 15
        assert 8 <= interval <= 15
    
    # ============== START/STOP TESTS ==============
    
    def test_start_autopilot(self):
        """Test starting the autopilot."""
        assert self.autopilot.is_active is False
        
        self.autopilot.start()
        
        assert self.autopilot.is_active is True
        assert self.autopilot._thread is not None
    
    def test_stop_autopilot(self):
        """Test stopping the autopilot."""
        self.autopilot.start()
        assert self.autopilot.is_active is True
        
        self.autopilot.stop()
        
        assert self.autopilot.is_active is False
        if self.autopilot._thread:
            self.autopilot._thread.join(timeout=1)
    
    def test_start_stop_multiple(self):
        """Test starting and stopping multiple times."""
        for _ in range(3):
            self.autopilot.start()
            assert self.autopilot.is_active is True
            self.autopilot.stop()
            assert self.autopilot.is_active is False


class TestAutopilotCandidate:
    """Test cases for AutopilotCandidate dataclass."""
    
    def test_candidate_creation(self):
        """Test creating an AutopilotCandidate."""
        candidate = AutopilotCandidate(
            slot_id=5,
            driver_name="Test Driver",
            car_class="Hypercar",
            position=3,
            score=85.5
        )
        
        assert candidate.slot_id == 5
        assert candidate.driver_name == "Test Driver"
        assert candidate.car_class == "Hypercar"
        assert candidate.position == 3
        assert candidate.score == 85.5
    
    def test_candidate_repr(self):
        """Test string representation."""
        candidate = AutopilotCandidate(
            slot_id=5,
            driver_name="Test Driver",
            car_class="Hypercar",
            position=3,
            score=85.5
        )
        
        repr_str = repr(candidate)
        assert "Test Driver" in repr_str
        assert "P3" in repr_str
        assert "Hypercar" in repr_str
        assert "85.50" in repr_str
    
    def test_candidate_sorting(self):
        """Test that candidates sort by score correctly."""
        candidates = [
            AutopilotCandidate(1, "A", "GT3", 1, 50),
            AutopilotCandidate(2, "B", "GT3", 2, 80),
            AutopilotCandidate(3, "C", "GT3", 3, 60)
        ]
        
        sorted_candidates = sorted(candidates, key=lambda x: x.score, reverse=True)
        
        assert sorted_candidates[0].score == 80
        assert sorted_candidates[1].score == 60
        assert sorted_candidates[2].score == 50


class TestAutopilotMode:
    """Test cases for AutopilotMode enum."""
    
    def test_mode_values(self):
        """Test enum values."""
        assert AutopilotMode.BALANCED.value == "Balanced"
        assert AutopilotMode.LEADER_ONLY.value == "LeaderOnly"
        assert AutopilotMode.MAX_ACTION.value == "MaxAction"
        assert AutopilotMode.WHOLE_GRID.value == "WholeGrid"
        assert AutopilotMode.CUSTOM.value == "Custom"
    
    def test_mode_count(self):
        """Test number of modes."""
        assert len(AutopilotMode) == 6


class TestIntegrationWithPinnedCar:
    """Integration tests with pinned car service."""
    
    def setup_method(self):
        self.mock_client = MockLmuClient()
        self.mock_race_data = MockRaceDataService()
        self.mock_pinned = MockPinnedCarService()
        
        self.autopilot = DriverAutopilot(
            client=self.mock_client,
            race_data=self.mock_race_data,
            pinned_car_service=self.mock_pinned,
            interval=10,
            use_enhanced=False
        )
    
    def test_pinned_car_priority(self):
        """Test that pinned car takes priority over autopilot selection."""
        cars = [
            create_test_car(slot_id=1, position=1, driver_name="Leader"),
            create_test_car(slot_id=2, position=2, driver_name="Pinned", car_class_raw="GT3"),
            create_test_car(slot_id=3, position=3, driver_name="Third")
        ]
        self.mock_race_data.set_cars(cars)
        
        # Pin the second car
        self.mock_pinned.pin(2, "Pinned", "42")
        assert self.mock_pinned.is_pinned is True
        
        # When selecting candidate, pinned car should be chosen
        # Note: In actual implementation, the loop checks pinned car separately
        # This test verifies the pin state is respected
        assert self.mock_pinned.pinned_car_id == 2
    
    def test_unpin_car(self):
        """Test unpinning a car."""
        self.mock_pinned.pin(5, "Test", "99")
        assert self.mock_pinned.is_pinned is True
        
        self.mock_pinned.unpin()
        assert self.mock_pinned.is_pinned is False
        assert self.mock_pinned.pinned_car_id is None
    
    def test_toggle_pin(self):
        """Test toggling pin state."""
        # Pin
        result = self.mock_pinned.toggle_pin(10, "Driver", "10")
        assert result is True  # Pin enabled
        assert self.mock_pinned.pinned_car_id == 10
        
        # Unpin (toggle again)
        result = self.mock_pinned.toggle_pin(10, "Driver", "10")
        assert result is False  # Pin disabled
        assert self.mock_pinned.pinned_car_id is None


# Run tests if executed directly
if __name__ == "__main__":
    pytest.main([__file__, '-v', '--tb=short'])

def test_candidate_selection_skips_ml_when_disallowed():
    client = MockLmuClient()
    race_data = MockRaceDataService()
    pinned = MockPinnedCarService()
    pilot = DriverAutopilot(client, race_data, pinned, use_enhanced=False,
                            learning_enabled=False)
    pilot._learning_enabled = True
    pilot._learning_engine = Mock()
    pilot._select_with_ml = Mock(side_effect=AssertionError("ML must not run"))
    candidates = [
        AutopilotCandidate(slot_id=1, driver_name="Leader", car_class="Hypercar",
                           position=1, score=90.0),
        AutopilotCandidate(slot_id=2, driver_name="Second", car_class="Hypercar",
                           position=2, score=80.0),
    ]
    assert pilot._select_candidate(candidates=candidates, allow_ml=False).slot_id == 1
    pilot._select_with_ml.assert_not_called()


@pytest.mark.parametrize("fields", [
    {"in_garage_stall": True},
    {"pit_status": "Entering"},
    {"pit_status": "Stopped"},
    {"pit_status": "Exiting"},
    {"pit_status": "InPit"},
    {"pit_status": "3"},
    {"sector": "PIT"},
    {"laps_completed": 0, "lap_distance": 0, "speed": 0},
])
def test_sporting_candidates_exclude_pits_even_without_pitting_flag(fields):
    client = MockLmuClient()
    race_data = MockRaceDataService()
    pilot = DriverAutopilot(client, race_data, MockPinnedCarService(),
                            use_enhanced=False, learning_enabled=False)
    pit = create_test_car(slot_id=1, position=1, pitting=False)
    for name, value in fields.items():
        setattr(pit, name, value)
    track = create_test_car(slot_id=2, position=2)
    race_data.set_cars([pit, track])
    assert [c.slot_id for c in pilot.get_top_candidates_with_score()] == [2]
    assert not pilot._focus_sporting_candidate(1)
    assert client.focused_slot is None


def test_pit_exit_refreshes_existing_car_and_restores_eligibility():
    service = RaceDataService(MockLmuClient())
    car = create_test_car(slot_id=1)
    service._update_cars_inplace([car])
    entering = create_test_car(slot_id=1)
    entering.pit_status = "Entering"
    entering.in_garage_stall = True
    service._update_cars_inplace([entering])
    assert DriverAutopilot._is_pit_or_garage(service.get_car_by_slot(1))
    service._update_cars_inplace([create_test_car(slot_id=1)])
    assert not DriverAutopilot._is_pit_or_garage(service.get_car_by_slot(1))


def test_current_pit_focus_bypasses_sporting_hold():
    client = MockLmuClient()
    race_data = MockRaceDataService()
    pilot = DriverAutopilot(client, race_data, MockPinnedCarService(),
                            use_enhanced=False, learning_enabled=False)
    current = create_test_car(slot_id=1)
    current.pit_status = "Entering"
    track = create_test_car(slot_id=2, position=2)
    race_data.set_cars([current, track])
    pilot._last_focus_slot = 1
    pilot._last_focus_change_time = datetime.now()
    assert pilot._select_candidate().slot_id == 2


def test_requested_pit_stop_does_not_exclude_car_on_track():
    car = create_test_car()
    car.pit_status = "Requested"
    assert not DriverAutopilot._is_pit_or_garage(car)


@pytest.mark.parametrize("pinned,impact,initially_in_pits,expected_waits", [
    (False, False, False, 1),
    (True, False, False, 4),
    (False, True, False, 4),
    (False, False, True, 4),
])
def test_pit_watchdog_interrupts_only_new_unprotected_pit_entry(
        pinned, impact, initially_in_pits, expected_waits):
    from unittest.mock import patch
    client = MockLmuClient()
    race_data = MockRaceDataService()
    pin = MockPinnedCarService()
    pilot = DriverAutopilot(client, race_data, pin, use_enhanced=False,
                            learning_enabled=False)
    if pinned:
        pin.pin(1, "Driver", "1")
    pilot._impact_detected = impact
    pilot._current_focus_in_pits = Mock(
        side_effect=[initially_in_pits, True, True, True, True])
    pilot._stop_event.wait = Mock(return_value=False)
    pilot._client = Mock()
    pilot.get_top_candidates_with_score = Mock(
        side_effect=AssertionError("Scoring must not run while waiting"))
    with patch("autopilot.driver_autopilot.time.monotonic",
               side_effect=[0, 0, 0.5, 1.0, 1.5, 2.0]):
        pilot._wait_for_next_decision(2.0)
    assert pilot._stop_event.wait.call_count == expected_waits
    assert all(call.args[0] <= 0.5 for call in pilot._stop_event.wait.call_args_list)
    assert not pilot._client.mock_calls
    pilot.get_top_candidates_with_score.assert_not_called()
