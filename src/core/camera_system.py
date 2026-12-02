from dataclasses import dataclass

CAMERA_PRESETS = [
    (1, "Capó"),
    (2, "Parachoques"),
    (3, "Persecución"),
    (4, "Seguimiento lateral"),
]

_PRESET_NAMES = {cid: name for cid, name in CAMERA_PRESETS}


@dataclass
class CameraDef:
    id: int = 0
    name: str = ""
    camera_type: str = "UNKNOWN"
    target_driver_id: int = -1


class CameraSystem:
    def __init__(self, client=None):
        self._client = client
        self._current = CameraDef()
        self._current_driver_id = -1

    def set_client(self, client):
        self._client = client

    @property
    def current(self) -> CameraDef:
        return self._current

    @property
    def current_driver_id(self) -> int:
        return self._current_driver_id

    def _name_for(self, camera_id: int) -> str:
        return _PRESET_NAMES.get(camera_id, "ReplayCam")

    def apply_camera(self, camera_id: int, driver_id: int) -> bool:
        cam = camera_id if camera_id and camera_id > 0 else 1
        self._current = CameraDef(
            id=cam, name=self._name_for(cam), target_driver_id=driver_id
        )
        self._current_driver_id = driver_id
        if self._client is None:
            return False
        ok_focus = True
        if driver_id > 0:
            ok_focus = self._client.focus_driver(int(driver_id))
        ok_cam = self._client.change_camera(cam, slot_id=0, cycle=False)
        return bool(ok_focus and ok_cam)

    def apply_preset(self, camera_type: int, track_side_group: int = 1) -> bool:
        cam = camera_type if camera_type and camera_type > 0 else 1
        self._current = CameraDef(
            id=cam, name=self._name_for(cam), target_driver_id=-1
        )
        if self._client is None:
            return False
        return bool(self._client.change_camera(cam, slot_id=int(track_side_group), cycle=False))