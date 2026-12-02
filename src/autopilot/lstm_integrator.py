"""
LSTM Integrator for LMU Broadcasting Autopilot

Combines LSTM predictions with the existing hybrid decision system
to provide proactive, forward-looking broadcasting decisions.
"""

from typing import List, Dict, Any, Optional
from loguru import logger


class LSTMIntegrator:
    """
    Integrates LSTM predictions with the existing hybrid decision system.
    
    Combines Markov, adaptive weights, ML, and LSTM predictions for optimal decisions.
    """
    
    def __init__(
        self,
        lstm_predictor,
        hybrid_decision_system=None,
        lstm_weight: float = 0.25,
        min_confidence: float = 0.6
    ):
        self._lstm = lstm_predictor
        self._hybrid = hybrid_decision_system
        self._lstm_weight = lstm_weight
        self._min_confidence = min_confidence
        
        self._lstm_correct_predictions = 0
        self._lstm_total_predictions = 0
        
        logger.info(f"[LSTMIntegrator] Initialized (weight={lstm_weight}, min_conf={min_confidence})")
    
    def get_integrated_driver_scores(
        self,
        candidates: List,
        current_focus: int,
        features: Dict[str, float]
    ) -> Dict[int, float]:
        """
        Get driver scores combining LSTM predictions with existing system.
        """
        scores = {}
        
        for candidate in candidates:
            slot_id = getattr(candidate, 'slot_id', 0)
            if slot_id == 0:
                continue
            
            # Base score (from existing scoring)
            base_score = getattr(candidate, 'score', 0.5)
            
            # LSTM adjustment
            lstm_adjustment = 0.0
            lstm_pred = self._lstm.get_prediction(slot_id)
            
            if lstm_pred and lstm_pred.confidence >= self._min_confidence:
                self._lstm_total_predictions += 1
                
                # Fractional adjustments on the same 0-1 scale as base_score
                # (H4): raw values (20/10/15) dwarfed the normalized base and
                # made the blend meaningless.
                
                # Boost score for high overtake probability
                if lstm_pred.overtake_probability > 0.7:
                    lstm_adjustment += 0.15 * lstm_pred.overtake_probability
                
                # Boost for improving pace
                if lstm_pred.pace_trend == "improving":
                    lstm_adjustment += 0.10
                
                # Penalty for high incident risk
                if lstm_pred.incident_probability > 0.6:
                    lstm_adjustment -= 0.20 * lstm_pred.incident_probability
                
                # Adjust for battle trend (tanh output in [-1, 1])
                lstm_adjustment += lstm_pred.battle_intensity_trend * 0.05
            
            # Combine scores
            final_score = max(0.0, min(1.0, base_score + lstm_adjustment))
            scores[slot_id] = final_score
        
        return scores
    
    def get_integrated_camera_decision(
        self,
        situation: str,
        current_camera: str,
        features: Dict[str, float],
        ml_prediction: str = "",
        ml_confidence: float = 0.0
    ) -> str:
        """
        Get camera decision combining LSTM predictions.
        """
        # Get base decision from hybrid system
        base_camera = current_camera
        if self._hybrid:
            base_camera = self._hybrid.decide_camera(
                situation, current_camera, features, ml_prediction, ml_confidence
            )
        
        # Check LSTM predictions for high-value content
        high_risk_cars = self._lstm.get_high_incident_risk(threshold=0.7)
        overtake_candidates = self._lstm.get_top_overtake_candidates(limit=3)
        
        lstm_camera = base_camera
        
        # If high incident risk, prioritize circuit view
        if high_risk_cars and situation != "incident":
            lstm_camera = "CIRCUITO"
            logger.info(f"[LSTMIntegrator] High incident risk detected, using CIRCUITO")
        
        # If imminent overtake, consider close camera
        elif overtake_candidates and overtake_candidates[0][1] > 0.8:
            if base_camera != "Piloto":
                lstm_camera = "Piloto"
                logger.info(f"[LSTMIntegrator] Imminent overtake (prob={overtake_candidates[0][1]:.2f}), using Piloto")
        
        # Track LSTM decisions for learning
        if lstm_camera != base_camera:
            self._lstm_total_predictions += 1
        
        return lstm_camera
    
    def update_feedback(self, was_correct: bool, prediction_type: str):
        """Update LSTM performance metrics based on feedback."""
        self._lstm_total_predictions += 1
        if was_correct:
            self._lstm_correct_predictions += 1
    
    @property
    def lstm_accuracy(self) -> float:
        """Get LSTM prediction accuracy."""
        if self._lstm_total_predictions == 0:
            return 0.0
        return self._lstm_correct_predictions / self._lstm_total_predictions
    
    def get_stats(self) -> Dict[str, Any]:
        """Get integration statistics."""
        return {
            'lstm_weight': self._lstm_weight,
            'lstm_accuracy': self.lstm_accuracy,
            'lstm_predictions': self._lstm_total_predictions,
            'lstm_correct': self._lstm_correct_predictions
        }
