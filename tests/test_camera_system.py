import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from core.camera_system import CameraSystem, CAMERA_PRESETS


class RecordingClient:
    def __init__(self):
        self.focus_calls = []
        self.camera_calls = []

    def focus_driver(self, driver_id):
        self.focus_calls.append(driver_id)
        return True

    def change_camera(self, camera_type, slot_id=1, cycle=False):
        self.camera_calls.append((camera_type, slot_id, cycle))
        return True


def test_presets_loaded():
    assert CAMERA_PRESETS == [
        (1, "Capó"),
        (2, "Parachoques"),
        (3, "Persecución"),
        (4, "Seguimiento lateral"),
    ]


def test_apply_camera_focuses_and_switches():
    client = RecordingClient()
    cs = CameraSystem(client)
    assert cs.apply_camera(3, 7) is True
    assert client.focus_calls == [7]
    assert client.camera_calls == [(3, 0, False)]
    assert cs.current.id == 3
    assert cs.current.name == "Persecución"
    assert cs.current_driver_id == 7
    assert cs.current.target_driver_id == 7


def test_apply_camera_defaults_unknown_camera():
    client = RecordingClient()
    cs = CameraSystem(client)
    cs.apply_camera(0, 5)
    assert client.focus_calls == [5]
    assert client.camera_calls == [(1, 0, False)]


def test_apply_camera_skips_focus_for_invalid_driver():
    client = RecordingClient()
    cs = CameraSystem(client)
    cs.apply_camera(4, -1)
    assert client.focus_calls == []
    assert client.camera_calls == [(4, 0, False)]


def test_apply_preset_uses_track_side_group():
    client = RecordingClient()
    cs = CameraSystem(client)
    assert cs.apply_preset(2, 1) is True
    assert client.focus_calls == []
    assert client.camera_calls == [(2, 1, False)]


def test_apply_preset_default_track_side_group():
    client = RecordingClient()
    cs = CameraSystem(client)
    cs.apply_preset(4)
    assert client.camera_calls == [(4, 1, False)]


def test_no_client_returns_false():
    cs = CameraSystem(None)
    assert cs.apply_camera(1, 1) is False
    assert cs.apply_preset(1) is False