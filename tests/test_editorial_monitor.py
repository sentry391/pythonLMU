from autopilot.editorial_monitor import EditorialMonitor
from models.race_car import RaceCar
from models.session_info import SessionInfo


def car(slot, position, category, gap):
    return RaceCar(slot_id=slot, driver_name=f"Driver {slot}", car_class_raw=category,
                   position=position, speed=160, laps_completed=3, time_behind_leader=gap)


def session(t, mode="RACE1"):
    return SessionInfo(session=mode, track_name="Spa", current_event_time=t, game_phase=5)


def test_focus_duration_class_coverage_and_camera_state():
    monitor = EditorialMonitor()
    cars = [car(0, 1, "GT3", 0), car(1, 2, "Hypercar", 2)]
    for t in range(1, 5):
        monitor.observe(cars, session(t), 0 if t < 4 else 1, "A" if t < 4 else "B", True)
    stats = monitor.stats()
    assert stats["observed_seconds"] == 3
    assert stats["class_seconds"] == {"GT3": 3}
    assert stats["class_available_seconds"] == {"GT3": 3, "Hypercar": 3}
    assert stats["focus_changes"] == 1
    assert stats["short_focus_changes"] == 1
    assert stats["mean_completed_focus_seconds"] == 3
    assert stats["camera_state_changes"] == 1


def test_closing_and_close_same_class_gap():
    monitor = EditorialMonitor()
    for t, gap in [(1, 2.5), (2, 2.0), (3, .8)]:
        monitor.observe([car(0, 1, "GT3", 0), car(1, 2, "GT3", gap)], session(t), 1, "A", True)
    stats = monitor.stats()
    assert stats["approaching_battle_seconds"] == 1
    assert stats["approaching_battle_focused_seconds"] == 1
    assert stats["close_battle_seconds"] == 1
    assert stats["close_battle_focused_seconds"] == 1


def test_no_bridge_over_replay_gap_or_new_session():
    monitor = EditorialMonitor()
    cars = [car(0, 1, "GT3", 0), car(1, 2, "GT3", .7)]
    for t, live, slot in [(1, True, 0), (2, True, 0), (3, False, 0), (4, True, 1), (10, True, 0)]:
        monitor.observe(cars, session(t), slot, "A", live)
    assert monitor.stats()["observed_seconds"] == 1
    assert monitor.stats()["focus_changes"] == 0
    monitor.observe(cars, session(11, "QUALIFY1"), 1, "B", True)
    assert monitor.stats()["observed_seconds"] == 0
    assert monitor.stats()["close_battle_seconds"] == 0


def test_cross_class_and_lapped_cars_not_battle():
    monitor = EditorialMonitor()
    cars = [car(0, 1, "GT3", 0), car(1, 2, "Hypercar", .3), car(2, 3, "GT3", .5)]
    cars[2].laps_completed = 2
    for t in (1, 2):
        monitor.observe(cars, session(t), 0, "A", True)
    assert monitor.stats()["close_battle_seconds"] == 0
