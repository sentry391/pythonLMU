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
        if driver_id < 0:
            return False
        return bool(self._client.focus_driver(int(driver_id)))

    def apply_camera(self, camera_id: int, driver_id: int) -> bool:
        # ReplayManager selects and verifies the participant separately.
        # Swagger: cameraType / trackSideGroup / shouldAdvance. Never send
        # the driver's slot as a camera group. Use the existing default group.
        cam = camera_id if camera_id and camera_id > 0 else 4
        if driver_id < 0:
            return False
        return bool(self._client.change_camera(cam, slot_id=1, cycle=False))

    def get_focused_driver(self):
        return self._client.get_current_focused()
