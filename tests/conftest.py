"""
conftest.py - Shared fixtures for all tests

This file contains pytest fixtures that are shared across all test modules.
"""

import pytest
import sys
import os
import tempfile
import shutil
from unittest.mock import Mock, MagicMock
from typing import Dict, List, Optional

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Import models
from models.race_car import RaceCar, CarClass
from models.session_info import SessionInfo


# ============== CAR FIXTURES ==============

@pytest.fixture
def sample_car_leader():
    """Create a sample leader car."""
    return RaceCar(
        slot_id=1,
        driver_name="Leader Driver",
        car_class_raw="Hypercar",
        position=1,
        laps_completed=10,
        last_lap_time=90.0,
        best_lap_time=89.5,
        pitting=False,
        time_behind_leader=0.0,
        time_behind_next=0.0
    )


@pytest.fixture
def sample_car_second():
    """Create a sample second place car."""
    return RaceCar(
        slot_id=2,
        driver_name="Second Driver",
        car_class_raw="Hypercar",
        position=2,
        laps_completed=10,
        last_lap_time=90.5,
        best_lap_time=90.0,
        pitting=False,
        time_behind_leader=1.5,
        time_behind_next=1.5
    )


@pytest.fixture
def sample_car_third():
    """Create a sample third place car."""
    return RaceCar(
        slot_id=3,
        driver_name="Third Driver",
        car_class_raw="LMP2",
        position=3,
        laps_completed=10,
        last_lap_time=91.0,
        best_lap_time=90.5,
        pitting=False,
        time_behind_leader=3.0,
        time_behind_next=1.5
    )


@pytest.fixture
def sample_car_pitting():
    """Create a sample car that is pitting."""
    return RaceCar(
        slot_id=4,
        driver_name="Pitting Driver",
        car_class_raw="GT3",
        position=5,
        laps_completed=10,
        last_lap_time=95.0,
        best_lap_time=92.0,
        pitting=True,
        time_behind_leader=15.0,
        time_behind_next=2.0
    )


@pytest.fixture
def sample_car_dnf():
    """Create a sample car that is DNF."""
    car = RaceCar(
        slot_id=5,
        driver_name="DNF Driver",
        car_class_raw="LMP2",
        position=8,
        laps_completed=8,
        pitting=False
    )
    car.finish_status = "DNF"
    return car


@pytest.fixture
def sample_cars_list(sample_car_leader, sample_car_second, sample_car_third):
    """Create a list of sample cars."""
    return [sample_car_leader, sample_car_second, sample_car_third]


@pytest.fixture
def sample_cars_with_pitting(sample_car_leader, sample_car_second, sample_car_pitting):
    """Create a list of sample cars including a pitting car."""
    return [sample_car_leader, sample_car_second, sample_car_pitting]


# ============== SESSION INFO FIXTURES ==============

@pytest.fixture
def sample_session_info():
    """Create sample session info."""
    return SessionInfo(
        session="Race",
        current_event_time=1800.0,
        end_event_time=21600.0,
        game_phase=5,  # Racing
        ambient_temp=25.0,
        track_temp=35.0,
        raining=0.0,
        number_of_vehicles=20
    )


@pytest.fixture
def sample_session_info_rain():
    """Create sample session info with rain."""
    return SessionInfo(
        session="Race",
        current_event_time=1800.0,
        end_event_time=21600.0,
        game_phase=5,
        ambient_temp=18.0,
        track_temp=20.0,
        raining=0.7,
        number_of_vehicles=20
    )


# ============== TEMPORARY DIRECTORY FIXTURES ==============

@pytest.fixture
def temp_dir():
    """Create a temporary directory for tests."""
    dirpath = tempfile.mkdtemp()
    yield dirpath
    shutil.rmtree(dirpath, ignore_errors=True)


@pytest.fixture
def temp_model_dir(temp_dir):
    """Create a temporary model directory."""
    model_dir = os.path.join(temp_dir, "models")
    os.makedirs(model_dir, exist_ok=True)
    return model_dir


# ============== MOCK CLIENT FIXTURES ==============

@pytest.fixture
def mock_lmu_client():
    """Create a mock LMU client."""
    from unittest.mock import Mock
    
    client = Mock()
    client.focus_driver = Mock(return_value=True)
    client.change_camera = Mock(return_value=True)
    client.get_current_focused = Mock(return_value=1)
    client.last_focused_slot_id = 1
    
    return client


@pytest.fixture
def mock_race_data_service():
    """Create a mock race data service."""
    from unittest.mock import Mock
    
    service = Mock()
    service.get_latest_race_data = Mock(return_value=[])
    service.get_latest_standings = Mock(return_value=[])
    service.get_session_info = Mock(return_value=None)
    service.get_leader = Mock(return_value=None)
    service.get_car_by_slot = Mock(return_value=None)
    
    return service


@pytest.fixture
def mock_pinned_car_service():
    """Create a mock pinned car service."""
    from unittest.mock import Mock
    
    service = Mock()
    service.is_pinned = False
    service.pinned_car_id = None
    service.pin = Mock()
    service.unpin = Mock()
    service.toggle_pin = Mock(return_value=True)
    
    return service


# ============== BATTLE STATE FIXTURES ==============

@pytest.fixture
def battle_state_close():
    """Create a battle state with very close cars."""
    return {
        "cars": [
            {"slot_id": 1, "position": 1, "time_behind_leader": 0, "time_behind_next": 0.3},
            {"slot_id": 2, "position": 2, "time_behind_leader": 0.3, "time_behind_next": 0.3},
            {"slot_id": 3, "position": 3, "time_behind_leader": 2.0, "time_behind_next": 1.7}
        ],
        "battle_count": 1,
        "intensity": 0.9
    }


@pytest.fixture
def battle_state_medium():
    """Create a battle state with medium gaps."""
    return {
        "cars": [
            {"slot_id": 1, "position": 1, "time_behind_leader": 0, "time_behind_next": 1.2},
            {"slot_id": 2, "position": 2, "time_behind_leader": 1.2, "time_behind_next": 1.2},
            {"slot_id": 3, "position": 3, "time_behind_leader": 3.5, "time_behind_next": 2.3}
        ],
        "battle_count": 0,
        "intensity": 0.4
    }


# ============== FEATURE DICTIONARY FIXTURES ==============

@pytest.fixture
def sample_features():
    """Create a sample feature dictionary."""
    return {
        'gap_to_leader': 0.3,
        'gap_to_next': 0.5,
        'battle_intensity': 0.8,
        'position': 2,
        'pit_stop_count': 0,
        'is_fcy': 0,
        'focused_car_pitting': 0,
        'recent_overtakes_count': 1
    }


@pytest.fixture
def sample_features_battle():
    """Create sample features for a battle situation."""
    return {
        'gap_to_leader': 0.1,
        'gap_to_next': 0.2,
        'battle_intensity': 0.95,
        'position': 2,
        'pit_stop_count': 0,
        'is_fcy': 0,
        'focused_car_pitting': 0,
        'recent_overtakes_count': 2
    }


@pytest.fixture
def sample_features_pit():
    """Create sample features for a pit stop situation."""
    return {
        'gap_to_leader': 25.0,
        'gap_to_next': 8.0,
        'battle_intensity': 0.1,
        'position': 8,
        'pit_stop_count': 1,
        'is_fcy': 0,
        'focused_car_pitting': 1,
        'recent_overtakes_count': 0
    }


# ============== UTILITY FUNCTIONS ==============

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
        time_behind_next=time_behind_next
    )
    if finish_status:
        car.finish_status = finish_status
    return car


# ============== PYTEST HOOKS ==============

def pytest_configure(config):
    """Configure pytest before test run."""
    # Add custom markers
    config.addinivalue_line("markers", "unit: Unit tests")
    config.addinivalue_line("markers", "integration: Integration tests")
    config.addinivalue_line("markers", "slow: Slow running tests")
    config.addinivalue_line("markers", "ml: Tests that require ML libraries")
    config.addinivalue_line("markers", "network: Tests that require network access")


def pytest_collection_modifyitems(config, items):
    """Modify test collection."""
    # Skip ML tests if ML not available
    try:
        import sklearn
        ML_AVAILABLE = True
    except ImportError:
        ML_AVAILABLE = False
    
    if not ML_AVAILABLE:
        skip_ml = pytest.mark.skip(reason="ML libraries not available")
        for item in items:
            if "ml" in item.keywords:
                item.add_marker(skip_ml)
    
    # Skip slow tests by default
    skip_slow = pytest.mark.skip(reason="Slow test (use --runslow to run)")
    for item in items:
        if "slow" in item.keywords and not config.getoption("--runslow", default=False):
            item.add_marker(skip_slow)


def pytest_addoption(parser):
    """Add custom command line options."""
    parser.addoption(
        "--runslow", action="store_true", default=False, help="Run slow tests"
    )
    parser.addoption(
        "--runml", action="store_true", default=False, help="Run ML tests even if libraries are available"
    )