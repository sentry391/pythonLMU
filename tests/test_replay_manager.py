import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from incidents.models import GameState, ReplayConfig, ReplayState, Severity, accident_shown
from incidents.replay_manager import (ReplayManager, ReplayIncidentEvent,
                                      ReplayController, MAX_REPLAY_RETRIES)


class FakeController(ReplayController):
    def __init__(self):
        self.replay_active = False
        self.toggles = 0
        self.focus = []
        self.cameras = []
        self.times = []

    def toggle_replay_mode(self):
        self.toggles += 1
        self.replay_active = not self.replay_active
        return True

    def is_replay_active(self):
        return self.replay_active

    def set_replay_time(self, target_time):
        self.times.append(target_time)
        return True

    def focus_driver(self, driver_id):
        self.focus.append(driver_id)
        return True

    def apply_camera(self, camera_id, driver_id):
        self.cameras.append((camera_id, driver_id))
        return True

    def get_focused_driver(self):
        return self.focus[-1] if self.focus else None


class FakeAutopilot:
    def __init__(self):
        self.active = True
        self.started = 0
        self.stopped = 0

    @property
    def is_active(self):
        return self.active

    def start(self):
        self.started += 1
        self.active = True

    def stop(self):
        self.stopped += 1
        self.active = False


def _run(mgr, ctrl, seconds, game_time=3600.0):
    steps = max(1, int(seconds / 0.1))
    for _ in range(steps):
        mgr.tick(0.1, GameState(game_time=game_time))


def test_manual_replay_full_cycle():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.trigger_manual_replay(10.0, driver_id=3)
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY
    _run(mgr, ctrl, 15.0)
    assert (4, 3) in ctrl.cameras
    assert 3 in ctrl.focus
    assert ctrl.replay_active is False
    assert mgr.get_state() == ReplayState.COOLDOWN
    _run(mgr, ctrl, 20.0)
    assert mgr.get_state() == ReplayState.IDLE


def test_manual_replay_target_time():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.tick(0.1, GameState(game_time=360.0))
    mgr.trigger_manual_replay(10.0, driver_id=1)
    _run(mgr, ctrl, 5.0)
    assert ctrl.times and abs(ctrl.times[0] - 350.0) < 1e-6


def test_replay_pauses_and_restores_autopilots():
    dap = FakeAutopilot()
    cap = FakeAutopilot()
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap, cap)
    mgr.trigger_manual_replay(5.0, driver_id=2)
    assert dap.active is False
    assert cap.active is False
    _run(mgr, ctrl, 60.0)
    assert mgr.get_state() == ReplayState.IDLE
    assert dap.stopped == 1 and dap.started == 1
    assert cap.stopped == 1 and cap.started == 1
    assert dap.active is True
    assert cap.active is True


def test_abort_pauses_then_restores_autopilots():
    dap = FakeAutopilot()
    cap = FakeAutopilot()
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap, cap)
    mgr.trigger_manual_replay(5.0, driver_id=2)
    assert dap.active is False
    _run(mgr, ctrl, 5.0)
    assert mgr.get_state() == ReplayState.PLAYING
    ctrl.replay_active = True
    mgr.abort_replay()
    assert mgr.get_state() == ReplayState.COOLDOWN
    assert ctrl.replay_active is False
    assert dap.active is True
    assert cap.active is True


class FlakyController(FakeController):
    """Controller whose control calls raise like a flaky LMU REST endpoint."""

    def __init__(self, failing_states=("is_replay_active", "toggle_replay_mode")):
        super().__init__()
        self.replay_active = True
        self.failing_states = set(failing_states)

    def toggle_replay_mode(self):
        if "toggle_replay_mode" in self.failing_states:
            raise RuntimeError("comms failure")
        return super().toggle_replay_mode()

    def is_replay_active(self):
        if "is_replay_active" in self.failing_states:
            raise RuntimeError("comms failure")
        return super().is_replay_active()


def test_controller_exception_keeps_autopilots_paused_until_live():
    dap = FakeAutopilot()
    cap = FakeAutopilot()
    mgr = ReplayManager()
    ctrl = FlakyController()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap, cap)
    mgr.trigger_manual_replay(5.0, driver_id=2)
    _run(mgr, ctrl, 30.0)
    assert mgr.get_state() == ReplayState.RETURNING_TO_LIVE
    assert not dap.active and not cap.active
    assert ctrl.toggles == 0
    ctrl.failing_states.clear()
    _run(mgr, ctrl, 2.0)
    assert ctrl.replay_active is False
    assert mgr.get_state() == ReplayState.COOLDOWN
    assert dap.active and cap.active
    assert dap.started == cap.started == 1


class FailOnceAutopilot(FakeAutopilot):
    def __init__(self):
        super().__init__()
        self.fail_on_first_start = True

    def start(self):
        if self.fail_on_first_start:
            self.fail_on_first_start = False
            raise RuntimeError("thread start failed")
        super().start()


def test_restore_retries_after_failed_start():
    dap = FailOnceAutopilot()
    cap = FakeAutopilot()
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap, cap)
    mgr.trigger_manual_replay(5.0, driver_id=2)
    _run(mgr, ctrl, 30.0)
    # First restore raises, so the resume is retried a bounded number of times.
    assert dap.active is True
    assert dap.started == 1
    assert cap.active is True


def test_queue_dedup_and_priority_order():
    mgr = ReplayManager()
    mgr.queue_incident(ReplayIncidentEvent(driver_id=1, game_time=100.0, priority=1.0))
    mgr.queue_incident(ReplayIncidentEvent(driver_id=2, game_time=120.0, priority=5.0))
    mgr.queue_incident(ReplayIncidentEvent(driver_id=1, game_time=100.4, priority=2.0))
    assert len(mgr.get_queue()) == 2
    assert [e.driver_id for e in mgr.get_queue()] == [2, 1]


def test_queue_max_size_enforced():
    mgr = ReplayManager()
    mgr.get_config().max_queue_size = 2
    for i in range(5):
        mgr.queue_incident(ReplayIncidentEvent(driver_id=i, game_time=10.0 * i,
                                               priority=float(i)))
    assert len(mgr.get_queue()) == 2


def test_queue_processed_from_idle():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.queue_incident(ReplayIncidentEvent(driver_id=4, game_time=200.0, priority=1.0))
    mgr.tick(0.1, GameState(game_time=500.0))
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY


def test_cooldown_blocks_queue_processing():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.abort_replay()
    mgr.queue_incident(ReplayIncidentEvent(driver_id=7, game_time=50.0, priority=1.0))
    _run(mgr, ctrl, 2.0)
    assert mgr.get_state() == ReplayState.COOLDOWN
    _run(mgr, ctrl, 15.0)
    assert ctrl.replay_active is True
    assert mgr.get_state() == ReplayState.PLAYING


def test_accident_shown_filters():
    cfg = ReplayConfig(show_accident_light=False)
    assert not accident_shown(cfg, Severity.LIGHT)
    assert accident_shown(cfg, Severity.MODERATE)
    assert accident_shown(cfg, Severity.SEVERE)
    assert accident_shown(cfg, Severity.CRITICAL)


def test_repeat_last_manual_replay():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.trigger_manual_replay(8.0, driver_id=5)
    _run(mgr, ctrl, 15.0)
    assert mgr.get_state() == ReplayState.COOLDOWN
    _run(mgr, ctrl, 20.0)
    assert mgr.get_state() == ReplayState.IDLE
    assert mgr.has_last_manual_replay() is True
    mgr.repeat_last_manual_replay()
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY


def test_seek_failure_retries_then_returns_to_live():
    mgr = ReplayManager()
    ctrl = FakeController()

    def fail_seek(target_time):
        ctrl.times.append(target_time)
        return False

    ctrl.set_replay_time = fail_seek
    mgr.set_controller(ctrl)

    mgr.tick(0.1, GameState(game_time=3600.0))
    mgr.trigger_manual_replay(10.0, driver_id=3)
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY
    _run(mgr, ctrl, 5.0)

    assert mgr.get_state() == ReplayState.COOLDOWN
    assert ctrl.replay_active is False
    assert not ctrl.focus
    assert len(ctrl.times) == MAX_REPLAY_RETRIES

def test_failed_focus_or_camera_aborts_replay_and_restores_live():
    for method in ("focus_driver", "apply_camera"):
        mgr = ReplayManager()
        ctrl = FakeController()
        setattr(ctrl, method, lambda *args: False)
        dap = FakeAutopilot()
        mgr.set_controller(ctrl)
        mgr.set_autopilots(dap)
        mgr.trigger_manual_replay(5.0, driver_id=2)
        _run(mgr, ctrl, 5.0)
        assert mgr.get_state() == ReplayState.COOLDOWN
        assert ctrl.replay_active is False
        assert dap.active

def test_queue_discards_out_of_history_incident():
    mgr = ReplayManager()
    mgr.set_controller(FakeController())
    mgr.get_config().max_replay_depth = 60.0
    mgr.queue_incident(ReplayIncidentEvent(driver_id=3, game_time=100.0, priority=5))
    mgr.queue_incident(ReplayIncidentEvent(driver_id=4, game_time=480.0, priority=1))
    mgr.tick(0.1, GameState(game_time=500.0))
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY
    assert mgr.get_current_event().driver_id == 4


def test_toggle_success_without_live_confirmation_does_not_resume():
    mgr = ReplayManager()
    ctrl = FakeController()
    dap = FakeAutopilot()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap)
    mgr.trigger_manual_replay(5.0, driver_id=2)
    _run(mgr, ctrl, 5.0)
    ctrl.toggle_replay_mode = lambda: True
    mgr.abort_replay()
    assert mgr.get_state() == ReplayState.RETURNING_TO_LIVE
    assert not dap.active
    ctrl.replay_active = False
    _run(mgr, ctrl, 1.0)
    assert dap.active


def test_editorial_expiry_discards_old_light_accident_but_keeps_critical():
    from incidents.models import Incident
    mgr = ReplayManager()
    mgr.set_controller(FakeController())
    mgr.queue_incident(ReplayIncidentEvent.from_incident(
        Incident(driver_id=1, game_time=470, severity=Severity.LIGHT, replay_priority=100)))
    mgr.queue_incident(ReplayIncidentEvent.from_incident(
        Incident(driver_id=2, game_time=470, severity=Severity.CRITICAL, replay_priority=90)))
    mgr.tick(0.1, GameState(game_time=500))
    assert mgr.get_current_event().driver_id == 2


def test_manual_old_replay_is_not_subject_to_editorial_expiry():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.tick(0.1, GameState(game_time=500))
    mgr.trigger_incident_replay(3, 100)
    _run(mgr, ctrl, 5, game_time=500)
    assert mgr.is_playing_replay()
    assert ctrl.times[0] == 95


def test_live_clock_reset_clears_previous_queue():
    mgr = ReplayManager()
    mgr.set_controller(FakeController())
    mgr.tick(0.1, GameState(game_time=500))
    mgr.queue_incident(ReplayIncidentEvent(driver_id=1, game_time=499))
    mgr.tick(0.1, GameState(game_time=10))
    assert mgr.get_queue() == []
    assert mgr.get_state() == ReplayState.IDLE


def test_recovery_retries_until_autopilot_really_active():
    mgr = ReplayManager()
    ctrl = FakeController()
    dap = FakeAutopilot()
    cap = FakeAutopilot()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap, cap)
    original_start = dap.start
    dap.start = lambda: None
    mgr.trigger_manual_replay(5, driver_id=2)
    _run(mgr, ctrl, 20)
    assert ctrl.replay_active is False
    assert mgr.get_state() == ReplayState.RETURNING_TO_LIVE
    assert not dap.active and cap.active
    dap.start = original_start
    _run(mgr, ctrl, 1)
    assert mgr.get_state() == ReplayState.COOLDOWN
    assert dap.active and cap.started == 1


def test_adaptive_replay_waits_for_aftermath_and_freezes_timing():
    from incidents.models import Incident
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    event = ReplayIncidentEvent.from_incident(
        Incident(driver_id=3, game_time=100, severity=Severity.SEVERE))
    mgr.queue_incident(event)
    mgr.tick(0.1, GameState(game_time=108))
    assert mgr.get_state() == ReplayState.IDLE
    mgr.tick(0.1, GameState(game_time=109))
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY
    assert mgr.get_active_duration() == 14
    mgr.get_config().duration_seconds = 3
    _run(mgr, ctrl, 5, game_time=110)
    assert ctrl.times[0] == 95
    assert mgr.get_active_duration() == 14


def test_adaptive_timing_can_be_disabled():
    from incidents.models import Incident
    mgr = ReplayManager()
    mgr.set_controller(FakeController())
    mgr.get_config().adaptive_timing = False
    mgr.get_config().duration_seconds = 8
    mgr.get_config().offset_seconds = 2
    mgr.queue_incident(ReplayIncidentEvent.from_incident(
        Incident(driver_id=3, game_time=100, severity=Severity.CRITICAL)))
    mgr.tick(0.1, GameState(game_time=115))
    assert mgr.get_active_duration() == 8
    assert mgr._active_lead_in == 2


def test_ordinary_replay_waits_for_protected_sporting_shot():
    from incidents.models import Incident
    mgr = ReplayManager()
    mgr.set_controller(FakeController())
    director = FakeAutopilot()
    director.sporting_replay_protection_remaining = lambda: 10
    mgr.set_autopilots(director)
    mgr.queue_incident(ReplayIncidentEvent.from_incident(
        Incident(driver_id=3, game_time=100, severity=Severity.MODERATE)))
    mgr.tick(0.1, GameState(game_time=110))
    assert mgr.get_state() == ReplayState.IDLE
    assert director.active
    director.sporting_replay_protection_remaining = lambda: 0
    mgr.tick(0.1, GameState(game_time=111))
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY


def test_urgent_replay_overrides_sporting_protection():
    from incidents.models import Incident
    mgr = ReplayManager()
    mgr.set_controller(FakeController())
    director = FakeAutopilot()
    director.sporting_replay_protection_remaining = lambda: 20
    mgr.set_autopilots(director)
    mgr.queue_incident(ReplayIncidentEvent.from_incident(
        Incident(driver_id=3, game_time=100, severity=Severity.CRITICAL)))
    mgr.tick(0.1, GameState(game_time=112))
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY


def test_deferred_replay_expires_during_protected_shot():
    from incidents.models import Incident
    mgr = ReplayManager()
    mgr.set_controller(FakeController())
    director = FakeAutopilot()
    director.sporting_replay_protection_remaining = lambda: 10
    mgr.set_autopilots(director)
    mgr.queue_incident(ReplayIncidentEvent.from_incident(
        Incident(driver_id=3, game_time=100, severity=Severity.LIGHT)))
    mgr.tick(0.1, GameState(game_time=110))
    assert len(mgr.get_queue()) == 1
    mgr.tick(0.1, GameState(game_time=116))
    assert not mgr.get_queue()
    assert mgr.get_state() == ReplayState.IDLE


def test_external_replay_blocks_queue_and_detection():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    ctrl.replay_active = True
    mgr.queue_incident(ReplayIncidentEvent(driver_id=2, game_time=100))
    mgr.tick(0.1, GameState(game_time=120))
    assert mgr.get_state() == ReplayState.IDLE
    assert not mgr.live_detection_allowed()
    assert ctrl.toggles == 0
    assert len(mgr.get_queue()) == 1
    ctrl.replay_active = False
    mgr._external_check_at = 0
    mgr.tick(0.1, GameState(game_time=121))
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY


def test_unknown_external_status_blocks_detection():
    mgr = ReplayManager()
    ctrl = FakeController()
    ctrl.get_replay_status = lambda: None
    mgr.set_controller(ctrl)
    mgr.tick(0.1, GameState(game_time=120))
    assert not mgr.live_detection_allowed()
    assert ctrl.toggles == 0


def test_replay_preserves_camera_until_confirmed_focus_mismatch():
    mgr = ReplayManager()
    ctrl = FakeController()
    ctrl.get_focused_driver = lambda: 3
    mgr.set_controller(ctrl)
    mgr.tick(0.1, GameState(game_time=120))
    mgr.trigger_manual_replay(10, driver_id=3)
    _run(mgr, ctrl, 5, game_time=120)
    assert len(ctrl.focus) == len(ctrl.cameras) == 1
    ctrl.get_focused_driver = lambda: 9
    _run(mgr, ctrl, 2.1, game_time=120)
    assert len(ctrl.focus) == len(ctrl.cameras) == 2


def test_accident_camera_selection():
    from incidents.models import Incident, IncidentType
    spin = Incident(driver_id=3, severity=Severity.MODERATE, modifiers=[IncidentType.SPIN])
    assert ReplayIncidentEvent.from_incident(spin).camera_id == 4
    spin.involved_drivers = [4]
    assert ReplayIncidentEvent.from_incident(spin).camera_id == 4


def test_controller_separates_driver_slot_from_camera_group():
    from services.lmu_replay_controller import LmuReplayController
    from unittest.mock import Mock
    client = Mock()
    ctrl = LmuReplayController(client)
    assert ctrl.focus_driver(0)
    client.focus_driver.assert_called_once_with(0)
    assert ctrl.apply_camera(4, 17)
    client.change_camera.assert_called_once_with(4, slot_id=1, cycle=False)


def test_manual_incident_preserves_large_lmu_slot_even_when_auto_disabled():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.tick(0.1, GameState(game_time=120))
    mgr.get_config().auto_replay_enabled = False
    mgr._state = ReplayState.COOLDOWN
    mgr._cooldown_timer = 12.0
    assert mgr.trigger_incident_replay(74, 100)
    _run(mgr, ctrl, 5, game_time=120)
    assert ctrl.focus == [74]
    assert ctrl.cameras == [(4, 74)]
    assert mgr.is_playing_replay()


def test_deferred_high_priority_event_does_not_block_ready_replay():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.tick(0.1, GameState(game_time=120))
    mgr.queue_incident(ReplayIncidentEvent(driver_id=74, game_time=119,
        priority=100, max_editorial_age=60, automatic_duration=18, automatic_lead_in=6, urgent=True))
    mgr.queue_incident(ReplayIncidentEvent(driver_id=76, game_time=100,
        priority=50, max_editorial_age=60, automatic_duration=10, automatic_lead_in=4, urgent=True))
    mgr.tick(0.1, GameState(game_time=120))
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY
    assert mgr._current_event.driver_id == 76
    assert [event.driver_id for event in mgr._queue] == [74]


def test_wrong_focus_after_camera_is_retried_before_playing():
    mgr = ReplayManager()
    ctrl = FakeController()
    ctrl.get_focused_driver = lambda: 74 if len(ctrl.cameras) >= 2 else 12
    mgr.set_controller(ctrl)
    mgr.tick(0.1, GameState(game_time=120))
    assert mgr.trigger_incident_replay(74, 100)
    _run(mgr, ctrl, 5, game_time=120)
    assert ctrl.focus == [74, 74]
    assert ctrl.cameras == [(4, 74), (4, 74)]
    assert mgr.is_playing_replay()


def test_persistent_wrong_focus_aborts_instead_of_showing_wrong_driver():
    mgr = ReplayManager()
    ctrl = FakeController()
    ctrl.get_focused_driver = lambda: 12
    dap = FakeAutopilot()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap)
    mgr.tick(0.1, GameState(game_time=120))
    assert mgr.trigger_incident_replay(74, 100)
    _run(mgr, ctrl, 6, game_time=120)
    assert ctrl.focus == [74, 74, 74]
    assert ctrl.replay_active is False
    assert mgr.get_state() == ReplayState.COOLDOWN
    assert dap.active


def test_live_return_invalidates_driver_focus_before_start():
    from autopilot.driver_autopilot import DriverAutopilot
    from types import SimpleNamespace
    from unittest.mock import Mock

    class ResumingDirector(FakeAutopilot):
        resume_after_replay = DriverAutopilot.resume_after_replay

        def __init__(self):
            super().__init__()
            self._thread = None
            self._last_focus_slot = 8
            self._current_focus_car = object()
            self._current_decision = {"slot_id": 8}
            self._lstm_focus_positions = {8: 3}
            self._pinned_car = SimpleNamespace(is_pinned=False)
            self.focus_on_restart = []
            self._active = True

        def stop(self):
            super().stop()
            self._active = False

        def start(self):
            assert ctrl.replay_active is False
            self.focus_on_restart.append(self._last_focus_slot)
            super().start()
            self._active = True

    ctrl = FakeController()
    dap = ResumingDirector()
    mgr = ReplayManager()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap, None)
    mgr.trigger_manual_replay(5.0, driver_id=17)
    _run(mgr, ctrl, 60.0)
    assert 17 in ctrl.focus
    assert dap.focus_on_restart == [None]
    assert dap._current_focus_car is None
    assert dap._current_decision is None
    assert dap._lstm_focus_positions == {}
    assert dap.started == 1


def test_live_return_preserves_manual_pin_and_disabled_director():
    from autopilot.driver_autopilot import DriverAutopilot
    from types import SimpleNamespace
    from unittest.mock import Mock
    pin = SimpleNamespace(is_pinned=True, pinned_car_id=5)
    pilot = SimpleNamespace(_active=False, _thread=None, _last_focus_slot=5,
                            _current_focus_car=object(), _current_decision={},
                            _lstm_focus_positions={}, _pinned_car=pin, start=Mock())
    DriverAutopilot.resume_after_replay(pilot)
    assert pin.is_pinned and pin.pinned_car_id == 5
    assert pilot._last_focus_slot is None
    pilot.start.assert_called_once()

    ctrl = FakeController()
    dap = FakeAutopilot()
    dap.active = False
    mgr = ReplayManager()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap, None)
    mgr.trigger_manual_replay(5.0, driver_id=17)
    _run(mgr, ctrl, 60.0)
    assert not dap.active and dap.started == 0


def test_transient_focus_failure_recovers():
    mgr = ReplayManager()
    ctrl = FakeController()
    original_focus = ctrl.focus_driver
    attempts = []
    def flaky_focus(slot):
        attempts.append(slot)
        return original_focus(slot) if len(attempts) > 1 else False
    ctrl.focus_driver = flaky_focus
    mgr.set_controller(ctrl)
    mgr.tick(0.1, GameState(game_time=120))
    mgr.trigger_manual_replay(5.0, driver_id=2)
    _run(mgr, ctrl, 5.0, game_time=120)
    assert len(attempts) >= 2
    assert mgr.is_playing_replay()


def test_native_contacts_extend_only_correlated_pending_physical_replay():
    from incidents.native_contacts import NativeContact
    mgr = ReplayManager()
    group = ("single", "driver", "immovable")
    event = ReplayIncidentEvent(driver_id=58, driver_name="Driver", game_time=7867.8,
        target_generation=3, requires_recorded_target=True, automatic_duration=10,
        automatic_lead_in=4)
    mgr.record_native_contact(NativeContact("Driver","Immovable",7867.88),False,58,3,group)
    assert not mgr.get_queue()
    mgr.queue_incident(event)
    mgr.record_native_contact(NativeContact("Driver","Immovable",7872.82),True,58,3,group)
    assert abs(event.automatic_duration - 14.02) < 1e-6
    mgr.record_native_contact(NativeContact("Driver","Immovable",7876),True,58,4,group)
    assert abs(event.automatic_duration - 14.02) < 1e-6
    mgr.record_native_contact(NativeContact("Other","Immovable",7876),True,61,3,
                              ("single","other","immovable"))
    assert abs(event.automatic_duration - 14.02) < 1e-6


def test_native_contacts_do_not_extend_unmatched_or_manual_replay():
    from incidents.native_contacts import NativeContact
    mgr = ReplayManager()
    group = ("single","driver","immovable")
    mgr.record_native_contact(NativeContact("Driver","Immovable",100),False,7,1,group)
    mgr.record_native_contact(NativeContact("Driver","Immovable",104),True,7,1,group)
    manual = ReplayIncidentEvent(driver_id=7, driver_name="Driver", game_time=100,
        automatic_duration=7, automatic_lead_in=3, target_generation=1)
    mgr.queue_incident(manual)
    assert manual.automatic_duration == 7
    other = ReplayIncidentEvent(driver_id=8, driver_name="Other", game_time=100,
        automatic_duration=7, automatic_lead_in=3, target_generation=1,
        requires_recorded_target=True)
    mgr.queue_incident(other)
    assert other.automatic_duration == 7


def test_reciprocal_native_evidence_deduplicates_distinct_targets():
    from incidents.native_contacts import NativeContact
    m=ReplayManager()
    def event(slot,name,priority):
        return ReplayIncidentEvent(driver_id=slot, driver_name=name, game_time=100,
            target_generation=1, requires_recorded_target=True, priority=priority)
    m.queue_incident(event(7,"A",1))
    m.queue_incident(event(8,"B",5))
    assert len(m.get_queue())==2
    group=("pair",7,8)
    m.record_native_contact(NativeContact("A","B",100),False,7,1,group)
    assert len(m.get_queue())==2
    m.record_native_contact(NativeContact("B","A",100.1),True,8,1,group)
    assert [e.driver_id for e in m.get_queue()]==[8]

def test_reciprocal_native_evidence_prefers_higher_priority_pending_target():
    from incidents.native_contacts import NativeContact
    m=ReplayManager()
    group=("pair",7,8)
    m.record_native_contact(NativeContact("A","B",100),False,7,1,group)
    m.record_native_contact(NativeContact("B","A",100.1),True,8,1,group)
    for slot,name,priority in [(7,"A",1),(8,"B",5)]:
        m.queue_incident(ReplayIncidentEvent(driver_id=slot,driver_name=name,
            game_time=100,target_generation=1,requires_recorded_target=True,
            priority=priority))
    assert [e.driver_id for e in m.get_queue()]==[8]


def test_narrator_native_automatic_replay_with_zero_id():
    import time
    from incidents.models import Incident, IncidentType
    mgr = ReplayManager()
    inc = Incident(type=IncidentType.ACCIDENT, driver_id=7, driver_name="Driver",
                   game_time=100, severity=Severity.MODERATE, native_promoted=True)
    mgr._current_event = ReplayIncidentEvent.from_incident(inc, "Driver")
    mgr._state = ReplayState.PLAYING
    mgr._last_status = True
    mgr._last_status_observed = time.monotonic()
    result = mgr.narrator_replay_snapshot()
    assert result["kind"] == "incident"
    assert result["driver_name"] == "Driver"
    assert result["severity"] == "MODERATE" and result["severity_estimated"]


def test_unknown_startup_focus_aborts_and_restores_live():
    mgr = ReplayManager()
    ctrl = FakeController()
    ctrl.get_focused_driver = lambda: None
    dap = FakeAutopilot()
    mgr.set_controller(ctrl)
    mgr.set_autopilots(dap)
    mgr.trigger_manual_replay(10, driver_id=3)
    _run(mgr, ctrl, 6)
    assert len(ctrl.focus) == MAX_REPLAY_RETRIES
    assert mgr.get_state() == ReplayState.COOLDOWN
    assert not ctrl.replay_active and dap.active


def test_unknown_playing_focus_aborts_without_blind_camera_commands():
    mgr = ReplayManager()
    ctrl = FakeController()
    mgr.set_controller(ctrl)
    mgr.trigger_manual_replay(20, driver_id=3)
    _run(mgr, ctrl, 2)
    assert mgr.is_playing_replay()
    ctrl.get_focused_driver = lambda: None
    _run(mgr, ctrl, 8)
    assert mgr.get_state() == ReplayState.COOLDOWN
    assert len(ctrl.focus) == len(ctrl.cameras) == 1
    assert not ctrl.replay_active


class DelayedEntryController(FakeController):
    def toggle_replay_mode(self):
        self.toggles += 1
        # The REST command is accepted before the simulator changes mode.
        return True


def test_delayed_entry_confirmation_does_not_toggle_twice():
    mgr = ReplayManager()
    ctrl = DelayedEntryController()
    mgr.set_controller(ctrl)
    mgr.trigger_manual_replay(10.0, driver_id=3)
    # Isolate the entry logic from the configurable initial delay.
    mgr._try_toggle_replay()
    assert mgr.get_state() == ReplayState.ENTERING_REPLAY
    assert ctrl.toggles == 1
    mgr._startup_timer = 1.0
    mgr._try_toggle_replay()
    assert ctrl.toggles == 1
    assert not ctrl.times
    ctrl.replay_active = True
    mgr._try_toggle_replay()
    assert mgr.get_state() == ReplayState.SEEKING
    assert ctrl.toggles == 1


def test_entry_confirmation_expiry_respects_retry_budget():
    from incidents.replay_manager import ENTRY_CONFIRM_GRACE
    mgr = ReplayManager()
    ctrl = DelayedEntryController()
    mgr.set_controller(ctrl)
    mgr.trigger_manual_replay(10.0, driver_id=3)
    mgr._try_toggle_replay()
    for attempt in range(MAX_REPLAY_RETRIES):
        assert ctrl.toggles == attempt + 1
        mgr._startup_timer += ENTRY_CONFIRM_GRACE + 0.1
        mgr._try_toggle_replay()
    assert ctrl.toggles == MAX_REPLAY_RETRIES
    assert mgr.get_state() == ReplayState.RETURNING_TO_LIVE
    assert not ctrl.times
