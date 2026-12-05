import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from autopilot.race_data_buffer import RaceDataBuffer, RaceDataProducer
from autopilot.camera_autopilot import CameraAutopilot
from autopilot.driver_autopilot import DriverAutopilot


@pytest.mark.parametrize("kind", ["camera", "driver", "producer"])
def test_worker_stops_during_long_wait_and_restarts(kind, monkeypatch):
    race_data = Mock()
    race_data.get_latest_race_data.return_value = []
    race_data.get_session_info.return_value = None
    race_data.get_leader.return_value = None
    if kind == "producer":
        worker = RaceDataProducer(RaceDataBuffer(), race_data, poll_interval_ms=60000)
    elif kind == "camera":
        worker = CameraAutopilot(SimpleNamespace(), race_data,
                                 switch_interval=60, learning_enabled=False)
    else:
        worker = DriverAutopilot(SimpleNamespace(), race_data,
                                 SimpleNamespace(is_pinned=False),
                                 interval=60, use_enhanced=False,
                                 learning_enabled=False)

    entered = threading.Event()
    # The camera worker now waits on its focus wakeup event. Observe the
    # actual blocking wait, not the separate cancellation flag.
    wait_event = worker._focus_wakeup if kind == "camera" else worker._stop_event
    original_wait = wait_event.wait

    def observed_wait(timeout=None):
        entered.set()
        return original_wait(timeout)

    monkeypatch.setattr(wait_event, "wait", observed_wait)
    try:
        for _ in range(2):
            entered.clear()
            worker.start()
            thread = worker._thread
            assert entered.wait(3)
            worker.stop()
            assert not thread.is_alive()
    finally:
        worker.stop()


def test_producer_rejects_restart_while_previous_worker_is_alive():
    race_data = Mock()
    producer = RaceDataProducer(RaceDataBuffer(), race_data)
    previous = Mock()
    previous.is_alive.return_value = True
    producer._thread = previous
    with pytest.raises(RuntimeError, match="Previous race data producer"):
        producer.start()
    assert producer._thread is previous
    assert not producer.is_running
