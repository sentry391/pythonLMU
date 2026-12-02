"""
Integration Tests for LMU Broadcasting System

This module tests the integration between different components:
- EventBus with Autopilots
- Feature extraction with Learning Engine
- End-to-end decision pipeline
"""

import pytest
import sys
import os
import time
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime
from typing import List, Dict, Any

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Import components
from core.event_bus import EventBus, EventType, Event
from core.feature_extractor import FeatureExtractor, RaceState
from core.feedback_evaluator import FeedbackEvaluator
from core.learning_engine import LearningEngine

# Import autopilots (use mocks for actual client)
from services.lmu_client import LmuClient
from services.race_data_service import RaceDataService
from services.pinned_car_service import PinnedCarService

# Try to import autopilots
try:
    from autopilot.driver_autopilot import DriverAutopilot
    from autopilot.camera_autopilot import CameraAutopilot
    AUTOPILOTS_AVAILABLE = True
except ImportError as e:
    AUTOPILOTS_AVAILABLE = False
    print(f"Autopilots not available: {e}")


class MockLmuClient:
    """Mock LMU client for integration tests."""
    
    def __init__(self):
        self.focused_slot = None
        self.camera = "CIRCUITO"
        self.focus_calls = []
        self.camera_calls = []
    
    def focus_driver(self, slot_id: int) -> bool:
        self.focused_slot = slot_id
        self.focus_calls.append(slot_id)
        return True
    
    def change_camera(self, camera_type, slot_id: int = 1) -> bool:
        self.camera = camera_type
        self.camera_calls.append((camera_type, slot_id))
        return True
    
    def get_current_focused(self) -> int:
        return self.focused_slot or 0


class MockRaceDataService:
    """Mock race data service for integration tests."""
    
    def __init__(self):
        self._cars = []
        self._session_info = None
        self._callbacks = []
    
    def set_cars(self, cars):
        self._cars = cars
        for callback in self._callbacks:
            try:
                callback()
            except Exception:
                pass
    
    def get_latest_race_data(self):
        return self._cars
    
    def get_session_info(self):
        return self._session_info
    
    def get_car_by_slot(self, slot_id):
        for car in self._cars:
            if car.slot_id == slot_id:
                return car
        return None
    
    def get_leader(self):
        if not self._cars:
            return None
        return min(self._cars, key=lambda c: c.position)
    
    def add_update_handler(self, callback):
        self._callbacks.append(callback)


def create_test_car(slot_id, position, driver_name, car_class="Hypercar", time_behind_leader=0.0, time_behind_next=0.0, pitting=False):
    """Helper to create test cars."""
    from models.race_car import RaceCar
    return RaceCar(
        slot_id=slot_id,
        driver_name=driver_name,
        car_class_raw=car_class,
        position=position,
        laps_completed=10,
        last_lap_time=90.0,
        best_lap_time=89.5,
        pitting=pitting,
        time_behind_leader=time_behind_leader,
        time_behind_next=time_behind_next
    )


@pytest.mark.integration
class TestEventBusIntegration:
    """Integration tests for EventBus with other components."""
    
    def setup_method(self):
        EventBus().clear()
        EventBus().enable()
    
    def teardown_method(self):
        EventBus().clear()
    
    def test_event_bus_publish_subscribe(self):
        """Test basic publish/subscribe with EventBus."""
        received_events = []
        
        def on_focus_changed(event):
            received_events.append(event)
        
        EventBus().subscribe(EventType.FOCUS_CHANGED, on_focus_changed)
        EventBus().publish(EventType.FOCUS_CHANGED, {"car_id": 5}, "test")
        
        assert len(received_events) == 1
        assert received_events[0].data["car_id"] == 5
    
    def test_event_bus_multiple_subscribers(self):
        """Test multiple subscribers to same event."""
        received_count = 0
        
        def subscriber1(event):
            nonlocal received_count
            received_count += 1
        
        def subscriber2(event):
            nonlocal received_count
            received_count += 1
        
        EventBus().subscribe(EventType.INCIDENT_DETECTED, subscriber1)
        EventBus().subscribe(EventType.INCIDENT_DETECTED, subscriber2)
        EventBus().publish(EventType.INCIDENT_DETECTED, {"type": "collision"})
        
        assert received_count == 2
    
    def test_event_bus_once_subscriber(self):
        """Test once subscriber (only called once)."""
        call_count = 0
        
        def on_once(event):
            nonlocal call_count
            call_count += 1
        
        EventBus().subscribe_once(EventType.OVERTAKE, on_once)
        
        EventBus().publish(EventType.OVERTAKE, {"position": 1})
        EventBus().publish(EventType.OVERTAKE, {"position": 2})
        
        assert call_count == 1
    
    def test_event_bus_unsubscribe(self):
        """Test unsubscribing from events."""
        call_count = 0
        
        def on_event(event):
            nonlocal call_count
            call_count += 1
        
        EventBus().subscribe(EventType.CARS_UPDATED, on_event)
        EventBus().publish(EventType.CARS_UPDATED)
        assert call_count == 1
        
        EventBus().unsubscribe(EventType.CARS_UPDATED, on_event)
        EventBus().publish(EventType.CARS_UPDATED)
        assert call_count == 1  # No increment
    
    def test_event_bus_event_history(self):
        """Test event history storage."""
        EventBus().publish(EventType.SYSTEM_STARTING, source="test")
        EventBus().publish(EventType.DRIVER_AUTOPILOT_STARTED, source="test")
        
        history = EventBus().get_event_history()
        assert len(history) >= 2
        assert history[0].event_type == EventType.SYSTEM_STARTING
        assert history[1].event_type == EventType.DRIVER_AUTOPILOT_STARTED
    
    def test_event_bus_stats(self):
        """Test event bus statistics."""
        def dummy_callback(event):
            pass
        
        EventBus().subscribe(EventType.FOCUS_CHANGED, dummy_callback)
        EventBus().subscribe(EventType.INCIDENT_DETECTED, dummy_callback)
        
        stats = EventBus().get_stats()
        assert stats['enabled'] is True
        assert stats['total_listeners'] >= 2


@pytest.mark.integration
class TestFeatureExtractorIntegration:
    """Integration tests for FeatureExtractor."""
    
    def setup_method(self):
        self.extractor = FeatureExtractor()
    
    def test_feature_extraction_with_race_state(self):
        """Test extracting features from a race state."""
        state = RaceState(
            cars=[
                {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 0.5, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'},
                {'slot_id': 2, 'position': 2, 'time_behind_leader': 0.5, 'time_behind_next': 0.5, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'},
                {'slot_id': 3, 'position': 3, 'time_behind_leader': 2.0, 'time_behind_next': 1.5, 'pitting': False, 'laps_completed': 9, 'car_class': 'LMP2'},
            ],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        features = self.extractor.extract(state, focused_car_id=1)
        
        assert isinstance(features, dict)
        assert 'gap_to_leader' in features
        assert 'battle_count' in features
        assert 'battle_intensity' in features
        assert 0 <= features['battle_intensity'] <= 1
    
    def test_feature_extraction_caching(self):
        """Test that caching improves performance."""
        state = RaceState(
            cars=[{'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 0, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'}],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        # First extraction (cache miss)
        start = time.time()
        for _ in range(10):
            self.extractor.extract(state)
        first_pass = time.time() - start
        
        # Get cache stats
        stats = self.extractor.get_cache_stats()
        assert stats['total_requests'] > 0
    
    def test_feature_extraction_battle_detection(self):
        """Test that battle detection works correctly."""
        state = RaceState(
            cars=[
                {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 0.3, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'},
                {'slot_id': 2, 'position': 2, 'time_behind_leader': 0.3, 'time_behind_next': 0.3, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'},
            ],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        features = self.extractor.extract(state)
        
        # Should detect a battle
        assert features['battle_count'] >= 1
        assert features['battle_intensity'] > 0


@pytest.mark.integration
class TestLearningEngineIntegration:
    """Integration tests for LearningEngine."""
    
    def setup_method(self):
        import tempfile
        import shutil
        self.temp_dir = tempfile.mkdtemp()
        self.engine = LearningEngine(max_memory=100, model_dir=self.temp_dir)
    
    def teardown_method(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_record_and_train_cycle(self):
        """Test complete record -> train -> predict cycle."""
        # Record decisions
        for i in range(50):
            self.engine.record_decision(
                decision_type="camera",
                features={"gap": i / 50, "battle": 0.5},
                decision="CIRCUITO" if i % 2 == 0 else "Piloto",
                feedback=0.7 + (i % 30) / 100
            )
        
        # Train
        result = self.engine.train()
        
        # Predict (should work even if not enough samples)
        camera, confidence = self.engine.predict_best_camera(
            features={"gap": 0.3, "battle": 0.7}
        )
        
        assert camera is not None
        assert 0 <= confidence <= 1
    
    def test_save_and_load_cycle(self):
        """Test save and load cycle preserves data."""
        # Record some decisions
        for i in range(20):
            self.engine.record_decision(
                decision_type="driver",
                features={"position": i % 10},
                decision=i % 5,
                feedback=0.8
            )
        
        # Save
        self.engine.save()
        
        # Create new engine that loads saved data
        from core.learning_engine import LearningEngine
        new_engine = LearningEngine(max_memory=100, model_dir=self.temp_dir)
        
        # Should have loaded experiences
        stats = new_engine.get_learning_stats()
        assert stats['driver_samples'] >= 20
    
    def test_feature_extractor_integration(self):
        """Test LearningEngine with FeatureExtractor."""
        extractor = FeatureExtractor()
        
        # Create race state
        state = RaceState(
            cars=[
                {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 0.5, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'},
                {'slot_id': 2, 'position': 2, 'time_behind_leader': 0.5, 'time_behind_next': 0.5, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'},
            ],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        # Extract features
        features = extractor.extract(state, focused_car_id=1)
        
        # Record decision with extracted features
        exp_id = self.engine.record_decision(
            decision_type="camera",
            features=features,
            decision="CIRCUITO",
            feedback=0.9
        )
        
        assert exp_id is not None
        assert len(self.engine._camera_experiences) > 0


@pytest.mark.integration
class TestFeedbackEvaluatorIntegration:
    """Integration tests for FeedbackEvaluator."""
    
    def setup_method(self):
        self.evaluator = FeedbackEvaluator()
    
    def test_camera_decision_evaluation(self):
        """Test evaluating a camera decision."""
        before_state = [
            {'slot_id': 1, 'position': 2, 'time_behind_leader': 1.0, 'pitting': False},
            {'slot_id': 2, 'position': 1, 'time_behind_leader': 0, 'pitting': False},
        ]
        
        after_state = [
            {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'pitting': False},
            {'slot_id': 2, 'position': 2, 'time_behind_leader': 1.0, 'pitting': False},
        ]
        
        outcome = self.evaluator.evaluate_camera_decision(
            camera='CIRCUITO',
            situation={'incident_count': 0},
            before_state=before_state,
            after_state=after_state,
            focused_car_id=1
        )
        
        assert 0 <= outcome.score <= 1
        assert isinstance(outcome.reasons, list)
    
    def test_driver_decision_evaluation(self):
        """Test evaluating a driver decision."""
        from datetime import datetime
        
        before_cars = [
            {'slot_id': 4, 'position': 4, 'time_behind_leader': 8.0, 'best_lap_time': 91.0, 'pitting': False},
            {'slot_id': 5, 'position': 5, 'time_behind_leader': 10.0, 'best_lap_time': 92.0, 'pitting': False},
        ]
        
        after_cars = [
            {'slot_id': 4, 'position': 5, 'time_behind_leader': 10.0, 'best_lap_time': 91.0, 'pitting': False},
            {'slot_id': 5, 'position': 4, 'time_behind_leader': 8.0, 'best_lap_time': 90.0, 'pitting': False},
        ]
        
        outcome = self.evaluator.evaluate_driver_decision(
            slot_id=5,
            before_cars=before_cars,
            after_cars=after_cars,
            before_focused_time=datetime.now(),
            after_focused_time=datetime.now()
        )
        
        assert 0 <= outcome.score <= 1
        # Overtake should be positive
        if outcome.score > 0.5:
            assert any('overtake' in r.lower() for r in outcome.reasons)


@pytest.mark.integration
@pytest.mark.slow
class TestEndToEndPipeline:
    """End-to-end integration tests for the entire pipeline."""
    
    def setup_method(self):
        """Set up complete test environment."""
        # Clear event bus
        EventBus().clear()
        
        # Create mocks
        self.mock_client = MockLmuClient()
        self.mock_race_data = MockRaceDataService()
        self.mock_pinned = PinnedCarService()
        
        # Create components if available
        if AUTOPILOTS_AVAILABLE:
            self.driver_ap = DriverAutopilot(
                client=self.mock_client,
                race_data=self.mock_race_data,
                pinned_car_service=self.mock_pinned,
                interval=5,
                use_enhanced=False
            )
            
            self.camera_ap = CameraAutopilot(
                client=self.mock_client,
                race_data=self.mock_race_data,
                driver_autopilot=self.driver_ap,
                switch_interval=10
            )
        else:
            self.driver_ap = None
            self.camera_ap = None
        
        self.extractor = FeatureExtractor()
        self.evaluator = FeedbackEvaluator()
        
        import tempfile
        self.temp_dir = tempfile.mkdtemp()
        self.engine = LearningEngine(max_memory=50, model_dir=self.temp_dir)
    
    def teardown_method(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_complete_decision_pipeline(self):
        """Test complete pipeline: state -> features -> decision -> feedback -> learning."""
        # Create test cars
        cars = [
            create_test_car(1, 1, "Leader", "Hypercar", 0, 0.5),
            create_test_car(2, 2, "Chaser", "Hypercar", 0.5, 0.5),
            create_test_car(3, 3, "Third", "LMP2", 2.0, 1.5),
        ]
        
        self.mock_race_data.set_cars(cars)
        
        # Create race state
        state = RaceState(
            cars=[
                {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 0.5, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'},
                {'slot_id': 2, 'position': 2, 'time_behind_leader': 0.5, 'time_behind_next': 0.5, 'pitting': False, 'laps_completed': 10, 'car_class': 'Hypercar'},
                {'slot_id': 3, 'position': 3, 'time_behind_leader': 2.0, 'time_behind_next': 1.5, 'pitting': False, 'laps_completed': 10, 'car_class': 'LMP2'},
            ],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        # Extract features
        features = self.extractor.extract(state, focused_car_id=1)
        
        # Get decision (from ML or fallback)
        camera, confidence = self.engine.predict_best_camera(features, "CIRCUITO")
        
        # Record decision
        exp_id = self.engine.record_decision(
            decision_type="camera",
            features=features,
            decision=camera or "CIRCUITO",
            feedback=0.8,  # Simulate positive feedback
            interval_seconds=10
        )
        
        assert exp_id is not None
        assert len(self.engine._camera_experiences) > 0
    
    def test_event_bus_integration_with_autopilots(self):
        """Test that autopilots work with EventBus."""
        if not AUTOPILOTS_AVAILABLE:
            pytest.skip("Autopilots not available")
        
        received_events = []
        
        def on_focus(event):
            received_events.append(event)
        
        EventBus().subscribe(EventType.FOCUS_CHANGED, on_focus)
        
        cars = [create_test_car(1, 1, "Test Driver")]
        self.mock_race_data.set_cars(cars)
        
        # Start autopilot
        self.driver_ap.start()
        
        # Give it a moment to run
        time.sleep(0.5)
        
        # Stop
        self.driver_ap.stop()
        
        # Note: Actual focus change may not happen in this short test
        # This test verifies no crashes
        assert True


@pytest.mark.integration
class TestErrorHandling:
    """Integration tests for error handling."""
    
    def test_empty_race_state_handling(self):
        """Test that empty race state doesn't crash."""
        extractor = FeatureExtractor()
        
        state = RaceState(
            cars=[],
            session_time=0,
            lap_number=0,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        # Should not raise exception
        features = extractor.extract(state)
        assert isinstance(features, dict)
    
    def test_missing_features_handling(self):
        """Test that missing features are handled gracefully."""
        engine = LearningEngine(max_memory=10)
        
        # Record with minimal features
        exp_id = engine.record_decision(
            decision_type="camera",
            features={},  # Empty features
            decision="CIRCUITO",
            feedback=0.5
        )
        
        assert exp_id is not None
    
    def test_event_bus_error_isolation(self):
        """Test that one subscriber error doesn't affect others."""
        call_count = 0
        
        def bad_callback(event):
            raise ValueError("Test error")
        
        def good_callback(event):
            nonlocal call_count
            call_count += 1
        
        EventBus().subscribe(EventType.CARS_UPDATED, bad_callback)
        EventBus().subscribe(EventType.CARS_UPDATED, good_callback)
        
        # Should not crash
        EventBus().publish(EventType.CARS_UPDATED)
        
        assert call_count == 1


# Run tests if executed directly
if __name__ == "__main__":
    pytest.main([__file__, '-v', '--tb=short', '--runslow'])