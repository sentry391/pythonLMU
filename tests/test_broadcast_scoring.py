from types import SimpleNamespace

import pytest

from autopilot.battle_tracker import BattleTracker
from autopilot.lstm_integrator import LSTMIntegrator


class Predictor:
    def __init__(self, prediction=None):
        self.prediction = prediction

    def get_prediction(self, slot_id):
        return self.prediction


def test_lstm_preserves_scores_without_prediction():
    integrator = LSTMIntegrator(Predictor())
    candidates = [SimpleNamespace(slot_id=1, score=90.0),
                  SimpleNamespace(slot_id=2, score=40.0)]
    assert integrator.get_integrated_driver_scores(candidates, 0, {}) == {1: 90.0, 2: 40.0}


def test_lstm_weight_applies_adjustment_in_points():
    prediction = SimpleNamespace(confidence=0.9, overtake_probability=0.8,
                                 pace_trend="stable", incident_probability=0.1,
                                 battle_intensity_trend=0.0)
    integrator = LSTMIntegrator(Predictor(prediction), lstm_weight=0.25)
    scores = integrator.get_integrated_driver_scores(
        [SimpleNamespace(slot_id=1, score=70.0)], 0, {})
    assert scores[1] == pytest.approx(73.0)


class Car(SimpleNamespace):
    def safe_get(self, name, default=None):
        return getattr(self, name, default)


def car(slot, position, gap):
    return Car(slot_id=slot, position=position, time_behind_leader=gap,
               driver_name=f"Driver {slot}", car_class_raw="Hypercar",
               is_on_track=True)


def test_battle_tracks_both_participants_and_releases_slots():
    tracker = BattleTracker()
    tracker.update_battles([car(1, 1, 0), car(2, 2, 0.6)])
    battle = tracker.get_battle_for_car(1)
    assert battle is not None
    assert tracker.get_battle_for_car(2) is battle
    tracker.update_battles([car(2, 1, 0), car(1, 2, 0.7)])
    assert tracker.get_battle_for_car(2) is battle
    tracker.update_battles([car(1, 1, 0), car(2, 2, 4)])
    assert tracker.get_battle_for_car(1) is None
    assert tracker.get_battle_for_car(2) is None
    tracker.update_battles([car(1, 1, 0), car(3, 2, 0.5)])
    assert tracker.get_battle_for_car(3) is tracker.get_battle_for_car(1)
    assert tracker.get_battle_for_car(3) is not None
    tracker.update_battles([])
    assert tracker.get_all_active_battles() == []
