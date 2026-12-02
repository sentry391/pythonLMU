"""Regression tests for AutoReplayManager headless timer scheduling.

Guards the `_schedule_thread` fix: the previous lambda-default capture
(`lambda t=t, ...` used as the callback of the *same* threading.Timer) raised
UnboundLocalError on every plan, making every headless auto replay crash.
"""

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from replays.auto_replay_manager import AutoReplayManager


class TestHeadlessScheduling:

    def test_schedule_thread_does_not_raise_and_fires_once(self):
        mgr = AutoReplayManager(main_window=None)
        fired = []

        # Must NOT raise UnboundLocalError at schedule time (old bug).
        timer = mgr._schedule_thread(0.05, lambda: fired.append(True))
        assert timer is not None

        deadline = time.time() + 2.0
        while not fired and time.time() < deadline:
            time.sleep(0.02)
        assert fired == [True]
        assert mgr._pending_timers == set()

    def test_pending_timer_cancelled_on_disable(self):
        mgr = AutoReplayManager(main_window=None)
        fired = []

        mgr._schedule_thread(60.0, lambda: fired.append(True))
        assert mgr._pending_timers

        mgr.disable()
        assert mgr._pending_timers == set()

        time.sleep(0.2)
        assert fired == []

    def test_timer_finish_passes_positional_args(self):
        mgr = AutoReplayManager(main_window=None)
        calls = []

        mgr._schedule_thread(0.05, lambda a, b: calls.append((a, b)), 1, "x")
        deadline = time.time() + 2.0
        while not calls and time.time() < deadline:
            time.sleep(0.02)
        assert calls == [(1, "x")]
        assert mgr._pending_timers == set()

def test_duplicate_incidents_and_single_reservation(monkeypatch):
    from types import SimpleNamespace
    mgr = AutoReplayManager()
    mgr.enable()
    scheduled = []
    monkeypatch.setattr(mgr, "_schedule_thread",
                        lambda delay, fn, *args: scheduled.append((fn, args)))
    first = SimpleNamespace(driver_id=3, game_time=100.0)
    mgr.on_incident_detected(first)
    mgr.on_incident_detected(SimpleNamespace(driver_id=3, game_time=100.1))
    mgr.on_incident_detected(SimpleNamespace(driver_id=4, game_time=100.1))
    assert len(scheduled) == 1
    assert mgr._incident_queue.qsize() == 1
    mgr.disable()


def test_single_cooldown_retry(monkeypatch):
    from types import SimpleNamespace
    mgr = AutoReplayManager()
    mgr.enable()
    mgr._last_replay_time = time.monotonic()
    scheduled = []
    monkeypatch.setattr(mgr, "_schedule_thread",
                        lambda delay, fn, *args: scheduled.append((fn, args)))
    for driver_id in range(3):
        mgr.on_incident_detected(SimpleNamespace(driver_id=driver_id, game_time=100.0))
    assert len(scheduled) == 1
    assert mgr._incident_queue.qsize() == 3
    mgr.disable()


def test_stale_replay_callback_ignored_after_reenable(monkeypatch):
    from types import SimpleNamespace
    mgr = AutoReplayManager()
    mgr.enable()
    scheduled = []
    calls = []
    mgr.set_replay_callback(calls.append)
    monkeypatch.setattr(mgr, "_schedule_thread",
                        lambda delay, fn, *args: scheduled.append((fn, args)))
    mgr.on_incident_detected(SimpleNamespace(driver_id=3, game_time=100.0))
    fn, args = scheduled[0]
    mgr.disable()
    mgr.enable()
    fn(*args)
    assert calls == []
    mgr.disable()
