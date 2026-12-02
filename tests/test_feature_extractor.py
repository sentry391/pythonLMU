"""
Tests for Feature Extractor Module

This module tests the FeatureExtractor class.
"""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from core.feature_extractor import FeatureExtractor, RaceState


class TestFeatureExtractor:
    """Test cases for FeatureExtractor."""
    
    def setup_method(self):
        self.extractor = FeatureExtractor()
    
    def test_initialization(self):
        assert self.extractor is not None
        assert len(self.extractor.get_feature_names()) > 0
    
    def test_feature_names(self):
        names = self.extractor.get_feature_names()
        assert isinstance(names, list)
        assert len(names) > 0
        assert 'gap_to_leader' in names
    
    def test_extract_empty_state(self):
        state = RaceState(
            cars=[],
            session_time=0,
            lap_number=0,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        features = self.extractor.extract(state)
        assert isinstance(features, dict)
        assert len(features) == len(self.extractor.get_feature_names())
    
    def test_extract_with_cars(self):
        state = RaceState(
            cars=[
                {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 0, 'pitting': False, 'laps_completed': 10},
                {'slot_id': 2, 'position': 2, 'time_behind_leader': 1.5, 'time_behind_next': 1.5, 'pitting': False, 'laps_completed': 10},
            ],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        features = self.extractor.extract(state)
        assert isinstance(features, dict)
        assert features['gap_to_leader'] >= 0
    
    def test_extract_with_battle(self):
        state = RaceState(
            cars=[
                {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 0.5, 'pitting': False, 'laps_completed': 10},
                {'slot_id': 2, 'position': 2, 'time_behind_leader': 0.5, 'time_behind_next': 0.5, 'pitting': False, 'laps_completed': 10},
            ],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        features = self.extractor.extract(state)
        assert features['battle_count'] >= 1
    
    def test_extract_with_pitstop(self):
        state = RaceState(
            cars=[
                {'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 2.0, 'pitting': True, 'laps_completed': 10},
                {'slot_id': 2, 'position': 2, 'time_behind_leader': 2.0, 'time_behind_next': 2.0, 'pitting': False, 'laps_completed': 10},
            ],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        features = self.extractor.extract(state)
        assert features['pit_stop_count'] == 1
    
    def test_normalize_method(self):
        features = {'gap_to_leader': 30, 'gap_to_next': 5}
        normalized = self.extractor.normalize(features)
        for value in normalized.values():
            assert 0 <= value <= 1
    
    def test_reset(self):
        state = RaceState(
            cars=[{'slot_id': 1, 'position': 1, 'time_behind_leader': 0, 'time_behind_next': 0, 'pitting': False, 'laps_completed': 10}],
            session_time=1800,
            lap_number=10,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        
        self.extractor.extract(state)
        self.extractor.reset()
        
        features = self.extractor.extract(state)
        assert isinstance(features, dict)


class TestRaceState:
    def test_total_cars_property(self):
        state = RaceState(
            cars=[
                {'slot_id': 1, 'position': 1},
                {'slot_id': 2, 'position': 2},
            ],
            session_time=0,
            lap_number=0,
            track_status='green',
            weather='dry',
            is_racing=True
        )
        assert state.total_cars == 2
    
    def test_default_values(self):
        state = RaceState(cars=[])
        assert state.session_time == 0
        assert state.track_status == 'green'
        assert state.is_racing is True


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
