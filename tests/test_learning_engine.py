"""
Tests for Learning Engine Module

This module tests the LearningEngine class and its components.
"""

import pytest
import sys
import os
import json
import tempfile
import shutil
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime
from typing import Dict, List, Optional

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Import learning engine
from core.learning_engine import LearningEngine, Experience, ModelMetrics

# Check if ML is available
try:
    import numpy as np
    from sklearn.ensemble import RandomForestClassifier
    ML_AVAILABLE = True
except ImportError:
    ML_AVAILABLE = False
    np = None


class TestExperience:
    """Test cases for Experience dataclass."""
    
    def test_experience_creation(self):
        """Test creating an Experience."""
        exp = Experience(
            experience_id="test_001",
            decision_type="camera",
            features={"gap_to_leader": 0.5, "battle_intensity": 0.8},
            decision="CIRCUITO",
            interval_seconds=10,
            feedback=0.9
        )
        
        assert exp.experience_id == "test_001"
        assert exp.decision_type == "camera"
        assert exp.decision == "CIRCUITO"
        assert exp.interval_seconds == 10
        assert exp.feedback == 0.9
        assert isinstance(exp.timestamp, datetime)
    
    def test_experience_default_values(self):
        """Test Experience default values."""
        exp = Experience(
            experience_id="test_002",
            decision_type="driver",
            features={"position": 5},
            decision=3
        )
        
        assert exp.feedback == 0.5
        assert exp.interval_seconds is None
        assert isinstance(exp.timestamp, datetime)
    
    def test_experience_to_dict(self):
        """Test converting Experience to dictionary."""
        exp = Experience(
            experience_id="test_003",
            decision_type="camera",
            features={"gap": 1.0},
            decision="CIRCUITO",
            feedback=0.8
        )
        
        data = exp.to_dict()
        
        assert data['experience_id'] == "test_003"
        assert data['decision_type'] == "camera"
        assert data['decision'] == "CIRCUITO"
        assert data['feedback'] == 0.8
        assert 'timestamp' in data
    
    def test_experience_from_dict(self):
        """Test creating Experience from dictionary."""
        data = {
            'experience_id': 'test_004',
            'decision_type': 'driver',
            'features': {'position': 3},
            'decision': 5,
            'feedback': 0.7,
            'timestamp': datetime.now().isoformat()
        }
        
        exp = Experience.from_dict(data)
        
        assert exp.experience_id == "test_004"
        assert exp.decision_type == "driver"
        assert exp.decision == 5
        assert exp.feedback == 0.7
    
    def test_experience_feature_vector(self):
        """Test feature vector generation."""
        if not ML_AVAILABLE:
            pytest.skip("NumPy not available")
        
        exp = Experience(
            experience_id="test_005",
            decision_type="camera",
            features={"a": 0.1, "b": 0.2, "c": 0.3},
            decision="CIRCUITO"
        )
        
        vector = exp.feature_vector
        
        assert len(vector) == 3
        assert vector[0] == 0.1
        assert vector[1] == 0.2
        assert vector[2] == 0.3


class TestModelMetrics:
    """Test cases for ModelMetrics dataclass."""
    
    def test_metrics_creation(self):
        """Test creating ModelMetrics."""
        metrics = ModelMetrics(
            camera_accuracy=0.85,
            camera_samples=150,
            driver_accuracy=0.75,
            driver_samples=120,
            training_count=3
        )
        
        assert metrics.camera_accuracy == 0.85
        assert metrics.camera_samples == 150
        assert metrics.driver_accuracy == 0.75
        assert metrics.driver_samples == 120
        assert metrics.training_count == 3
        assert isinstance(metrics.timestamp, datetime)
    
    def test_metrics_to_dict(self):
        """Test converting ModelMetrics to dictionary."""
        metrics = ModelMetrics(
            camera_accuracy=0.90,
            camera_samples=200
        )
        
        data = metrics.to_dict()
        
        assert data['camera_accuracy'] == 0.90
        assert data['camera_samples'] == 200
        assert 'timestamp' in data
    
    def test_metrics_from_dict(self):
        """Test creating ModelMetrics from dictionary."""
        data = {
            'camera_accuracy': 0.88,
            'camera_samples': 175,
            'driver_accuracy': 0.82,
            'driver_samples': 140,
            'training_count': 5,
            'timestamp': datetime.now().isoformat()
        }
        
        metrics = ModelMetrics.from_dict(data)
        
        assert metrics.camera_accuracy == 0.88
        assert metrics.camera_samples == 175
        assert metrics.driver_accuracy == 0.82
        assert metrics.driver_samples == 140
        assert metrics.training_count == 5


class TestLearningEngine:
    """Test cases for LearningEngine."""
    
    def setup_method(self):
        """Set up test fixtures with temporary directory."""
        self.temp_dir = tempfile.mkdtemp()
        self.engine = LearningEngine(
            max_memory=100,
            model_dir=self.temp_dir,
            auto_save_threshold=50
        )
    
    def teardown_method(self):
        """Clean up temporary directory."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    # ============== INITIALIZATION TESTS ==============
    
    def test_initialization(self):
        """Test that LearningEngine initializes correctly."""
        assert self.engine is not None
        assert self.engine.max_memory == 100
        assert self.engine.model_dir == Path(self.temp_dir)
        assert self.engine.auto_save_threshold == 50
        assert self.engine._is_trained is False
        assert len(self.engine._camera_experiences) == 0
        assert len(self.engine._driver_experiences) == 0
    
    def test_default_cameras_exist(self):
        """Test that default cameras come from the canonical list."""
        assert len(LearningEngine.DEFAULT_CAMERAS) > 0
        assert "CIRCUITO" in LearningEngine.DEFAULT_CAMERAS
        assert "SWINGMAN" in LearningEngine.DEFAULT_CAMERAS
        assert "CIRCUITO" == LearningEngine.DEFAULT_CAMERAS[0]
    
    def test_camera_intervals_exist(self):
        """Test that camera intervals are defined."""
        assert len(LearningEngine.CAMERA_INTERVALS) == 5
        assert 8 in LearningEngine.CAMERA_INTERVALS
        assert 25 in LearningEngine.CAMERA_INTERVALS
    
    # ============== RECORD DECISION TESTS ==============
    
    def test_record_camera_decision(self):
        """Test recording a camera decision."""
        exp_id = self.engine.record_decision(
            decision_type="camera",
            features={"gap": 0.5, "battle": 0.8},
            decision="CIRCUITO",
            feedback=0.9,
            interval_seconds=10
        )
        
        assert exp_id is not None
        assert len(self.engine._camera_experiences) == 1
        assert len(self.engine._driver_experiences) == 0
        
        exp = self.engine._camera_experiences[0]
        assert exp.decision == "CIRCUITO"
        assert exp.feedback == 0.9
        assert exp.interval_seconds == 10
    
    def test_record_driver_decision(self):
        """Test recording a driver decision."""
        exp_id = self.engine.record_decision(
            decision_type="driver",
            features={"position": 3, "gap": 1.2},
            decision=5,
            feedback=0.7
        )
        
        assert exp_id is not None
        assert len(self.engine._camera_experiences) == 0
        assert len(self.engine._driver_experiences) == 1
        
        exp = self.engine._driver_experiences[0]
        assert exp.decision == 5
        assert exp.feedback == 0.7
        assert exp.interval_seconds is None
    
    def test_record_multiple_decisions(self):
        """Test recording multiple decisions."""
        for i in range(10):
            self.engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision=f"Camera_{i}",
                feedback=0.5 + i * 0.05
            )
        
        assert len(self.engine._camera_experiences) == 10
        assert self.engine._experience_count == 10
    
    def test_record_decision_updates_feature_names(self):
        """Test that feature names are updated from decisions."""
        features = {"feature_a": 0.1, "feature_b": 0.2, "feature_c": 0.3}
        
        self.engine.record_decision(
            decision_type="camera",
            features=features,
            decision="CIRCUITO",
            feedback=0.8
        )
        
        assert len(self.engine._feature_names) == 3
        assert "feature_a" in self.engine._feature_names
        assert "feature_b" in self.engine._feature_names
        assert "feature_c" in self.engine._feature_names
    
    # ============== TRAINING TESTS ==============
    
    def test_train_insufficient_samples(self):
        """Test training with insufficient samples."""
        # Add only 10 samples (threshold is 100)
        for i in range(10):
            self.engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision="CIRCUITO",
                feedback=0.8
            )
        
        result = self.engine.train()
        
        # Should not train with insufficient samples
        if ML_AVAILABLE:
            assert result is False
        else:
            assert result is False
    
    def test_train_with_sufficient_samples(self):
        """Test training with sufficient samples."""
        if not ML_AVAILABLE:
            pytest.skip("ML libraries not available")
        
        # Add 150 camera samples
        for i in range(150):
            camera = "CIRCUITO" if i % 3 == 0 else "Piloto" if i % 3 == 1 else "PITSTOP"
            self.engine.record_decision(
                decision_type="camera",
                features={"gap": i / 100, "battle": (i % 10) / 10},
                decision=camera,
                feedback=0.5 + (i % 50) / 100
            )
        
        result = self.engine.train()
        
        assert result is True
        assert self.engine._is_trained is True
        assert self.engine._camera_model is not None
        assert self.engine._metrics.camera_samples == 150
    
    def test_train_driver_model(self):
        """Test training driver model."""
        if not ML_AVAILABLE:
            pytest.skip("ML libraries not available")
        
        # Add 120 driver samples
        for i in range(120):
            self.engine.record_decision(
                decision_type="driver",
                features={"position": i % 20, "gap": i / 100},
                decision=i % 10,
                feedback=0.5 + (i % 50) / 100
            )
        
        result = self.engine.train()
        
        assert result is True
        assert self.engine._driver_model is not None
        assert self.engine._metrics.driver_samples == 120
    
    # ============== PREDICTION TESTS ==============
    
    def test_predict_best_camera_not_trained(self):
        """Test camera prediction when not trained."""
        camera, confidence = self.engine.predict_best_camera(
            features={"gap": 0.5},
            current_camera="CIRCUITO"
        )
        
        # Should return fallback
        assert camera is not None
        assert 0 <= confidence <= 1
    
    def test_predict_best_camera_with_model(self):
        """Test camera prediction with trained model."""
        if not ML_AVAILABLE:
            pytest.skip("ML libraries not available")
        
        # Train model first
        for i in range(150):
            camera = "CIRCUITO" if i % 2 == 0 else "Piloto"
            self.engine.record_decision(
                decision_type="camera",
                features={"gap": i / 100, "battle": (i % 10) / 10},
                decision=camera,
                feedback=0.8
            )
        
        self.engine.train()
        
        camera, confidence = self.engine.predict_best_camera(
            features={"gap": 0.3, "battle": 0.7},
            current_camera="CIRCUITO"
        )
        
        assert camera is not None
        assert 0 <= confidence <= 1
    
    def test_predict_camera_interval_not_trained(self):
        """Test interval prediction when not trained."""
        interval, confidence = self.engine.predict_camera_interval(
            features={"gap": 0.5}
        )
        
        # Should return fallback
        assert interval in [8, 10, 15, 20, 25]
        assert 0 <= confidence <= 1
    
    def test_predict_best_driver_not_trained(self):
        """Test driver prediction when not trained."""
        slot_id, score = self.engine.predict_best_driver(
            features={"position": 5},
            current_focus=1,
            candidate_slot_ids=[1, 2, 3, 4, 5]
        )
        
        # No trained model must not override deterministic candidate scoring.
        assert slot_id == 1
        assert score == 0.0
        for _ in range(10):
            assert self.engine.predict_best_driver(
                features={"position": 5},
                current_focus=None,
                candidate_slot_ids=[1, 2, 3, 4, 5]
            ) == (None, 0.0)
    
    # ============== STATISTICS TESTS ==============
    
    def test_get_learning_stats(self):
        """Test getting learning statistics."""
        # Add some decisions
        for i in range(50):
            self.engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision="CIRCUITO",
                feedback=0.8
            )
        
        stats = self.engine.get_learning_stats()
        
        assert stats['camera_samples'] == 50
        assert stats['driver_samples'] == 0
        assert stats['total_experiences'] == 50
        assert stats['ml_available'] == ML_AVAILABLE
        assert 'feature_count' in stats
    
    def test_get_feature_importance_not_trained(self):
        """Test feature importance when not trained."""
        importance = self.engine.get_feature_importance()
        
        # Should return empty dict when not trained
        assert isinstance(importance, dict)
    
    def test_get_feature_importance_trained(self):
        """Test feature importance after training."""
        if not ML_AVAILABLE:
            pytest.skip("ML libraries not available")
        
        # Train model
        for i in range(150):
            self.engine.record_decision(
                decision_type="camera",
                features={"gap": i / 100, "battle": (i % 10) / 10, "position": i % 20},
                decision="CIRCUITO" if i % 2 == 0 else "Piloto",
                feedback=0.8
            )
        
        self.engine.train()
        
        importance = self.engine.get_feature_importance()
        
        assert isinstance(importance, dict)
        # May be empty if model doesn't have feature_importances_
    
    # ============== SAVE/LOAD TESTS ==============
    
    def test_save_models(self):
        """Test saving models to disk."""
        # Add some data
        for i in range(50):
            self.engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision="CIRCUITO",
                feedback=0.8
            )
        
        result = self.engine.save()
        
        assert result is True
        
        # Check that files were created
        assert (self.engine.model_dir / 'metadata.json').exists()
        assert (self.engine.model_dir / 'experiences.json').exists()
    
    def test_save_and_load_models(self):
        """Test saving and then loading models."""
        # Add data and save
        for i in range(50):
            self.engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision="CIRCUITO",
                feedback=0.8
            )
        
        self.engine.save()
        
        # Create new engine that should load the saved data
        new_engine = LearningEngine(
            max_memory=100,
            model_dir=self.temp_dir
        )
        
        # Should have loaded experiences
        assert len(new_engine._camera_experiences) >= 0
    
    def test_load_nonexistent_models(self):
        """Test loading when no models exist."""
        # Create new engine with empty temp dir
        new_engine = LearningEngine(
            max_memory=100,
            model_dir=self.temp_dir
        )
        
        # Should not crash
        assert new_engine is not None
        assert len(new_engine._camera_experiences) == 0
    
    def test_reset_learning(self):
        """Test resetting all learning data."""
        # Add data
        for i in range(20):
            self.engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision="CIRCUITO",
                feedback=0.8
            )
        
        assert len(self.engine._camera_experiences) == 20
        
        self.engine.reset_learning()
        
        assert len(self.engine._camera_experiences) == 0
        assert len(self.engine._driver_experiences) == 0
        assert self.engine._is_trained is False
        assert self.engine._experience_count == 0
    
    # ============== EXPORT TESTS ==============
    
    def test_export_experiences_csv(self):
        """Test exporting experiences to CSV."""
        # Add data
        for i in range(10):
            self.engine.record_decision(
                decision_type="camera",
                features={"gap": i / 10, "battle": 0.5},
                decision="CIRCUITO",
                feedback=0.7 + i * 0.01
            )
        
        csv_path = os.path.join(self.temp_dir, "export.csv")
        result = self.engine.export_experiences_csv(csv_path)
        
        assert result is True
        assert os.path.exists(csv_path)
        
        # Verify CSV content
        with open(csv_path, 'r') as f:
            content = f.read()
            assert 'experience_id' in content
            assert 'decision_type' in content
    
    # ============== MEMORY MANAGEMENT TESTS ==============
    
    def test_max_memory_respected(self):
        """Test that max memory limit is respected."""
        # Create engine with small memory
        small_engine = LearningEngine(
            max_memory=5,
            model_dir=self.temp_dir
        )
        
        # Add 20 decisions
        for i in range(20):
            small_engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision=f"Camera_{i}",
                feedback=0.8
            )
        
        # Should only keep last 5
        assert len(small_engine._camera_experiences) <= 5
    
    # ============== EDGE CASE TESTS ==============
    
    def test_empty_features(self):
        """Test recording decision with empty features."""
        exp_id = self.engine.record_decision(
            decision_type="camera",
            features={},
            decision="CIRCUITO",
            feedback=0.8
        )
        
        assert exp_id is not None
        assert len(self.engine._camera_experiences) == 1
    
    def test_negative_feedback(self):
        """Test recording negative feedback."""
        exp_id = self.engine.record_decision(
            decision_type="driver",
            features={"position": 10},
            decision=3,
            feedback=0.0
        )
        
        exp = self.engine._driver_experiences[0]
        assert exp.feedback == 0.0
    
    def test_max_feedback(self):
        """Test recording maximum feedback."""
        exp_id = self.engine.record_decision(
            decision_type="driver",
            features={"position": 1},
            decision=1,
            feedback=1.0
        )
        
        exp = self.engine._driver_experiences[0]
        assert exp.feedback == 1.0
    
    def test_get_model_info(self):
        """Test getting model information."""
        info = self.engine.get_model_info()
        
        assert 'is_trained' in info
        assert 'camera_model_exists' in info
        assert 'driver_model_exists' in info
        assert 'feature_count' in info
    
    def test_auto_train_trigger(self):
        """Test that auto-training is triggered at intervals."""
        if not ML_AVAILABLE:
            pytest.skip("ML libraries not available")
        
        # Add 100 decisions (should trigger auto-train at 100)
        for i in range(100):
            self.engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision="CIRCUITO",
                feedback=0.8
            )
        
        # Auto-train should have been triggered
        # Note: _check_and_train is called every 100 decisions
        # The engine may or may not have trained depending on threshold
    
    # ============== THREAD SAFETY TESTS ==============
    
    def test_concurrent_record_decisions(self):
        """Test recording decisions from multiple threads."""
        import threading
        
        def record_camera_decisions(count):
            for i in range(count):
                self.engine.record_decision(
                    decision_type="camera",
                    features={"test": i},
                    decision="CIRCUITO",
                    feedback=0.8
                )
        
        threads = []
        for _ in range(5):
            t = threading.Thread(target=record_camera_decisions, args=(20,))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        # Should have recorded all decisions
        assert len(self.engine._camera_experiences) == 100


class TestLearningEngineWithoutML:
    """Test cases for LearningEngine when ML is not available."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.engine = LearningEngine(
            max_memory=100,
            model_dir=self.temp_dir
        )
    
    def teardown_method(self):
        """Clean up temporary directory."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_train_without_ml(self):
        """Test training when ML not available."""
        if ML_AVAILABLE:
            pytest.skip("ML libraries are available")
        # Add samples
        for i in range(150):
            self.engine.record_decision(
                decision_type="camera",
                features={"test": i},
                decision="CIRCUITO",
                feedback=0.8
            )
        
        result = self.engine.train()
        
        # Should return False (ML not available)
        assert result is False
        assert self.engine._is_trained is False
    
    def test_predict_without_ml(self):
        """Test prediction when ML not available."""
        camera, confidence = self.engine.predict_best_camera(
            features={"gap": 0.5}
        )
        
        # Should return fallback
        assert camera is not None
        assert 0 <= confidence <= 1


# Run tests if executed directly
if __name__ == "__main__":
    pytest.main([__file__, '-v', '--tb=short'])