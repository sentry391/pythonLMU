import json
from types import SimpleNamespace
from unittest.mock import patch

from autopilot.lstm_training_recorder import LSTMTrainingRecorder
from models.race_car import RaceCar
from models.session_info import SessionInfo


def frame(recorder, t, position=3, name="Driver", live=True, pitting=False, session="RACE"):
    car = RaceCar(slot_id=0, driver_name=name, position=position,
                  car_class_raw="Hypercar", speed=200, best_lap_time=100)
    car.pitting = pitting
    recorder.observe([car], SessionInfo(session=session, current_event_time=t,
                                       game_phase=5, track_name="Test"), live)


def test_future_label_and_flush_without_model(tmp_path):
    recorder = LSTMTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    for t in range(1, 31):
        frame(recorder, t)
    assert recorder.total_samples == 0
    for t in range(31, 41):
        frame(recorder, t, position=2)
    assert recorder.total_samples == 1
    recorder.close()
    samples = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    sample = samples[0]
    assert sample["sequence"][-1]["game_time"] == 30
    assert len(sample["sequence"]) == 30
    assert len(sample["sequence"][0]["feature_vector"]) == 32
    assert sample["outcome"]["position_change"] == 1
    assert sample["outcome"]["horizon_seconds"] == 10
    assert "Driver" not in json.dumps(sample)
    assert "overtake_occurred" not in sample["outcome"]


def test_replay_and_slot_reuse_discard_pending_sequences(tmp_path):
    recorder = LSTMTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    for t in range(1, 31):
        frame(recorder, t)
    frame(recorder, 31, live=False)
    for t in range(32, 62):
        frame(recorder, t)
    frame(recorder, 62, name="Other")
    for t in range(63, 72):
        frame(recorder, t, name="Other")
    assert recorder.total_samples == 0


def test_opt_in_and_race_only(tmp_path):
    recorder = LSTMTrainingRecorder(tmp_path)
    for t in range(1, 45):
        frame(recorder, t)
    assert recorder.total_samples == 0
    recorder.set_enabled(True)
    for t in range(1, 45):
        frame(recorder, t, session="PRACTICE")
    recorder.close()
    assert recorder.total_samples == 0
    assert not list(tmp_path.glob("*.json"))
