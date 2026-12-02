from incidents.replay_manager import ReplayController


class LmuReplayController(ReplayController):
    def __init__(self, client, camera_system=None):
        self._client = client
        self._camera_system = camera_system

    def toggle_replay_mode(self) -> bool:
        return bool(self._client.toggle_replay_active())

    def get_replay_status(self):
        return self._client.get_replay_status()

    def is_replay_active(self) -> bool:
        return self.get_replay_status() is True

    def set_replay_time(self, target_time: float) -> bool:
        return bool(self._client.set_replay_time(float(target_time)))

    def focus_driver(self, driver_id: int) -> bool:
        if driver_id <= 0:
            return False
        return bool(self._client.focus_driver(int(driver_id)))

    def apply_camera(self, camera_id: int, driver_id: int) -> bool:
        ok_focus = True
        if driver_id > 0:
            ok_focus = bool(self._client.focus_driver(int(driver_id)))
        if self._camera_system is not None:
            ok_cam = bool(self._camera_system.apply_camera(camera_id, driver_id))
        else:
            cam = camera_id if camera_id and camera_id > 0 else 1
            ok_cam = bool(self._client.change_camera(cam, slot_id=0, cycle=False))
        return bool(ok_focus and ok_cam)