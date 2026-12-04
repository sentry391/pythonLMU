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


def test_retirement_does_not_create_false_position_gain(tmp_path):
    recorder = LSTMTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    for t in range(1, 41):
        cars = [RaceCar(slot_id=1, driver_name="A", position=2 if t <= 34 else 1,
                        car_class_raw="Hypercar", speed=200, lap_distance=1000)]
        if t <= 34:
            cars.append(RaceCar(slot_id=2, driver_name="B", position=1,
                                car_class_raw="Hypercar", speed=200, lap_distance=1050))
        recorder.observe(cars, SessionInfo(session="RACE", current_event_time=t,
                                           game_phase=5, track_name="Spa"), True)
    assert recorder.total_samples == 0


def test_pit_entry_detected_from_sector_even_without_pitting_flag(tmp_path):
    recorder = LSTMTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    for t in range(1, 41):
        car = RaceCar(slot_id=1, driver_name="A", position=2,
                      car_class_raw="Hypercar", speed=200, lap_distance=1000,
                      sector="PIT" if t == 35 else "S1")
        recorder.observe([car], SessionInfo(session="RACE", current_event_time=t,
                                            game_phase=5, track_name="Spa"), True)
    recorder.close()
    samples = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert samples[0]["outcome"]["pitted"] is True


def test_yellow_and_missing_seconds_invalidate_pending(tmp_path):
    for interruption in ("yellow", "gap"):
        recorder = LSTMTrainingRecorder(tmp_path / interruption)
        recorder.set_enabled(True)
        for t in range(1, 41):
            if interruption == "gap" and t == 34:
                continue
            car = RaceCar(slot_id=1, driver_name="A", position=2,
                          car_class_raw="Hypercar", speed=200, lap_distance=1000)
            recorder.observe([car], SessionInfo(session="RACE", current_event_time=t,
                             game_phase=5, track_name="Spa",
                             yellow_flag_state="Pending" if interruption == "yellow" and t == 34 else ""), True)
        assert recorder.total_samples == 0


def test_new_segment_and_return_from_other_mode_get_fresh_ids(tmp_path):
    recorder = LSTMTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    frame(recorder, 20)
    first = recorder._session_id
    frame(recorder, 21, session="PRACTICE")
    frame(recorder, 22)
    second = recorder._session_id
    assert first != second
    recorder.new_segment()
    frame(recorder, 23)
    assert recorder._session_id != second
