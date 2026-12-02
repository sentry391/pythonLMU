"""
LSTM Data Collector for LMU Broadcasting

Collects telemetry sequences and outcomes for training the LSTM model.
Saves data in JSON format for later processing.
"""

import json
import os
import time
from collections import deque
from datetime import datetime
from typing import List, Dict, Any, Optional
from loguru import logger


class LSTMDataCollector:
    """
    Collects training data for LSTM model.
    
    Buffers telemetry frames for each car and saves sequences
    when significant events (outcomes) occur.
    """
    
    def __init__(
        self, 
        save_dir: str = "data/lstm_training", 
        sequence_length: int = 30,
        batch_size: int = 50
    ):
        self.save_dir = save_dir
        self.sequence_length = sequence_length
        self.batch_size = batch_size
        
        self._buffers: Dict[int, deque] = {}
        self._samples_count = 0
        self._current_batch: List[Dict] = []
        
        os.makedirs(save_dir, exist_ok=True)
        logger.info(f"[LSTMDataCollector] Initialized (save_dir={save_dir}, seq_len={sequence_length})")
    
    def record_frame(self, slot_id: int, features: Dict[str, Any], session_info: Dict = None,
                     feature_vector: List = None):
        """
        Record a single frame of telemetry data for a car.

        Args:
            slot_id: Car slot ID
            features: Dict of telemetry features (e.g., position, speed, gaps)
            session_info: Optional session context (weather, flags)
            feature_vector: Optional pre-computed 32-dim normalized vector
                (see autopilot.lstm_predictor.extract_features). Persisted so the
                offline trainer consumes bit-identical inputs to live inference.
        """
        if slot_id not in self._buffers:
            self._buffers[slot_id] = deque(maxlen=self.sequence_length + 10)
        
        if 'timestamp' not in features:
            features['timestamp'] = time.time()
            
        self._buffers[slot_id].append({
            'features': features,
            'feature_vector': feature_vector,
            'session': session_info
        })
    
    def record_outcome(self, slot_id: int, outcome: Dict[str, Any]):
        """
        Record an outcome for the current sequence of a car.
        
        Triggers saving if the buffer has enough history.
        
        Args:
            slot_id: Car identifier
            outcome: Dict with keys like 'position_change', 'overtake_occurred', 
                     'incident_type', 'lap_time_change', etc.
        """
        if slot_id not in self._buffers:
            return
            
        buffer = list(self._buffers[slot_id])
        if len(buffer) < self.sequence_length:
            return  # Not enough history yet
            
        # Take the last sequence_length frames
        sequence_data = buffer[-self.sequence_length:]
        
        sample = {
            'slot_id': slot_id,
            'sequence': sequence_data,
            'outcome': outcome,
            'recorded_at': datetime.now().isoformat()
        }
        
        self._current_batch.append(sample)
        self._samples_count += 1
        
        logger.debug(
            f"[LSTMDataCollector] Recorded outcome for slot {slot_id}: "
            f"{outcome.get('event', 'unknown')}"
        )
        
        if len(self._current_batch) >= self.batch_size:
            self.save_batch()
    
    def save_batch(self):
        """Save collected samples to disk."""
        if not self._current_batch:
            return
            
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"training_batch_{timestamp}.json"
        filepath = os.path.join(self.save_dir, filename)
        
        try:
            with open(filepath, 'w') as f:
                json.dump(self._current_batch, f, indent=2)
            logger.info(f"[LSTMDataCollector] Saved {len(self._current_batch)} samples to {filepath}")
            self._current_batch = []
        except Exception as e:
            logger.error(f"[LSTMDataCollector] Failed to save batch: {e}")

    @property
    def total_samples(self) -> int:
        return self._samples_count
    
    def clear(self):
        """Clear all buffers and pending samples."""
        self._buffers.clear()
        self._current_batch.clear()
        logger.info("[LSTMDataCollector] Cleared all data")
