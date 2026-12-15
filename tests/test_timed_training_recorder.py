import json
from autopilot.timed_training_recorder import TimedTrainingRecorder
from autopilot.timed_lap_tracker import TimedLapTracker
from models.race_car import RaceCar
from models.session_info import SessionInfo


def run(recorder, mode, crossing=None, confirmed=False):
    tracker = TimedLapTracker()
    for t in range(1, 41):
        crossed = crossing is not None and t >= crossing
        best = 99 if crossed and confirmed else 101
        cars = [RaceCar(slot_id=0, driver_name="Private name", car_class_raw="GT3",
                         position=2, speed=180, lap_distance=1000,
                         laps_completed=3 if crossed else 2, best_lap_time=best,
                         last_lap_time=best, estimated_lap_time=100, time_into_lap=50,
                         current_sector_time_1=30),
                RaceCar(slot_id=2, driver_name="Other", car_class_raw="GT3",
                        position=1, speed=0, best_lap_time=100, laps_completed=2)]
        session = SessionInfo(session=mode, track_name="Spa", current_event_time=t, game_phase=5)
        events = tracker.observe(cars, session, True)
        recorder.observe(cars, session, True, events)


def test_confirmed_qualifying_label_and_anonymous_storage(tmp_path):
    recorder = TimedTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    run(recorder, "QUALIFY1", crossing=35, confirmed=True)
    recorder.close()
    sample, = json.loads(next((tmp_path / "qualifying").glob("*.json")).read_text())
    assert len(sample["sequence"]) == 30
    assert len(sample["sequence"][0]["feature_vector"]) == 38
    assert sample["outcome"]["personal_best"] is True
    assert sample["outcome"]["class_best"] is True
    assert sample["outcome"]["grid_gain"] == 1
    assert "Private name" not in json.dumps(sample)


def test_no_crossing_is_negative_and_practice_has_no_grid_label(tmp_path):
    recorder = TimedTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    run(recorder, "PRACTICE")
    recorder.close()
    sample, = json.loads(next((tmp_path / "practice").glob("*.json")).read_text())
    assert sample["outcome"]["personal_best"] is False
    assert "grid_gain" not in sample["outcome"]


def test_unconfirmed_crossing_and_race_do_not_produce_timed_labels(tmp_path):
    recorder = TimedTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    run(recorder, "QUALIFY1", crossing=35)
    run(recorder, "RACE1")
    recorder.close()
    assert recorder.total_samples == 0
    assert not list(tmp_path.rglob("*.json"))


def test_timed_clock_reset_after_invalid_frame_gets_new_id(tmp_path):
    recorder = TimedTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    cars = [RaceCar(slot_id=0, driver_name="A", car_class_raw="GT3", position=1, speed=160)]
    def observe(t, live=True, name="PRACTICE"):
        recorder.observe(cars, SessionInfo(session=name, track_name="Spa", current_event_time=t, game_phase=5), live)
    observe(100)
    first = recorder._session_id
    observe(101, False)
    observe(1)
    second = recorder._session_id
    assert first != second
    observe(2, name="RACE1")
    observe(3)
    assert second != recorder._session_id


def test_duplicate_eligible_slots_invalidate_timed_sequence(tmp_path):
    recorder = TimedTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    a = RaceCar(slot_id=1, driver_name="A", car_class_raw="GT3", position=1, speed=160)
    b = RaceCar(slot_id=1, driver_name="B", car_class_raw="GT3", position=2, speed=160)
    for t in range(1, 31):
        recorder.observe([a], SessionInfo(session="PRACTICE", track_name="Spa",
                         current_event_time=t, game_phase=5), True)
    assert recorder._tracks[1]["pending"] is not None
    recorder.observe([a, b], SessionInfo(session="PRACTICE", track_name="Spa",
                     current_event_time=31, game_phase=5), True)
    assert not recorder._tracks
    assert recorder._clock is None
    assert recorder.total_samples == 0


def test_future_achievement_is_not_attached_to_pending_window(tmp_path):
    from types import SimpleNamespace
    recorder = TimedTrainingRecorder(tmp_path)
    recorder.set_enabled(True)
    a = RaceCar(slot_id=1, driver_name="A", car_class_raw="GT3", position=1,
                speed=160, laps_completed=2, best_lap_time=100)
    for t in range(1, 31):
        recorder.observe([a], SessionInfo(session="PRACTICE", track_name="Spa",
                         current_event_time=t, game_phase=5), True)
    event = SimpleNamespace(slot_id=1, mode="practice", driver_name="A",
                            car_class="GT3", lap=3, game_time=35,
                            personal_best=True, first_time=False, class_best=True)
    recorder.observe([a], SessionInfo(session="PRACTICE", track_name="Spa",
                     current_event_time=31, game_phase=5), True, [event])
    assert recorder._tracks[1]["pending"]["achievement"] is None
    for t in range(32, 41):
        recorder.observe([a], SessionInfo(session="PRACTICE", track_name="Spa",
                         current_event_time=t, game_phase=5), True)
    assert recorder.total_samples == 1
    assert recorder._batch[0]["outcome"]["personal_best"] is False
