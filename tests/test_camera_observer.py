import json
import threading
from unittest.mock import Mock
import pytest

from services.camera_observer import CameraObserver, read_camera


class Response:
    code = 200

    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size):
        return self.data[:size]


def test_parse_real_camera_fields():
    opener = Mock()
    opener.open.return_value = Response(b'{"cameraName":"TRACKING004ABD","currentCameraGroup":"Trackside"}')
    assert read_camera(opener, "http://localhost:6397") == ("TRACKING004ABD", "Trackside")
    opener.open.assert_called_once_with(
        "http://localhost:6397/rest/replay/CameraController/getCameraInfo", timeout=3)


@pytest.mark.parametrize("body", [b'[]', b'{}', b'{"cameraName":1,"currentCameraGroup":"Driving"}',
                                  b'not json', b'x' * 65537])
def test_bad_camera_response(body):
    opener = Mock()
    opener.open.return_value = Response(body)
    with pytest.raises(ValueError):
        read_camera(opener, "http://localhost:6397")


def test_worker_logs_and_stops_without_commands(tmp_path, monkeypatch):
    from services import camera_observer
    entered = threading.Event()
    observer = CameraObserver("http://localhost:6397", lambda: {"generation": 1},
                              directory=tmp_path)
    monkeypatch.setattr(camera_observer, "read_camera", lambda *args: ("COCKPIT", "Driving"))
    original_wait = observer._stop.wait

    def wait(delay):
        entered.set()
        return original_wait(delay)

    monkeypatch.setattr(observer._stop, "wait", wait)
    try:
        observer.start()
        assert entered.wait(3)
    finally:
        observer.stop()
    observer._thread and observer._thread.join(2)
    rows = [json.loads(line) for line in next(tmp_path.glob("camera_observed_*.jsonl")).read_text().splitlines()]
    assert rows[0]["kind"] == "start"
    assert rows[1]["camera_name"] == "COCKPIT"
    assert rows[1]["context_stable"] is True
    assert rows[1]["observed_change"] is None
    assert rows[-1]["kind"] == "stop"
