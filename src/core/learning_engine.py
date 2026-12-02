"""
Learning Engine Module

This is the core of the self-learning system. It contains the ML models
and training logic for the autonomous broadcasting system.

Classes:
    LearningEngine: Main ML engine for decision learning
    Experience: Single experience record for training
"""

import os
import json
import logging
import pickle
from typing import Dict, List, Optional, Any, Tuple, Union
from dataclasses import dataclass, field, asdict
from datetime import datetime
from collections import deque
from pathlib import Path
import threading

from models.camera_type import Cameras

logger = logging.getLogger(__name__)

# Optional ML imports
ML_AVAILABLE = False
try:
    import numpy as np
except ImportError:
    np = None

try:
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.preprocessing import StandardScaler
    from sklearn.model_selection import train_test_split
    ML_AVAILABLE = True
except Exception as e:
    logger.warning(f"[LearningEngine] scikit-learn not available: {e}. ML features disabled.")

# Try to import joblib for safe model serialization
try:
    import joblib
    JOBLIB_AVAILABLE = True
except ImportError:
    JOBLIB_AVAILABLE = False
    logger.warning("[LearningEngine] joblib not available. Using fallback serialization.")


# Modules allowed when deserializing model files. This prevents RCE from a
# tampered .joblib/.pkl that uses __reduce__ to call arbitrary modules
# (e.g. os.system). Only ML-related modules and stdlib basics are accepted.
_MODEL_PICKLE_MODULES = frozenset({
    'builtins', '_abc', 'abc', 'copyreg',
    'numpy', 'numpy.core', 'numpy.core.multiarray', 'numpy.ma',
    'numpy.ma.core', 'numpy.ma.mrecords', 'numpy.dtypes',
    'sklearn', 'sklearn.ensemble', 'sklearn.ensemble._forest',
    'sklearn.tree', 'sklearn.tree._classes', 'sklearn.tree._tree',
    'sklearn.preprocessing', 'sklearn.preprocessing._data',
    'sklearn.utils', 'sklearn.utils._tree', 'sklearn.utils._typedefs',
    'sklearn.metrics', 'sklearn.metrics._scorer',
    'joblib', 'joblib.numpy_pickle', 'joblib.numpy_pickle.numpy_pickle',
})


def _is_allowed_pickle_module(module: str) -> bool:
    return module in _MODEL_PICKLE_MODULES or any(
        module.startswith(m + '.') for m in _MODEL_PICKLE_MODULES
    )


class _SafeModelUnpickler(pickle.Unpickler):
    """Unpickler that only allows known ML-related modules/classes."""

    def find_class(self, module: str, name: str):
        if _is_allowed_pickle_module(module):
            return super().find_class(module, name)
        raise pickle.UnpicklingError(
            f"[LearningEngine] Blocked untrusted import during model load: {module}.{name}"
        )


def _safe_load_model_file(path) -> Any:
    """Load a serialized model with a restricted unpickler."""
    if path.name.endswith('.joblib') and JOBLIB_AVAILABLE:
        import joblib.numpy_pickle as _npy_pickle

        class _SafeNumpyUnpickler(_npy_pickle.NumpyUnpickler):
            """Joblib NumpyUnpickler with restricted find_class."""

            def __init__(self, filename, file_handle, ensure_native_byte_order=True, mmap_mode=None):
                super().__init__(filename, file_handle, ensure_native_byte_order, mmap_mode)

            def find_class(self, module: str, name: str):
                if _is_allowed_pickle_module(module):
                    return super().find_class(module, name)
                raise pickle.UnpicklingError(
                    f"[LearningEngine] Blocked untrusted import during joblib load: {module}.{name}"
                )

        with open(path, 'rb') as fh:
            with _npy_pickle._validate_fileobject_and_memmap(fh, str(path), None) as (fobj, mmap_mode):
                if isinstance(fobj, str):
                    # Legacy uncompressed joblib pickle (<0.10): plain pickle stream.
                    with open(fobj, 'rb') as cf:
                        return _SafeModelUnpickler(cf).load()
                return _SafeNumpyUnpickler(str(path), fobj, True, mmap_mode).load()
    with open(path, 'rb') as f:
        return _SafeModelUnpickler(f).load()


@dataclass
class Experience:
    """
    Single experience record for the learning memory.
    
    Attributes:
        experience_id: Unique identifier
        decision_type: Type of decision ("camera" or "driver")
        features: Feature dictionary
        decision: The decision made (camera name or slot_id)
        interval_seconds: Time interval for next decision (for camera decisions)
        feedback: Feedback score received (0-1)
        timestamp: When the experience was recorded
    """
    experience_id: str
    decision_type: str  # "camera" or "driver"
    features: Dict[str, float]
    decision: Any  # camera name for camera, slot_id for driver
    interval_seconds: Optional[int] = None  # For camera: 8, 10, 15, 20, 25
    feedback: float = 0.5
    timestamp: datetime = field(default_factory=datetime.now)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        data = asdict(self)
        data['timestamp'] = self.timestamp.isoformat()
        # Convert decision to serializable type
        if hasattr(self.decision, 'value'):
            data['decision'] = self.decision.value
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Experience':
        """Create from dictionary."""
        if 'timestamp' in data and isinstance(data['timestamp'], str):
            data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        return cls(**data)
    
    @property
    def feature_vector(self) -> np.ndarray:
        """Get features as numpy array (requires numpy)."""
        if np is None:
            raise ImportError("numpy not available")
        return np.array(list(self.features.values()))


@dataclass
class ModelMetrics:
    """Metrics for the ML models."""
    timestamp: datetime = field(default_factory=datetime.now)
    camera_accuracy: float = 0.0
    camera_samples: int = 0
    driver_accuracy: float = 0.0
    driver_samples: int = 0
    last_training: Optional[datetime] = None
    training_count: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        data = asdict(self)
        data['timestamp'] = self.timestamp.isoformat()
        if self.last_training:
            if isinstance(self.last_training, datetime):
                data['last_training'] = self.last_training.isoformat()
            else:
                data['last_training'] = str(self.last_training)
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ModelMetrics':
        """Create from dictionary."""
        if 'timestamp' in data and isinstance(data['timestamp'], str):
            data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        if 'last_training' in data and data['last_training'] and isinstance(data['last_training'], str):
            try:
                data['last_training'] = datetime.fromisoformat(data['last_training'])
            except ValueError:
                data['last_training'] = None
        return cls(**data)


class LearningEngine:
    """
    Machine learning engine for autonomous broadcasting decisions.
    
    This engine:
    - Stores experiences in memory
    - Trains ML models (RandomForest) for predictions
    - Makes predictions for camera and driver decisions
    - Persists models to disk using joblib (safe) or JSON fallback
    
    Attributes:
        max_memory: Maximum experiences to store
        model_dir: Directory for saving/loading models
        auto_save_threshold: Auto-save every N experiences
    """
    
    DEFAULT_CAMERAS = Cameras.get_all_names()
    CAMERA_INTERVALS = [8, 10, 15, 20, 25]
    
    def __init__(
        self,
        max_memory: int = 1000,
        model_dir: str = "models",
        auto_save_threshold: int = 500
    ):
        """
        Initialize the LearningEngine.
        
        Args:
            max_memory: Maximum experiences to store in memory
            model_dir: Directory for model persistence
            auto_save_threshold: Auto-save after N new experiences
        """
        self.max_memory = max_memory
        self.model_dir = Path(model_dir)
        self.auto_save_threshold = auto_save_threshold
        
        # Experience memory
        self._camera_experiences: deque = deque(maxlen=max_memory)
        self._driver_experiences: deque = deque(maxlen=max_memory)
        
        # ML Models
        self._camera_model = None
        self._driver_model = None
        self._interval_model = None
        self._feature_scaler = None
        self._feature_names: List[str] = []
        
        # Model classes
        self._camera_classes: List[str] = []
        self._camera_to_idx: Dict[str, int] = {}
        self._idx_to_camera: Dict[int, str] = {}
        self._interval_classes: List[int] = []
        
        # Model configuration
        self._n_estimators = 100
        self._max_depth = 10
        self._training_threshold = 100  # Min samples to train
        
        # Metrics
        self._metrics = ModelMetrics()
        
        # State
        self._is_trained = False
        
        # Model load status tracking
        self._model_load_status = {
            'camera_model': 'none',      # 'none', 'loaded', 'error'
            'driver_model': 'none',
            'interval_model': 'none',
            'feature_scaler': 'none',
            'last_load_error': None
        }
        self._experience_count = 0
        self._camera_sample_total = 0
        self._driver_sample_total = 0
        self._save_lock = threading.Lock()
        self._training_lock = threading.Lock()
        
        # Create model directory
        self.model_dir.mkdir(parents=True, exist_ok=True)
        
        # Try to load existing models
        self._try_load_models()
        
        logger.info(f"[LearningEngine] Initialized (ML available: {ML_AVAILABLE}, joblib: {JOBLIB_AVAILABLE})")
    
    def is_trained(self) -> bool:
        """Check if the model has been trained."""
        return self._is_trained
    
    def record_decision(
        self,
        decision_type: str,
        features: Dict[str, float],
        decision: Any,
        feedback: float,
        interval_seconds: Optional[int] = None
    ) -> str:
        """
        Record a decision and its feedback.
        
        Args:
            decision_type: "camera" or "driver"
            features: Feature dictionary
            decision: The decision made
            feedback: Feedback score (0-1)
            interval_seconds: Time interval for camera decisions (8, 10, 15, 20, 25)
            
        Returns:
            Experience ID
        """
        experience_id = f"{decision_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{self._experience_count}"
        self._experience_count += 1
        
        experience = Experience(
            experience_id=experience_id,
            decision_type=decision_type,
            features=features.copy(),
            decision=decision,
            interval_seconds=interval_seconds,
            feedback=feedback
        )
        
        if decision_type == "camera":
            self._camera_experiences.append(experience)
            self._camera_sample_total += 1
            # Update feature names from camera experiences
            if not self._feature_names and features:
                self._feature_names = list(features.keys())
        else:
            self._driver_experiences.append(experience)
            self._driver_sample_total += 1
            if not self._feature_names and features:
                self._feature_names = list(features.keys())
        
        logger.debug(f"[LearningEngine] Recorded {decision_type} decision: {decision} (interval: {interval_seconds}s, feedback: {feedback:.2f})")
        
        # Check if we should auto-train
        if self._experience_count % 100 == 0:
            self._schedule_training()
        
        # Auto-save
        if self._experience_count % self.auto_save_threshold == 0:
            self.save_async()
        
        return experience_id
    
    def train(self) -> bool:
        """
        Train the ML models with accumulated experiences.
        
        Returns:
            True if training was successful
        """
        if not ML_AVAILABLE:
            logger.warning("[LearningEngine] Cannot train: ML libraries not available")
            return False
        
        trained = False
        
        # Snapshot experiences for thread safety (loop may keep appending)
        camera_samples = list(self._camera_experiences)
        driver_samples = list(self._driver_experiences)
        
        # Train camera model
        if len(camera_samples) >= self._training_threshold:
            logger.info(f"[LearningEngine] Training camera model with {len(camera_samples)} samples")
            self._train_camera_model(camera_samples)
            trained = True
        
        # Train driver model
        if len(driver_samples) >= self._training_threshold:
            logger.info(f"[LearningEngine] Training driver model with {len(driver_samples)} samples")
            self._train_driver_model(driver_samples)
            trained = True
        
        # Train interval model (camera only)
        experiences_with_interval = [e for e in camera_samples if e.interval_seconds is not None]
        if len(experiences_with_interval) >= self._training_threshold:
            logger.info(f"[LearningEngine] Training interval model with {len(experiences_with_interval)} samples")
            self._train_interval_model(camera_samples)
            trained = True
        
        if trained:
            self._is_trained = True
            self._metrics.last_training = datetime.now()
            self._metrics.training_count += 1
            logger.info("[LearningEngine] Training complete")
        else:
            logger.info(f"[LearningEngine] Not enough samples for training (need {self._training_threshold}, have camera={len(camera_samples)}, driver={len(driver_samples)})")
        
        return trained
    
    def _train_camera_model(self, samples: List[Experience] = None):
        """Train the camera decision model."""
        if samples is None:
            samples = list(self._camera_experiences)
        if not ML_AVAILABLE or not samples:
            return
        
        try:
            # Prepare data
            X_list = []
            y_list = []
            
            for exp in samples:
                # Ensure consistent feature order
                features = [exp.features.get(name, 0.0) for name in self._feature_names] if self._feature_names else list(exp.features.values())
                X_list.append(features)
                y_list.append(exp.decision)
            
            X = np.array(X_list)
            y = np.array(y_list)
            
            # Create label encoder for cameras (deterministic order)
            unique_cameras = sorted(list(set(y)))
            self._camera_classes = unique_cameras
            self._camera_to_idx = {c: i for i, c in enumerate(unique_cameras)}
            self._idx_to_camera = {i: c for c, i in self._camera_to_idx.items()}
            y_encoded = np.array([self._camera_to_idx[c] for c in y])
            
            # Scale features
            self._feature_scaler = StandardScaler()
            X_scaled = self._feature_scaler.fit_transform(X)
            
            # Train model
            self._camera_model = RandomForestClassifier(
                n_estimators=self._n_estimators,
                max_depth=self._max_depth,
                class_weight='balanced',
                random_state=42,
                n_jobs=-1  # Use all cores
            )
            self._camera_model.fit(X_scaled, y_encoded)
            
            # Calculate accuracy
            accuracy = self._camera_model.score(X_scaled, y_encoded)
            self._metrics.camera_accuracy = accuracy
            self._metrics.camera_samples = self._camera_sample_total
            
            logger.info(f"[LearningEngine] Camera model trained (accuracy: {accuracy:.2%}, classes: {len(unique_cameras)})")
            
        except Exception as e:
            logger.error(f"[LearningEngine] Camera training error: {e}")
    
    def _train_driver_model(self, samples: List[Experience] = None):
        """Train the driver scoring model."""
        if samples is None:
            samples = list(self._driver_experiences)
        if not ML_AVAILABLE or not samples:
            return
        
        try:
            # Prepare data
            X_list = []
            y_list = []
            
            for exp in samples:
                features = [exp.features.get(name, 0.0) for name in self._feature_names] if self._feature_names else list(exp.features.values())
                X_list.append(features)
                y_list.append(exp.feedback)
            
            X = np.array(X_list)
            y = np.array(y_list)
            
            # Scale features
            if self._feature_scaler is None:
                self._feature_scaler = StandardScaler()
                X_scaled = self._feature_scaler.fit_transform(X)
            else:
                X_scaled = self._feature_scaler.transform(X)
            
            # Train regressor
            self._driver_model = RandomForestRegressor(
                n_estimators=self._n_estimators,
                max_depth=self._max_depth,
                random_state=42,
                n_jobs=-1
            )
            self._driver_model.fit(X_scaled, y)
            
            # Calculate R2 score
            r2 = self._driver_model.score(X_scaled, y)
            self._metrics.driver_accuracy = r2
            self._metrics.driver_samples = self._driver_sample_total
            
            logger.info(f"[LearningEngine] Driver model trained (R2: {r2:.2%})")
            
        except Exception as e:
            logger.error(f"[LearningEngine] Driver training error: {e}")
    
    def _train_interval_model(self, samples: List[Experience] = None):
        """Train the camera interval prediction model."""
        if samples is None:
            samples = list(self._camera_experiences)
        if not ML_AVAILABLE:
            return
        
        experiences_with_interval = [e for e in samples if e.interval_seconds is not None]
        if len(experiences_with_interval) < self._training_threshold:
            return
        
        try:
            X_list = []
            y_list = []
            
            for exp in experiences_with_interval:
                features = [exp.features.get(name, 0.0) for name in self._feature_names] if self._feature_names else list(exp.features.values())
                X_list.append(features)
                y_list.append(exp.interval_seconds)
            
            X = np.array(X_list)
            y = np.array(y_list)
            
            unique_intervals = sorted(list(set(y)))
            self._interval_classes = unique_intervals
            interval_to_idx = {i: idx for idx, i in enumerate(unique_intervals)}
            y_encoded = np.array([interval_to_idx[i] for i in y])
            
            if self._feature_scaler is None:
                self._feature_scaler = StandardScaler()
                X_scaled = self._feature_scaler.fit_transform(X)
            else:
                X_scaled = self._feature_scaler.transform(X)
            
            self._interval_model = RandomForestClassifier(
                n_estimators=self._n_estimators,
                max_depth=self._max_depth,
                random_state=42,
                n_jobs=-1
            )
            self._interval_model.fit(X_scaled, y_encoded)
            
            accuracy = self._interval_model.score(X_scaled, y_encoded)
            logger.info(f"[LearningEngine] Interval model trained (accuracy: {accuracy:.2%})")
            
        except Exception as e:
            logger.error(f"[LearningEngine] Interval training error: {e}")
    
    def predict_best_camera(
        self,
        features: Dict[str, float],
        current_camera: Optional[str] = None
    ) -> Tuple[Optional[str], float]:
        """
        Predict the best camera for the given features.
        
        Args:
            features: Feature dictionary
            current_camera: Current camera (optional, to avoid switching if similar)
            
        Returns:
            Tuple of (best_camera, confidence)
        """
        if not ML_AVAILABLE or not self._is_trained or self._camera_model is None:
            # Fallback to most common camera if not trained
            import random
            camera = random.choice(self.DEFAULT_CAMERAS)
            return camera, 0.3
        
        try:
            # Prepare features in consistent order
            feature_vector = [features.get(name, 0.0) for name in self._feature_names] if self._feature_names else list(features.values())
            
            if np is None:
                return None, 0.0
                
            X = np.array([feature_vector])
            X_scaled = self._feature_scaler.transform(X)
            
            # Predict
            probabilities = self._camera_model.predict_proba(X_scaled)[0]
            predicted_idx = np.argmax(probabilities)
            confidence = float(probabilities[predicted_idx])
            
            predicted_camera = self._idx_to_camera.get(predicted_idx, self.DEFAULT_CAMERAS[0])
            
            # Avoid switching if confidence is low or same camera
            if confidence < 0.4 and current_camera:
                return current_camera, confidence
            
            return predicted_camera, confidence
            
        except Exception as e:
            logger.error(f"[LearningEngine] Camera prediction error: {e}")
            return current_camera or self.DEFAULT_CAMERAS[0], 0.0
    
    def predict_camera_interval(self, features: Dict[str, float]) -> Tuple[Optional[int], float]:
        """
        Predict the best interval for camera changes.
        
        Args:
            features: Feature dictionary
            
        Returns:
            Tuple of (best_interval_seconds, confidence)
        """
        if not ML_AVAILABLE or not hasattr(self, '_interval_model') or self._interval_model is None:
            # Fallback to default interval
            import random
            interval = random.choice(self.CAMERA_INTERVALS)
            return interval, 0.3
        
        try:
            if np is None:
                return 10, 0.0
            
            feature_vector = [features.get(name, 0.0) for name in self._feature_names] if self._feature_names else list(features.values())
            X = np.array([feature_vector])
            X_scaled = self._feature_scaler.transform(X)
            
            probabilities = self._interval_model.predict_proba(X_scaled)[0]
            predicted_idx = np.argmax(probabilities)
            confidence = float(probabilities[predicted_idx])
            
            predicted_interval = self._interval_classes[predicted_idx] if predicted_idx < len(self._interval_classes) else 10
            
            return int(predicted_interval), confidence
            
        except Exception as e:
            logger.error(f"[LearningEngine] Interval prediction error: {e}")
            return 10, 0.0
    
    def predict_best_driver(
        self,
        features: Dict[str, float],
        current_focus: Optional[int] = None,
        candidate_slot_ids: Optional[List[int]] = None
    ) -> Tuple[Optional[int], float]:
        """
        Predict the best driver to focus on.
        
        Args:
            features: Feature dictionary (for current situation)
            current_focus: Currently focused slot ID
            candidate_slot_ids: List of candidate slot IDs to consider
            
        Returns:
            Tuple of (best_slot_id, score)
        """
        if not ML_AVAILABLE or not self._is_trained or self._driver_model is None:
            # Fallback to random candidate
            if candidate_slot_ids:
                import random
                return random.choice(candidate_slot_ids), 0.3
            return current_focus, 0.3
        
        try:
            if np is None:
                return current_focus, 0.0
            
            # If no candidates, stay with current
            if not candidate_slot_ids:
                return current_focus, 0.5

            # The driver model is trained on the feedback of the *situation*
            # that was focused, so it can only score a single candidate's
            # situation. With multiple candidates the features are identical for
            # every row (they carry no per-driver information), making an
            # argmax ranking meaningless (it always returns the first row).
            if len(candidate_slot_ids) == 1:
                feature_vector = [features.get(name, 0.0) for name in self._feature_names] if self._feature_names else list(features.values())
                X = np.array([feature_vector])
                X_scaled = self._feature_scaler.transform(X)
                score = float(self._driver_model.predict(X_scaled)[0])
                return candidate_slot_ids[0], max(0.0, min(1.0, score))

            # Multiple candidates: fall back to the deterministic scorer by
            # returning a confidence below the ML threshold.
            logger.debug("[LearningEngine] Cannot rank multiple candidates without per-driver features; using deterministic fallback")
            return current_focus, 0.0
            
        except Exception as e:
            logger.error(f"[LearningEngine] Driver prediction error: {e}")
            return current_focus, 0.0
    
    def get_feature_importance(self) -> Dict[str, float]:
        """
        Get feature importance scores from the models.
        
        Returns:
            Dictionary of feature_name -> importance
        """
        importance = {}
        
        if self._camera_model is not None and hasattr(self._camera_model, 'feature_importances_'):
            importances = self._camera_model.feature_importances_
            if self._feature_names and len(self._feature_names) == len(importances):
                importance = dict(zip(self._feature_names, importances))
            else:
                importance = {f"feature_{i}": float(v) for i, v in enumerate(importances)}
        
        return importance
    
    def get_model_status(self) -> Dict[str, str]:
        """
        Get detailed model load status.
        
        Returns:
            Dictionary with status for each model ('none', 'loaded', 'error')
            and last_load_error if any
        """
        return self._model_load_status.copy()
    
    def get_learning_stats(self) -> Dict[str, Any]:
        """
        Get learning statistics.
        
        Returns:
            Dictionary with statistics
        """
        return {
            'camera_samples': self._camera_sample_total,
            'driver_samples': self._driver_sample_total,
            'total_experiences': self._experience_count,
            'is_trained': self._is_trained,
            'camera_accuracy': self._metrics.camera_accuracy,
            'driver_accuracy': self._metrics.driver_accuracy,
            'last_training': self._metrics.last_training.isoformat() if self._metrics.last_training and isinstance(self._metrics.last_training, datetime) else str(self._metrics.last_training) if self._metrics.last_training else None,
            'training_count': self._metrics.training_count,
            'ml_available': ML_AVAILABLE,
            'joblib_available': JOBLIB_AVAILABLE,
            'feature_count': len(self._feature_names),
            'model_load_status': self._model_load_status
        }
    
    def _check_and_train(self):
        """Check if training is needed and train if enough samples."""
        camera_ok = len(self._camera_experiences) >= self._training_threshold
        driver_ok = len(self._driver_experiences) >= self._training_threshold
        
        if camera_ok or driver_ok:
            self._schedule_training()
    
    def _schedule_training(self) -> bool:
        """Queue training to a background thread (non-blocking)."""
        if not self._training_lock.acquire(blocking=False):
            logger.debug("[LearningEngine] Training already in progress, skipping")
            return False

        def _run():
            try:
                self.train()
            except Exception as e:
                logger.error(f"[LearningEngine] Background training error: {e}")
            finally:
                self._training_lock.release()

        threading.Thread(target=_run, daemon=True).start()
        logger.info("[LearningEngine] Background training scheduled")
        return True
    
    def is_training(self) -> bool:
        """Whether background training is running."""
        return self._training_lock.locked()
    
    def save(self) -> bool:
        """
        Save models to disk using joblib (safe) or pickle fallback.
        
        Returns:
            True if save was successful
        """
        with self._save_lock:
            try:
                # Save models using joblib if available
                if JOBLIB_AVAILABLE:
                    if self._camera_model:
                        joblib.dump(self._camera_model, self.model_dir / 'camera_model.joblib')
                    if self._driver_model:
                        joblib.dump(self._driver_model, self.model_dir / 'driver_model.joblib')
                    if self._interval_model:
                        joblib.dump(self._interval_model, self.model_dir / 'interval_model.joblib')
                    if self._feature_scaler:
                        joblib.dump(self._feature_scaler, self.model_dir / 'feature_scaler.joblib')
                else:
                    # Fallback to pickle if joblib not available
                    save_data = {
                        'camera_model': self._camera_model,
                        'driver_model': self._driver_model,
                        'interval_model': self._interval_model,
                        'feature_scaler': self._feature_scaler,
                        'feature_names': self._feature_names,
                        'camera_classes': self._camera_classes,
                        'camera_to_idx': self._camera_to_idx,
                        'idx_to_camera': self._idx_to_camera,
                        'interval_classes': self._interval_classes,
                        'is_trained': self._is_trained
                    }
                    with open(self.model_dir / 'learning_engine.pkl', 'wb') as f:
                        pickle.dump(save_data, f)
                
                # Save metadata as JSON (always safe)
                metadata = {
                    'feature_names': self._feature_names,
                    'camera_classes': self._camera_classes,
                    'interval_classes': self._interval_classes,
                    'is_trained': self._is_trained,
                    'metrics': self._metrics.to_dict(),
                    'version': '2.0',
                    'saved_at': datetime.now().isoformat()
                }
                with open(self.model_dir / 'metadata.json', 'w', encoding='utf-8') as f:
                    json.dump(metadata, f, indent=2, ensure_ascii=False)
                
                # Save experiences as JSON with validation
                experiences_data = {
                    'version': '2.0',
                    'camera_experiences': [e.to_dict() for e in self._camera_experiences],
                    'driver_experiences': [e.to_dict() for e in self._driver_experiences],
                    'exported_at': datetime.now().isoformat()
                }
                with open(self.model_dir / 'experiences.json', 'w', encoding='utf-8') as f:
                    json.dump(experiences_data, f, indent=2, ensure_ascii=False, default=str)
                
                logger.info(f"[LearningEngine] Models saved to {self.model_dir}")
                return True
                
            except Exception as e:
                logger.error(f"[LearningEngine] Save error: {e}")
                return False
    
    def save_async(self):
        """Save models in background thread."""
        thread = threading.Thread(target=self.save, daemon=True)
        thread.start()
    
    def load(self) -> bool:
        """
        Load models from disk.
        
        Returns:
            True if load was successful
        """
        return self._try_load_models()
    
    def _try_load_models(self) -> bool:
        """Try to load existing models."""
        load_success = False
        load_errors = []
        
        try:
            # Try joblib first
            camera_path = self.model_dir / 'camera_model.joblib'
            if camera_path.exists() and JOBLIB_AVAILABLE:
                self._camera_model = _safe_load_model_file(camera_path)
                self._model_load_status['camera_model'] = 'loaded'
                logger.info(f"[LearningEngine] Loaded camera model from {camera_path}")
            elif not camera_path.exists():
                self._model_load_status['camera_model'] = 'none'
            else:
                self._model_load_status['camera_model'] = 'error'
                load_errors.append("Failed to load camera_model.joblib")
            
            driver_path = self.model_dir / 'driver_model.joblib'
            if driver_path.exists() and JOBLIB_AVAILABLE:
                self._driver_model = _safe_load_model_file(driver_path)
                self._model_load_status['driver_model'] = 'loaded'
                logger.info(f"[LearningEngine] Loaded driver model from {driver_path}")
            elif not driver_path.exists():
                self._model_load_status['driver_model'] = 'none'
            else:
                self._model_load_status['driver_model'] = 'error'
                load_errors.append("Failed to load driver_model.joblib")
            
            interval_path = self.model_dir / 'interval_model.joblib'
            if interval_path.exists() and JOBLIB_AVAILABLE:
                self._interval_model = _safe_load_model_file(interval_path)
                self._model_load_status['interval_model'] = 'loaded'
                logger.info(f"[LearningEngine] Loaded interval model from {interval_path}")
            elif not interval_path.exists():
                self._model_load_status['interval_model'] = 'none'
            else:
                self._model_load_status['interval_model'] = 'error'
                load_errors.append("Failed to load interval_model.joblib")
            
            scaler_path = self.model_dir / 'feature_scaler.joblib'
            if scaler_path.exists() and JOBLIB_AVAILABLE:
                self._feature_scaler = _safe_load_model_file(scaler_path)
                self._model_load_status['feature_scaler'] = 'loaded'
                logger.info(f"[LearningEngine] Loaded feature scaler from {scaler_path}")
            elif not scaler_path.exists():
                self._model_load_status['feature_scaler'] = 'none'
            else:
                self._model_load_status['feature_scaler'] = 'error'
                load_errors.append("Failed to load feature_scaler.joblib")
            
            # Check if at least one model loaded successfully
            if (self._camera_model or self._driver_model or self._interval_model):
                load_success = True
            
            # Try pickle fallback if no joblib models loaded. Note: save()
            # writes learning_engine.pkl precisely when joblib is missing, so
            # this fallback must run regardless of JOBLIB_AVAILABLE (previously
            # it was gated on it, making the .pkl fallback dead code).
            if not load_success:
                pkl_path = self.model_dir / 'learning_engine.pkl'
                if pkl_path.exists():
                    try:
                        save_data = _safe_load_model_file(pkl_path)
                        
                        self._camera_model = save_data.get('camera_model')
                        self._driver_model = save_data.get('driver_model')
                        self._interval_model = save_data.get('interval_model')
                        self._feature_scaler = save_data.get('feature_scaler')
                        self._feature_names = save_data.get('feature_names', [])
                        self._camera_classes = save_data.get('camera_classes', [])
                        self._camera_to_idx = save_data.get('camera_to_idx', {})
                        self._idx_to_camera = save_data.get('idx_to_camera', {})
                        self._interval_classes = save_data.get('interval_classes', [])
                        self._is_trained = save_data.get('is_trained', False)
                        
                        # Update status
                        if self._camera_model:
                            self._model_load_status['camera_model'] = 'loaded'
                        if self._driver_model:
                            self._model_load_status['driver_model'] = 'loaded'
                        if self._interval_model:
                            self._model_load_status['interval_model'] = 'loaded'
                        if self._feature_scaler:
                            self._model_load_status['feature_scaler'] = 'loaded'
                        
                        logger.info(f"[LearningEngine] Loaded models from pickle fallback")
                        load_success = True
                    except Exception as e:
                        load_errors.append(f"Pickle fallback failed: {e}")
            
            # Record errors if any
            if load_errors:
                self._model_load_status['last_load_error'] = '; '.join(load_errors)
                logger.warning(f"[LearningEngine] Model load errors: {load_errors}")
            
            # Load metadata
            metadata_path = self.model_dir / 'metadata.json'
            if metadata_path.exists():
                with open(metadata_path, 'r', encoding='utf-8') as f:
                    metadata = json.load(f)
                
                self._feature_names = metadata.get('feature_names', self._feature_names)
                self._camera_classes = metadata.get('camera_classes', self._camera_classes)
                self._interval_classes = metadata.get('interval_classes', self._interval_classes)
                self._is_trained = metadata.get('is_trained', self._is_trained)
                
                # Rebuild camera label mapping from persisted order
                if self._camera_classes:
                    self._camera_to_idx = {c: i for i, c in enumerate(self._camera_classes)}
                    self._idx_to_camera = {i: c for c, i in self._camera_to_idx.items()}
                
                if 'metrics' in metadata:
                    self._metrics = ModelMetrics.from_dict(metadata['metrics'])
                
                logger.info(f"[LearningEngine] Loaded metadata")
            
            # Load experiences with version validation
            exp_path = self.model_dir / 'experiences.json'
            if exp_path.exists():
                with open(exp_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                version = data.get('version', '1.0')
                if version in ('1.0', '2.0'):
                    # Clear existing experiences
                    self._camera_experiences.clear()
                    self._driver_experiences.clear()
                    
                    # Load camera experiences
                    for exp_dict in data.get('camera_experiences', []):
                        try:
                            exp = Experience.from_dict(exp_dict)
                            self._camera_experiences.append(exp)
                        except Exception as e:
                            logger.warning(f"[LearningEngine] Failed to load camera experience: {e}")
                    
                    # Load driver experiences
                    for exp_dict in data.get('driver_experiences', []):
                        try:
                            exp = Experience.from_dict(exp_dict)
                            self._driver_experiences.append(exp)
                        except Exception as e:
                            logger.warning(f"[LearningEngine] Failed to load driver experience: {e}")
                    
                    self._experience_count = len(self._camera_experiences) + len(self._driver_experiences)
                    self._camera_sample_total = len(self._camera_experiences)
                    self._driver_sample_total = len(self._driver_experiences)
                    logger.info(f"[LearningEngine] Loaded {len(self._camera_experiences)} camera and {len(self._driver_experiences)} driver experiences")
                else:
                    logger.warning(f"[LearningEngine] Unknown experiences version: {version}")
            
            # If we have models loaded, mark as trained
            if self._camera_model is not None or self._driver_model is not None:
                self._is_trained = True
            
            return load_success
            
        except Exception as e:
            logger.warning(f"[LearningEngine] Could not load models: {e}")
            return False
    
    def reset_learning(self):
        """Reset all learning data and models."""
        self._camera_experiences.clear()
        self._driver_experiences.clear()
        self._camera_model = None
        self._driver_model = None
        self._interval_model = None
        self._feature_scaler = None
        self._feature_names = []
        self._camera_classes = []
        self._camera_to_idx = {}
        self._idx_to_camera = {}
        self._interval_classes = []
        self._is_trained = False
        self._experience_count = 0
        self._camera_sample_total = 0
        self._driver_sample_total = 0
        self._metrics = ModelMetrics()
        
        # Remove saved files
        try:
            for pattern in ['*.joblib', '*.pkl', '*.json']:
                for f in self.model_dir.glob(pattern):
                    f.unlink(missing_ok=True)
        except Exception:
            pass
        
        logger.info("[LearningEngine] Learning reset")
    
    def export_experiences_csv(self, filepath: str):
        """Export experiences to CSV for external analysis."""
        try:
            import csv
            
            experiences = list(self._camera_experiences) + list(self._driver_experiences)
            if not experiences:
                logger.warning("[LearningEngine] No experiences to export")
                return False
            
            # Get all feature keys
            all_features = set()
            for exp in experiences:
                all_features.update(exp.features.keys())
            feature_keys = sorted(all_features)
            
            with open(filepath, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                
                # Header
                header = ['experience_id', 'decision_type', 'decision', 'feedback', 'interval_seconds', 'timestamp'] + feature_keys
                writer.writerow(header)
                
                # Data
                for exp in experiences:
                    row = [
                        exp.experience_id,
                        exp.decision_type,
                        str(exp.decision),
                        exp.feedback,
                        exp.interval_seconds or '',
                        exp.timestamp.isoformat()
                    ]
                    row.extend([exp.features.get(k, '') for k in feature_keys])
                    writer.writerow(row)
            
            logger.info(f"[LearningEngine] Exported {len(experiences)} experiences to {filepath}")
            return True
            
        except Exception as e:
            logger.error(f"[LearningEngine] Export error: {e}")
            return False
    
    def get_model_info(self) -> Dict[str, Any]:
        """Get detailed model information."""
        info = {
            'is_trained': self._is_trained,
            'camera_model_exists': self._camera_model is not None,
            'driver_model_exists': self._driver_model is not None,
            'interval_model_exists': self._interval_model is not None,
            'feature_count': len(self._feature_names),
            'camera_classes': self._camera_classes,
            'interval_classes': self._interval_classes
        }
        
        if self._camera_model and hasattr(self._camera_model, 'n_features_in_'):
            info['camera_n_features'] = self._camera_model.n_features_in_
        
        if self._driver_model and hasattr(self._driver_model, 'n_features_in_'):
            info['driver_n_features'] = self._driver_model.n_features_in_
        
        return info


# Module exports
__all__ = ['LearningEngine', 'Experience', 'ModelMetrics']