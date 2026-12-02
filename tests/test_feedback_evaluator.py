"""
Tests for Feedback Evaluator Module

This module tests the FeedbackEvaluator class.
"""

import pytest
import sys
import os
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from core.feedback_evaluator import FeedbackEvaluator, DecisionOutcome, OvertakeInfo, BattleInfo


class TestFeedbackEvaluator:
    """Test cases for FeedbackEvaluator."""
    
    def setup_method(self):
        self.evaluator = FeedbackEvaluator()
    
    def test_initialization(self):
        assert self.evaluator is not None
        assert self.evaluator.battle_threshold == 1.5
        assert self.evaluator.min_overtake_interval == 3.0
    
    def test_evaluate_camera_no_action(self):
        """Test camera evaluation with no action."""
        cars_before = [
            {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'pitting': False},
            {'slot_id': 2, 'position': 2, 'time_behind_leader': 1.0, 'pitting': False},
        ]
        
        cars_after = [
            {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'pitting': False},
            {'slot_id': 2, 'position': 2, 'time_behind_leader': 1.2, 'pitting': False},
        ]
        
        outcome = self.evaluator.evaluate_camera_decision(
            camera='CIRCUITO',
            situation={'incident_count': 0},
            before_state=cars_before,
            after_state=cars_after,
            focused_car_id=1
        )
        
        assert isinstance(outcome, DecisionOutcome)
        assert 0 <= outcome.score <= 1
    
    def test_evaluate_camera_overtake_captured(self):
        """Test camera evaluation when overtake is captured."""
        cars_before = [
            {'slot_id': 1, 'position': 2, 'time_behind_leader': 1.0, 'pitting': False},
            {'slot_id': 2, 'position': 1, 'time_behind_leader': 0, 'pitting': False},
        ]
        
        cars_after = [
            {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'pitting': False},
            {'slot_id': 2, 'position': 2, 'time_behind_leader': 0.5, 'pitting': False},
        ]
        
        outcome = self.evaluator.evaluate_camera_decision(
            camera='CIRCUITO',
            situation={'incident_count': 0},
            before_state=cars_before,
            after_state=cars_after,
            focused_car_id=1
        )
        
        assert outcome.score > 0.5
        assert 'overtake' in ' '.join(outcome.reasons).lower()
    
    def test_evaluate_camera_pitstop(self):
        """Test camera evaluation when pit stop is captured."""
        cars_before = [
            {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'pitting': False},
            {'slot_id': 2, 'position': 2, 'time_behind_leader': 2.0, 'pitting': False},
        ]
        
        cars_after = [
            {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'pitting': True},
            {'slot_id': 2, 'position': 2, 'time_behind_leader': 2.0, 'pitting': False},
        ]
        
        outcome = self.evaluator.evaluate_camera_decision(
            camera='PITSTOP',
            situation={'incident_count': 0},
            before_state=cars_before,
            after_state=cars_after,
            focused_car_id=1
        )
        
        assert 'pit' in ' '.join(outcome.reasons).lower()
    
    def test_evaluate_driver_no_change(self):
        """Test driver evaluation with no changes."""
        cars_before = [
            {'slot_id': 1, 'position': 5, 'time_behind_leader': 10.0, 'best_lap_time': 90.0, 'pitting': False},
        ]
        
        cars_after = [
            {'slot_id': 1, 'position': 5, 'time_behind_leader': 10.0, 'best_lap_time': 90.0, 'pitting': False},
        ]
        
        outcome = self.evaluator.evaluate_driver_decision(
            slot_id=1,
            before_cars=cars_before,
            after_cars=cars_after,
            before_focused_time=datetime.now(),
            after_focused_time=datetime.now()
        )
        
        assert isinstance(outcome, DecisionOutcome)
        assert 0 <= outcome.score <= 1
    
    def test_evaluate_driver_overtake(self):
        """Test driver evaluation when driver overtakes."""
        cars_before = [
            {'slot_id': 1, 'position': 3, 'time_behind_leader': 5.0, 'time_behind_next': 2.0, 'best_lap_time': 90.0, 'pitting': False},
            {'slot_id': 2, 'position': 2, 'time_behind_leader': 3.0, 'time_behind_next': 3.0, 'best_lap_time': 89.0, 'pitting': False},
        ]
        
        cars_after = [
            {'slot_id': 1, 'position': 2, 'time_behind_leader': 3.0, 'time_behind_next': 2.0, 'best_lap_time': 90.0, 'pitting': False},
            {'slot_id': 2, 'position': 3, 'time_behind_leader': 5.0, 'time_behind_next': 5.0, 'best_lap_time': 89.0, 'pitting': False},
        ]
        
        outcome = self.evaluator.evaluate_driver_decision(
            slot_id=1,
            before_cars=cars_before,
            after_cars=cars_after,
            before_focused_time=datetime.now(),
            after_focused_time=datetime.now()
        )
        
        assert outcome.success
        assert 'overtake' in ' '.join(outcome.reasons).lower()
    
    def test_evaluate_driver_time_improvement(self):
        """Test driver evaluation with time improvement."""
        cars_before = [
            {'slot_id': 5, 'position': 10, 'time_behind_leader': 30.0, 'time_behind_next': 3.0, 'best_lap_time': 92.0, 'pitting': False},
        ]
        
        cars_after = [
            {'slot_id': 5, 'position': 10, 'time_behind_leader': 30.0, 'time_behind_next': 3.0, 'best_lap_time': 88.0, 'pitting': False},
        ]
        
        outcome = self.evaluator.evaluate_driver_decision(
            slot_id=5,
            before_cars=cars_before,
            after_cars=cars_after,
            before_focused_time=datetime.now(),
            after_focused_time=datetime.now()
        )
        
        assert 'time' in ' '.join(outcome.reasons).lower()
    
    def test_evaluate_driver_penalty(self):
        """Test driver evaluation when pitting."""
        cars_before = [
            {'slot_id': 3, 'position': 3, 'time_behind_leader': 5.0, 'time_behind_next': 2.0, 'best_lap_time': 90.0, 'pitting': False},
        ]
        
        cars_after = [
            {'slot_id': 3, 'position': 3, 'time_behind_leader': 5.0, 'time_behind_next': 2.0, 'best_lap_time': 90.0, 'pitting': True},
        ]
        
        outcome = self.evaluator.evaluate_driver_decision(
            slot_id=3,
            before_cars=cars_before,
            after_cars=cars_after,
            before_focused_time=datetime.now(),
            after_focused_time=datetime.now()
        )
        
        assert 'pit' in ' '.join(outcome.reasons).lower()
        assert outcome.score < 0.5
    
    def test_detect_overtakes(self):
        """Test overtake detection."""
        before = [
            {'slot_id': 1, 'position': 2},
            {'slot_id': 2, 'position': 1},
            {'slot_id': 3, 'position': 3},
        ]
        
        after = [
            {'slot_id': 1, 'position': 1},
            {'slot_id': 2, 'position': 2},
            {'slot_id': 3, 'position': 3},
        ]
        
        overtakes = self.evaluator._detect_overtakes(before, after)
        
        assert len(overtakes) >= 1
        assert any(o.overtaking_slot_id == 1 for o in overtakes)
    
    def test_detect_battles(self):
        """Test battle detection."""
        cars = [
            {'slot_id': 1, 'position': 1, 'driver_name': 'Driver A', 'time_behind_next': 0.5},
            {'slot_id': 2, 'position': 2, 'driver_name': 'Driver B', 'time_behind_next': 1.0},
            {'slot_id': 3, 'position': 3, 'driver_name': 'Driver C', 'time_behind_next': 5.0},
        ]
        
        battles = self.evaluator._detect_battles(cars)
        
        # Should detect at least one battle (gap < 1.5s)
        assert len(battles) >= 1
        assert battles[0].gap < 1.5
    
    def test_detect_pitstops(self):
        """Test pit stop detection."""
        before = [
            {'slot_id': 1, 'pitting': False},
            {'slot_id': 2, 'pitting': False},
        ]
        
        after = [
            {'slot_id': 1, 'pitting': True},
            {'slot_id': 2, 'pitting': False},
        ]
        
        pit_starts = self.evaluator._detect_pit_stops(before, after)
        
        assert 1 in pit_starts
        assert 2 not in pit_starts
    
    def test_reset(self):
        """Test reset method."""
        self.evaluator.reset()
        
        assert len(self.evaluator._overtakes) == 0
        assert len(self.evaluator._battles) == 0


class TestDecisionOutcome:
    """Test cases for DecisionOutcome."""
    
    def test_success_property(self):
        outcome = DecisionOutcome(score=0.8)
        assert outcome.success
        assert outcome.is_positive
        
        outcome = DecisionOutcome(score=0.3)
        assert not outcome.success
        assert not outcome.is_positive
        
        outcome = DecisionOutcome(score=0.5)
        assert outcome.success  # >= 0.5 is success
    
    def test_to_dict(self):
        outcome = DecisionOutcome(
            score=0.7,
            breakdown={'test': 0.5},
            reasons=['Test reason']
        )
        
        data = outcome.to_dict()
        
        assert data['score'] == 0.7
        assert data['success'] is True
        assert 'test' in data['breakdown']
        assert 'Test reason' in data['reasons']


class TestOvertakeInfo:
    """Test cases for OvertakeInfo."""
    
    def test_overtaker_gain(self):
        overtake = OvertakeInfo(
            overtaking_slot_id=1,
            overtaken_slot_id=2,
            position_before=3,
            position_after=1
        )
        
        assert overtake.overtaker_gain == 2


class TestBattleInfo:
    """Test cases for BattleInfo."""
    
    def test_creation(self):
        battle = BattleInfo(
            car1_slot_id=1,
            car2_slot_id=2,
            car1_name='Driver A',
            car2_name='Driver B',
            gap=0.8
        )
        
        assert battle.car1_slot_id == 1
        assert battle.gap == 0.8


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
