"""
LSTM Predictor for LMU Broadcasting Autopilot

Predicts future race states using sequential telemetry data.
Uses PyTorch for model definition and inference.
"""

import os
import time
import threading
import numpy as np
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Dict, Tuple, Optional, Any

from loguru import logger

# PyTorch availability check
TORCH_AVAILABLE = False
try:
    import torch
    import torch.nn as nn
    import torch.optim as optim
    from torch.utils.data import DataLoader, TensorDataset
    TORCH_AVAILABLE = True
    logger.info(f"[LSTMPredictor] PyTorch {torch.__version__} loaded successfully")
except Exception as e:
    logger.warning(f"[LSTMPredictor] PyTorch import failed: {e}. LSTM features disabled.")
    torch = None
    nn = None
    optim = None
    DataLoader = None
    TensorDataset = None


@dataclass
class LSTMPrediction:
    """Prediction output from LSTM model."""
    timestamp: datetime = field(default_factory=datetime.now)
    slot_id: int = 0
    
    # Position predictions (next 5, 10, 30 seconds)
    predicted_position_5s: int = 0
    predicted_position_10s: int = 0
    predicted_position_30s: int = 0
    
    # Overtake predictions
    overtake_probability: float = 0.0
    overtake_in_seconds: float = 0.0
    
    # Incident predictions
    incident_probability: float = 0.0
    incident_type: str = ""
    
    # Pace predictions
    predicted_next_lap_time: float = 0.0
    pace_trend: str = "stable"  # improving, stable, degrading
    
    # Battle predictions
    battle_intensity_trend: float = 0.0  # positive = increasing, negative = decreasing
    
    # Pit predictions
    pit_probability_next_lap: float = 0.0
    
    # Confidence
    confidence: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'timestamp': self.timestamp.isoformat(),
            'slot_id': self.slot_id,
            'predicted_position_5s': self.predicted_position_5s,
            'predicted_position_10s': self.predicted_position_10s,
            'predicted_position_30s': self.predicted_position_30s,
            'overtake_probability': self.overtake_probability,
            'overtake_in_seconds': self.overtake_in_seconds,
            'incident_probability': self.incident_probability,
            'incident_type': self.incident_type,
            'predicted_next_lap_time': self.predicted_next_lap_time,
            'pace_trend': self.pace_trend,
            'battle_intensity_trend': self.battle_intensity_trend,
            'pit_probability_next_lap': self.pit_probability_next_lap,
            'confidence': self.confidence
        }


if TORCH_AVAILABLE:
    class LSTMModel(nn.Module):
        """
        LSTM model for race state prediction.
        
        Input: Sequence of telemetry features for a car
        Output: Multiple predictions (position, overtake, incident, pace)
        """
        
        def __init__(
            self,
            input_size: int = 32,
            hidden_size: int = 64,
            num_layers: int = 2,
            output_size: int = 12,
            dropout: float = 0.2,
            bidirectional: bool = True
        ):
            super().__init__()
            
            self.hidden_size = hidden_size
            self.num_layers = num_layers
            self.bidirectional = bidirectional
            
            self.lstm = nn.LSTM(
                input_size=input_size,
                hidden_size=hidden_size,
                num_layers=num_layers,
                batch_first=True,
                dropout=dropout if num_layers > 1 else 0,
                bidirectional=bidirectional
            )
            
            self.dropout = nn.Dropout(dropout)
            
            lstm_output_size = hidden_size * (2 if bidirectional else 1)
            
            self.position_head = nn.Linear(lstm_output_size, 1)
            self.overtake_head = nn.Linear(lstm_output_size, 1)
            self.incident_head = nn.Linear(lstm_output_size, 5)
            self.pace_head = nn.Linear(lstm_output_size, 1)
            self.battle_trend_head = nn.Linear(lstm_output_size, 1)
            self.pit_head = nn.Linear(lstm_output_size, 1)
            
        def forward(self, x, hidden=None):
            lstm_out, hidden = self.lstm(x, hidden)
            last_out = lstm_out[:, -1, :]
            last_out = self.dropout(last_out)
            
            position = self.position_head(last_out)
            overtake = torch.sigmoid(self.overtake_head(last_out))
            incident = torch.softmax(self.incident_head(last_out), dim=-1)
            pace = self.pace_head(last_out)
            battle_trend = torch.tanh(self.battle_trend_head(last_out))
            pit = torch.sigmoid(self.pit_head(last_out))
            
            return position, overtake, incident, pace, battle_trend, pit, hidden


# 32-dim live feature vector. Both the inference path (LSTMPredictor internals)
# and the training-data collector use THIS function so training and running
# consume bit-identical inputs.
def extract_features(car, all_cars: List, session_info, battle_intensity: float) -> np.ndarray:
    features = []
    
    features.append(float(car.position))
    features.append(min(car.time_behind_leader, 999.0) / 100.0)
    features.append(min(car.time_behind_next, 10.0) / 10.0)
    
    features.append(min(car.last_lap_time, 999.0) / 200.0)
    features.append(min(car.best_lap_time, 999.0) / 200.0)
    features.append(car.lap_distance / 10000.0)
    
    features.append(min(car.speed, 350.0) / 350.0)
    features.append(car.fuel_fraction)
    features.append(getattr(car, 'battery_percent', 0.0) / 100.0)
    
    features.append(getattr(car, 'tire_wear_front', 0.0))
    features.append(getattr(car, 'tire_wear_rear', 0.0))
    
    features.append(1.0 if getattr(car, 'pitting', False) else 0.0)
    features.append(1.0 if getattr(car, 'is_on_track', True) else 0.0)
    features.append(min(max(car.position_change, -5), 5) / 5.0)
    
    features.append(battle_intensity)
    features.append(getattr(car, 'gap_trend', 0.0))
    
    if session_info:
        features.append(min(session_info.track_temp, 80.0) / 80.0 if hasattr(session_info, 'track_temp') else 0.5)
        features.append(session_info.raining if hasattr(session_info, 'raining') else 0.0)
        features.append(1.0 if getattr(session_info, 'is_fcy', False) else 0.0)
    else:
        features.extend([0.5, 0.0, 0.0])
    
    features.append(car.lap_distance / 10000.0)
    sector_progress = 0.0
    if car.sector == "S3": sector_progress = 1.0
    elif car.sector == "S2": sector_progress = 0.66
    elif car.sector == "S1": sector_progress = 0.33
    features.append(sector_progress)
    
    pace_delta = (car.last_lap_time - car.best_lap_time) / car.best_lap_time if car.best_lap_time > 0 else 0
    features.append(min(max(pace_delta, -0.1), 0.1))
    features.append(getattr(car, 'consistency', 0.5))
    features.append(getattr(car, 'volatility', 0.0))
    
    total_in_class = sum(1 for c in all_cars if c.car_class_raw == car.car_class_raw)
    position_in_class = sum(1 for c in all_cars if c.car_class_raw == car.car_class_raw and c.position < car.position) + 1
    features.append(position_in_class / max(total_in_class, 1))
    features.append(total_in_class / len(all_cars) if all_cars else 0)
    
    features.append(min(car.stint_laps, 50) / 50.0)
    features.append(min(car.pit_stop_count, 10) / 10.0)
    
    features.append(min(car.penalties, 10) / 10.0)
    features.append(min(getattr(car, 'cuts', 0), 20) / 20.0)
    features.append(1.0 if getattr(car, 'has_incident', False) else 0.0)
    features.append(0.0) # Padding to 32
    
    return np.array(features[:32], dtype=np.float32)


class LSTMPredictor:
    """
    LSTM-based predictor for race dynamics.
    
    Maintains sequence history for each car and makes predictions
    using the trained model.
    """
    
    FEATURE_NAMES = [
        'position', 'time_behind_leader', 'time_behind_next',
        'last_lap_time', 'best_lap_time', 'lap_distance',
        'speed', 'fuel_fraction', 'battery_percent',
        'tire_wear_front', 'tire_wear_rear',
        'is_pitting', 'is_on_track', 'position_change',
        'battle_intensity', 'gap_trend',
        'track_temp', 'raining', 'is_fcy',
        'lap_progress', 'sectors_completed',
        'pace_delta', 'consistency', 'volatility',
        'class_position', 'total_cars_in_class',
        'stint_laps', 'pit_stop_count',
        'penalties', 'cuts', 'has_incident', 'dummy'
    ]
    
    def __init__(
        self,
        model: Optional[Any] = None,
        sequence_length: int = 30,
        prediction_horizon: int = 10,
        device: str = "cuda" if (TORCH_AVAILABLE and torch.cuda.is_available()) else "cpu"
    ):
        self.sequence_length = sequence_length
        self.prediction_horizon = prediction_horizon
        self.device = device
        self.is_available = TORCH_AVAILABLE
        
        if TORCH_AVAILABLE:
            if model is None:
                self.model = LSTMModel().to(device)
            else:
                self.model = model.to(device)
            self.model.eval()
        else:
            self.model = None
        
        self._car_history: Dict[int, deque] = {}
        self._max_history = sequence_length * 2
        self._predictions: Dict[int, LSTMPrediction] = {}
        self._prediction_lock = threading.Lock()
        self._last_prune_time = 0.0
        
        self._training_sequences: List[np.ndarray] = []
        self._training_targets: List[np.ndarray] = []
        
        self._inference_count = 0
        self._avg_inference_time_ms = 0.0
        self._diagnostic_lock = threading.Lock()
        self._recent_inference_ms = deque(maxlen=1024)
        self._inference_errors = 0
        
        logger.info(f"[LSTMPredictor] Initialized (PyTorch: {TORCH_AVAILABLE}, Device: {device})")
    
    def update_car_state(self, car, all_cars: List, session_info, battle_intensity: float):
        if not self.is_available:
            return
            
        # Evict history for cars that left the session (DNF/retired) so the
        # dict does not grow without bound over a long race (H11). Pruned at
        # most once per second to keep the per-car loop cheap.
        now = time.monotonic()
        if now - self._last_prune_time > 1.0:
            self._last_prune_time = now
            live_slots = {c.slot_id for c in all_cars}
            for slot_id in [s for s in self._car_history if s not in live_slots]:
                self._car_history.pop(slot_id, None)
                self._predictions.pop(slot_id, None)

        slot_id = car.slot_id
        if slot_id not in self._car_history:
            self._car_history[slot_id] = deque(maxlen=self._max_history)
        
        features = self._extract_features(car, all_cars, session_info, battle_intensity)
        self._car_history[slot_id].append(features)
        
        if len(self._car_history[slot_id]) >= self.sequence_length:
            prediction = self._predict_car(slot_id)
            if prediction:
                with self._prediction_lock:
                    self._predictions[slot_id] = prediction
    
    def _extract_features(self, car, all_cars: List, session_info, battle_intensity: float) -> np.ndarray:
        # Delegates to the module-level extract_features so the training-data
        # collector and the live inference path share identical inputs.
        return extract_features(car, all_cars, session_info, battle_intensity)
    
    def _predict_car(self, slot_id: int) -> Optional[LSTMPrediction]:
        if not self.is_available or slot_id not in self._car_history:
            return None
        
        history = list(self._car_history[slot_id])
        if len(history) < self.sequence_length:
            return None
        
        start_time = time.perf_counter()
        sequence = np.array(history[-self.sequence_length:], dtype=np.float32)
        sequence = sequence.reshape(1, self.sequence_length, -1)
        
        try:
            sequence_tensor = torch.FloatTensor(sequence).to(self.device)
            
            with torch.no_grad():
                position, overtake, incident, pace, battle_trend, pit, _ = self.model(sequence_tensor)
            
            pred_position = int(position.item() * len(self._car_history))
            pred_overtake_prob = overtake.item()
            incident_probs = incident.cpu().numpy()[0]
            pred_pace = pace.item() * 200
            pred_battle_trend = battle_trend.item()
            pred_pit_prob = pit.item()
            
            # Position head is trained on normalized position change (gains in
            # [-1,1] scaled by +-6). Map it back to concrete future positions
            # relative to the CURRENT position captured in the sequence.
            predicted_gain = max(-1.0, min(1.0, position.item()))
            current_position = int(history[-1][0])
            
            def _pos_after(_delta: int) -> int:
                return max(1, int(round(current_position - predicted_gain * _delta)))
            
            incident_types = ["accident", "spin", "off_track", "contact", "penalty"]
            pred_incident_type = incident_types[np.argmax(incident_probs)] if max(incident_probs) > 0.5 else ""
            pred_incident_prob = max(incident_probs)
            
            confidence = self._calculate_confidence(incident_probs, overtake.item(), pit.item())
            
            if pred_pace < 0: pace_trend = "improving"
            elif pred_pace > 0.5: pace_trend = "degrading"
            else: pace_trend = "stable"
            
            inference_ms = (time.perf_counter() - start_time) * 1000
            with self._diagnostic_lock:
                self._inference_count += 1
                self._avg_inference_time_ms += (inference_ms - self._avg_inference_time_ms) / self._inference_count
                self._recent_inference_ms.append(inference_ms)
            
            return LSTMPrediction(
                slot_id=slot_id,
                predicted_position_5s=_pos_after(1),
                predicted_position_10s=_pos_after(2),
                predicted_position_30s=_pos_after(3),
                overtake_probability=pred_overtake_prob,
                overtake_in_seconds=3.0 if pred_overtake_prob > 0.7 else 0,
                incident_probability=pred_incident_prob,
                incident_type=pred_incident_type,
                predicted_next_lap_time=pred_pace,
                pace_trend=pace_trend,
                battle_intensity_trend=pred_battle_trend,
                pit_probability_next_lap=pred_pit_prob,
                confidence=confidence
            )
        except Exception as e:
            with self._diagnostic_lock:
                self._inference_errors += 1
            logger.error(f"[LSTMPredictor] Inference error for slot {slot_id}: {e}")
            return None
    
    def _calculate_confidence(self, incident_probs, overtake_prob, pit_prob) -> float:
        max_incident_prob = max(incident_probs)
        decisiveness = (
            abs(overtake_prob - 0.5) * 2 +
            abs(pit_prob - 0.5) * 2 +
            abs(max_incident_prob - 0.5) * 2
        ) / 3
        return min(0.95, max(0.3, decisiveness))
    
    def get_prediction(self, slot_id: int) -> Optional[LSTMPrediction]:
        with self._prediction_lock:
            return self._predictions.get(slot_id)
    
    def get_all_predictions(self) -> Dict[int, LSTMPrediction]:
        with self._prediction_lock:
            return dict(self._predictions)
    
    def get_top_overtake_candidates(self, limit: int = 3) -> List[Tuple[int, float]]:
        candidates = []
        with self._prediction_lock:
            for slot_id, pred in self._predictions.items():
                if pred.overtake_probability > 0.6:
                    candidates.append((slot_id, pred.overtake_probability))
        return sorted(candidates, key=lambda x: x[1], reverse=True)[:limit]
    
    def get_high_incident_risk(self, threshold: float = 0.7) -> List[Tuple[int, float, str]]:
        risks = []
        with self._prediction_lock:
            for slot_id, pred in self._predictions.items():
                if pred.incident_probability > threshold:
                    risks.append((slot_id, pred.incident_probability, pred.incident_type))
        return sorted(risks, key=lambda x: x[1], reverse=True)
    
    def save_model(self, filepath: str):
        if not self.is_available: return
        os.makedirs(os.path.dirname(filepath) if os.path.dirname(filepath) else ".", exist_ok=True)
        torch.save({
            'model_state_dict': self.model.state_dict(),
            'sequence_length': self.sequence_length,
            'feature_names': self.FEATURE_NAMES
        }, filepath)
        logger.info(f"[LSTMPredictor] Model saved to {filepath}")
    
    def load_model(self, filepath: str) -> bool:
        if not self.is_available: return False
        if not os.path.exists(filepath):
            logger.warning(f"[LSTMPredictor] Model file not found: {filepath}")
            return False
        try:
            checkpoint = torch.load(filepath, map_location=self.device, weights_only=True)
            if checkpoint.get("experimental") is True or checkpoint.get("schema_version") == 2:
                logger.warning("[LSTMPredictor] Experimental v2 candidate not approved for live inference")
                return False
            if checkpoint.get("sequence_length") != self.sequence_length or checkpoint.get("feature_names") != self.FEATURE_NAMES:
                logger.warning("[LSTMPredictor] Incompatible model sequence length or feature schema")
                return False
            self.model.load_state_dict(checkpoint['model_state_dict'])
            self.model.to(self.device)
            self.model.eval()
            logger.info(f"[LSTMPredictor] Model loaded from {filepath}")
            return True
        except Exception as e:
            logger.error(f"[LSTMPredictor] Failed to load model: {e}")
            return False
    
    def performance_snapshot(self):
        """Bounded, thread-safe aggregate; no car IDs, features or outputs."""
        with self._diagnostic_lock:
            samples = sorted(self._recent_inference_ms)
            return {
                "device": str(self.device),
                "inference_count": self._inference_count,
                "inference_errors": self._inference_errors,
                "mean_ms": self._avg_inference_time_ms if self._inference_count else None,
                "recent_samples": len(samples),
                "recent_p50_ms": float(np.median(samples)) if samples else None,
                "recent_p95_ms": samples[int(.95 * (len(samples) - 1))] if samples else None,
                "recent_max_ms": samples[-1] if samples else None,
            }

    def get_stats(self) -> Dict[str, Any]:
        return {
            'is_available': self.is_available,
            'inference_count': self._inference_count,
            'avg_inference_time_ms': self._avg_inference_time_ms,
            'active_cars': len(self._car_history),
            'predictions_available': len(self._predictions),
            'device': self.device
        }
