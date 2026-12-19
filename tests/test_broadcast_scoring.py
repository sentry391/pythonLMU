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


def test_overtake_prediction_uses_same_class_and_correct_direction(monkeypatch):
    from autopilot.overtake_predictor import OvertakePredictor, OvertakePrediction

    predictor = OvertakePredictor()
    calls = []

    def predict(chaser, leader, calculate_trend=True):
        calls.append((chaser.slot_id, leader.slot_id))
        return OvertakePrediction(chaser_id=chaser.slot_id,
                                  leader_id=leader.slot_id, likelihood=0.9)

    monkeypatch.setattr(predictor, "predict_overtake", predict)
    cars = [car(1, 1, 0), car(2, 2, 0.2), car(3, 3, 0.6)]
    cars[1].car_class_raw = "GT3"
    for vehicle in cars:
        vehicle.laps_completed = 10
    predictions = predictor.get_all_predictions(cars)
    assert calls == [(3, 1)]
    assert len(predictions) == 1

    calls.clear()
    cars[2].laps_completed = 9
    assert predictor.get_all_predictions(cars) == []
    assert calls == []


def test_scalar_proximity_includes_following_car():
    from autopilot.driver_autopilot_core import DriverAutopilotCore

    leader, chaser = car(1, 1, 0), car(2, 2, 0.4)
    leader.time_behind_next = 0.0
    chaser.time_behind_next = 0.4
    score = DriverAutopilotCore._calculate_proximity_score(None, leader, [leader, chaser])
    assert score == pytest.approx(1.0 - 0.4 / 3.0)


def test_vectorized_proximity_includes_following_car():
    import numpy as np
    from autopilot.vectorized_scorer import VectorizedScorer

    scorer = VectorizedScorer()
    scores = scorer._vectorized_proximity(
        np.array([0.0, 0.4]), np.array([0.0, 0.4]), np.array([1, 2]))
    assert scores[0] == pytest.approx(1.0 - 0.4 / 3.0)


def test_category_leaders_have_equal_position_priority():
    from autopilot.class_position_scoring import position_metrics, sporting_position_score
    cars = [car(1, 1, 0), car(2, 2, 1), car(25, 25, 80), car(26, 26, 81)]
    for vehicle in cars[2:]:
        vehicle.car_class_raw = "LMGT3"
    metrics = position_metrics(cars)
    assert sporting_position_score(*metrics[1]) == sporting_position_score(*metrics[25]) == 1.0
    assert sporting_position_score(*metrics[2]) == sporting_position_score(*metrics[26])


def test_explicit_category_rank_is_retained_when_leader_missing():
    from autopilot.class_position_scoring import position_metrics
    vehicle = car(25, 25, 80)
    vehicle.car_class_raw = "LMGT3"
    vehicle.position_in_class = 3
    assert position_metrics([vehicle])[25][0] == 3


@pytest.mark.parametrize("intense, imminent, expected", [
    (False, False, 12.0),
    (True, False, 16.0),
    (True, True, 20.0),
])
def test_sporting_shot_minimum(intense, imminent, expected):
    from autopilot.driver_autopilot_core import DriverAutopilotCore
    battle = SimpleNamespace(is_active=True, is_intense=intense,
                             car1_id=3, car2_id=4,
                             car1_class="Hypercar", car2_class="Hypercar")
    prediction = SimpleNamespace(chaser_id=4, leader_id=3)
    pilot = SimpleNamespace(
        _use_enhanced=True,
        _battle_tracker=SimpleNamespace(get_battle_for_car=lambda slot: battle),
        _overtake_predictor=SimpleNamespace(
            get_imminent_overtakes=lambda: [prediction] if imminent else []),
        get_cars_from_buffer=lambda: [car(i, i, i * 0.3) for i in range(1, 5)],
    )
    assert DriverAutopilotCore._sporting_shot_minimum(pilot, 3) == expected


def test_category_lead_battle_receives_extended_protection():
    from autopilot.driver_autopilot_core import DriverAutopilotCore
    cars = [car(1, 1, 0), car(25, 25, 80), car(26, 26, 80.4)]
    for vehicle in cars[1:]:
        vehicle.car_class_raw = "LMGT3"
    battle = SimpleNamespace(is_active=True, is_intense=True,
                             car1_id=25, car2_id=26,
                             car1_class="LMGT3", car2_class="LMGT3")
    pilot = SimpleNamespace(
        _use_enhanced=True,
        _battle_tracker=SimpleNamespace(get_battle_for_car=lambda slot: battle),
        _overtake_predictor=None,
        get_cars_from_buffer=lambda: cars,
    )
    assert DriverAutopilotCore._sporting_shot_minimum(pilot, 25) == 24.0
    assert DriverAutopilotCore._sporting_shot_minimum(pilot, 26) == 24.0


def test_shot_protection_blocks_early_switch():
    from datetime import datetime, timedelta
    from autopilot.driver_autopilot_core import DriverAutopilotCore
    pilot = SimpleNamespace(
        _last_focus_change_time=datetime.now() - timedelta(seconds=10),
        _get_min_stay_time=lambda: 4.0,
        _sporting_shot_minimum=lambda slot: 20.0,
        _get_change_ratio=lambda: 1.2,
        _random_mode=False,
    )
    assert not DriverAutopilotCore._should_change_car(pilot, 1, 2, 100, 50)
    pilot._last_focus_change_time = datetime.now() - timedelta(seconds=21)
    assert DriverAutopilotCore._should_change_car(pilot, 1, 2, 100, 50)
    pilot._last_focus_change_time = datetime.now() - timedelta(seconds=10)
    pilot._random_mode = True
    assert DriverAutopilotCore._should_change_car(pilot, 1, 2, 100, 50)


def test_class_coverage_retains_previous_screen_time():
    from autopilot.class_focus_tracker import ClassFocusTracker
    tracker = ClassFocusTracker()
    tracker.on_focus_changed("Hypercar", None)
    tracker.update_compensations(["Hypercar", "GT3"], 30.0)
    tracker.on_focus_changed("GT3", "Hypercar")
    tracker.update_compensations(["Hypercar", "GT3"], 10.0)
    percentages = tracker.get_focus_percentages()
    assert percentages["Hypercar"] == pytest.approx(75.0)
    assert percentages["GT3"] == pytest.approx(25.0)
    assert -0.15 <= tracker.get_adjustment("Hypercar") <= 0.25
    assert tracker.get_adjustment("LMP3") == 0.0
    tracker.reset()
    assert sum(tracker.get_focus_percentages().values()) == 0
    assert tracker.get_adjustment("GT3") == 0.0


def test_class_compensation_independent_of_update_frequency():
    from autopilot.class_focus_tracker import ClassFocusTracker
    tracker = ClassFocusTracker()
    for _ in range(8):
        tracker.update_compensations(["GT3"], 0.1)
    assert tracker.get_adjustment("GT3") == pytest.approx(0.01)


@pytest.mark.parametrize("status, allowed", [(False, True), (True, False), (None, False)])
def test_camera_requires_confirmed_live_mode(status, allowed):
    from autopilot.camera_autopilot import CameraAutopilot
    pilot = SimpleNamespace(_paused=False,
                            _client=SimpleNamespace(get_replay_status=lambda: status))
    assert CameraAutopilot._automatic_camera_allowed(pilot) is allowed
    pilot._paused = True
    assert not CameraAutopilot._automatic_camera_allowed(pilot)


def test_battle_across_interleaved_categories():
    tracker = BattleTracker()
    cars = [car(1, 1, 0), car(2, 2, 0.2), car(3, 3, 0.6)]
    cars[1].car_class_raw = "GT3"
    for vehicle in cars:
        vehicle.laps_completed = 10
    tracker.update_battles(cars)
    assert tracker.get_battle_for_car(1) is tracker.get_battle_for_car(3)
    assert tracker.get_battle_for_car(3) is not None
    assert tracker.get_battle_for_car(2) is None
    cars[2].laps_completed = 9
    tracker.update_battles(cars)
    assert not tracker.get_all_active_battles()


def test_battle_prefers_closest_pair_and_clears_when_all_off_track():
    tracker = BattleTracker()
    cars = [car(1, 1, 0), car(2, 2, 0.8), car(3, 3, 1.0)]
    tracker.update_battles(cars)
    assert tracker.get_battle_for_car(1) is None
    assert tracker.get_battle_for_car(2) is tracker.get_battle_for_car(3)
    assert tracker.get_battle_for_car(3) is not None
    for vehicle in cars:
        vehicle.is_on_track = False
    tracker.update_battles(cars)
    assert not tracker.get_all_active_battles()
    assert tracker.get_battle_for_car(3) is None


def test_overtake_pace_records_each_completed_lap_once():
    from autopilot.overtake_predictor import OvertakePredictor
    predictor = OvertakePredictor()
    vehicle = car(1, 1, 0)
    vehicle.laps_completed = 10
    vehicle.last_lap_time = 100.0
    for _ in range(20):
        predictor.update_lap_data(vehicle)
    assert len(predictor._car_lap_history[1]) == 1
    vehicle.laps_completed = 11
    vehicle.last_lap_time = 90.0
    for _ in range(20):
        predictor.update_lap_data(vehicle)
    assert predictor.get_average_pace(1) == 95.0
    vehicle.laps_completed = 1
    vehicle.last_lap_time = 110.0
    predictor.update_lap_data(vehicle)
    assert predictor.get_average_pace(1) == 110.0
    predictor.reset_gap_history()
    assert predictor.get_average_pace(1) == 0.0


def test_pack_tracks_all_close_same_class_rivals():
    tracker = BattleTracker()
    cars = [car(1, 1, 0), car(2, 2, 0.2), car(3, 3, 0.4), car(4, 4, 0.7)]
    cars[1].car_class_raw = "GT3"
    tracker.update_battles(cars)
    assert [tracker.get_pack_size(i) for i in (1, 3, 4)] == [3, 3, 3]
    assert tracker.get_pack_size(2) == 1
    cars[3].time_behind_leader = 5.0
    tracker.update_battles(cars)
    assert [tracker.get_pack_size(i) for i in (1, 3, 4)] == [2, 2, 1]
    tracker.update_battles([])
    assert tracker.get_pack_size(1) == 0


def test_pack_protects_shot_even_without_pair():
    from autopilot.driver_autopilot_core import DriverAutopilotCore
    tracker = BattleTracker()
    cars = [car(1, 1, 0), car(2, 2, 0.8), car(3, 3, 1.0)]
    tracker.update_battles(cars)
    assert tracker.get_battle_for_car(1) is None
    pilot = SimpleNamespace(_use_enhanced=True, _battle_tracker=tracker,
                            _overtake_predictor=None, get_cars_from_buffer=lambda: cars)
    assert DriverAutopilotCore._sporting_shot_minimum(pilot, 1) == 18.0


def test_camera_protection_restarts_at_driver_focus_change():
    from datetime import datetime, timedelta
    from autopilot.camera_autopilot import CameraAutopilot
    now = datetime.now()
    director = SimpleNamespace(is_active=True, last_focus_slot=7,
                               _last_focus_change_time=now - timedelta(seconds=2),
                               _sporting_shot_minimum=lambda slot: 20.0)
    pilot = SimpleNamespace(_driver_autopilot=director,
                            _last_switch_time=now - timedelta(seconds=30))
    assert CameraAutopilot._sporting_camera_hold(pilot, "battle")
    for situation in ("incident", "fcy", "pit_stop"):
        assert not CameraAutopilot._sporting_camera_hold(pilot, situation)
    director._last_focus_change_time = now - timedelta(seconds=25)
    assert not CameraAutopilot._sporting_camera_hold(pilot, "battle")


def test_failed_camera_switch_preserves_previous_angle_and_timestamp():
    from datetime import datetime, timedelta
    from autopilot.camera_autopilot import CameraAutopilot
    previous = datetime.now() - timedelta(seconds=30)
    from unittest.mock import Mock
    client = Mock()
    client.change_camera.return_value = False
    pilot = CameraAutopilot(client, SimpleNamespace(), learning_enabled=False)
    pilot._current_camera = "SWINGMAN"
    pilot._last_switch_time = previous
    assert pilot._switch_camera("CIRCUITO") is False
    client.change_camera.assert_called_once_with("CIRCUITO", cycle=True)
    assert pilot._current_camera == "SWINGMAN"
    assert pilot._last_switch_time == previous


def test_camera_debounce_rejects_transient_proposals():
    from datetime import datetime, timedelta
    from autopilot.camera_autopilot import CameraAutopilot
    pilot = SimpleNamespace(_current_camera="CIRCUITO", _pending_camera=None,
                            _pending_camera_count=0, _min_switch_cooldown=8,
                            _last_switch_time=datetime.now()-timedelta(seconds=30),
                            _sporting_camera_hold=lambda situation: False)
    gate = lambda camera: CameraAutopilot._camera_change_warranted(pilot, camera, "battle")
    assert not gate("Piloto")
    assert not gate("SWINGMAN")
    assert not gate("Piloto")
    assert gate("Piloto")
    assert not gate("CIRCUITO")
    assert not gate("Piloto")


def test_camera_debounce_respects_minimum_and_special_situations():
    from datetime import datetime, timedelta
    from autopilot.camera_autopilot import CameraAutopilot
    pilot = SimpleNamespace(_current_camera="CIRCUITO", _pending_camera=None,
                            _pending_camera_count=0, _min_switch_cooldown=8,
                            _last_switch_time=datetime.now()-timedelta(seconds=10),
                            _sporting_camera_hold=lambda situation: False)
    assert not CameraAutopilot._camera_change_warranted(pilot, "Piloto", "battle")
    assert not CameraAutopilot._camera_change_warranted(pilot, "Piloto", "battle")
    assert CameraAutopilot._camera_change_warranted(pilot, "SWINGMAN", "incident")
    pilot._last_switch_time = datetime.now()-timedelta(seconds=30)
    pilot._sporting_camera_hold = lambda situation: True
    assert not CameraAutopilot._camera_change_warranted(pilot, "Piloto", "battle")
    assert not CameraAutopilot._camera_change_warranted(pilot, "Piloto", "battle")
