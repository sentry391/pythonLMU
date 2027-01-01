"""ReplayManager (port of broadcast/ReplayManager.h/cpp).

State machine driving automatic incident replays:
IDLE -> ENTERING_REPLAY -> SEEKING -> FOCUSING -> FOCUSING_CAMERA -> PLAYING
     -> RETURNING_TO_LIVE -> COOLDOWN -> IDLE.

The actual game control (toggleReplayMode / setReplayTime / focusDriver /
isReplayActive) is delegated to an injected "replay controller" so this class
stays testable without a live game. The controller can be None in tests / UI
modes that rely on the existing REST replay path.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, List, Optional

from incidents.models import GameState, ReplayConfig, ReplayState
from incidents.diagnostics import shared_diagnostics
from incidents.participants import bind_pair, combine_events, native_pair, same_collision

logger = logging.getLogger(__name__)

STARTUP_TIMEOUT = 12.0
ENTRY_CONFIRM_GRACE = 2.0
SEEK_DELAY = 0.1
FOCUS_DELAY = 0.1
CAMERA_SWITCH_DELAY = 0.15
RETURN_TO_LIVE_DELAY = 0.5
FOCUS_REFRESH_INTERVAL = 1.0
CAMERA_REFRESH_INTERVAL = 2.0
REPLAY_VERIFY_INTERVAL = 2.0
MAX_REPLAY_RETRIES = 3
MAX_RETURN_RETRIES = 3


@dataclass
class ReplayIncidentEvent:
    driver_id: int = -1
    game_time: float = 0.0
    camera_id: int = 4
    driver_name: str = ""
    priority: float = 0.0
    apply_lead_in: bool = True
    max_editorial_age: Optional[float] = None
    automatic_duration: Optional[float] = None
    automatic_lead_in: Optional[float] = None
    urgent: bool = False
    incident_id: int = 0
    severity_name: str = ''
    involved_drivers: tuple = ()
    target_generation: Optional[int] = None
    requires_recorded_target: bool = False
    severity_estimated: bool = False
    automatic_incident: bool = False
    participants: tuple = ()

    @classmethod
    def from_incident(cls, incident, driver_name=''):
        from incidents.models import Severity
        # Editorial freshness is independent of technical replay history.
        age = {Severity.LIGHT: 15.0, Severity.MODERATE: 30.0,
               Severity.SEVERE: 45.0, Severity.CRITICAL: 60.0}.get(incident.severity, 30.0)
        lead, duration = {Severity.LIGHT: (3.0, 7.0), Severity.MODERATE: (4.0, 10.0),
                          Severity.SEVERE: (5.0, 14.0), Severity.CRITICAL: (6.0, 18.0)}.get(incident.severity, (4.0, 10.0))
        if incident.involved_drivers:
            age = max(age, 60.0)
            lead, duration = 7.0, 20.0
        # Automatic replays use trackside TV framing, including isolated spins.
        # Manual replay camera selection remains independent.
        camera = 4
        return cls(driver_id=incident.driver_id, game_time=incident.game_time, camera_id=camera,
                   driver_name=driver_name, priority=incident.replay_priority,
                   max_editorial_age=age, automatic_duration=duration,
                   automatic_lead_in=lead,
                   urgent=incident.severity >= Severity.SEVERE or bool(incident.involved_drivers),
                   incident_id=incident.id, severity_name=incident.severity.name,
                   involved_drivers=tuple(incident.involved_drivers),
                   participants=getattr(incident, "participants", ()),
                   target_generation=getattr(incident, 'replay_generation', None),
                   requires_recorded_target=True, automatic_incident=True,
                   severity_estimated=getattr(incident, 'native_promoted', False))


# Callbacks invoked by the state machine to control the actual game.
class ReplayController:
    def toggle_replay_mode(self) -> bool:
        return False

    def is_replay_active(self) -> bool:
        return False

    def get_replay_status(self) -> Optional[bool]:
        return self.is_replay_active()

    def set_replay_time(self, target_time: float) -> bool:
        return False

    def focus_driver(self, driver_id: int) -> bool:
        return False

    def apply_camera(self, camera_id: int, driver_id: int) -> bool:
        return False

    def get_focused_driver(self) -> Optional[int]:
        return None


class ReplayManager:
    def __init__(self) -> None:
        self._controller: Optional[ReplayController] = None
        self._target_validator = None
        self._config = ReplayConfig()
        self._state = ReplayState.IDLE
        self._timer = 0.0
        self._cooldown_timer = 0.0
        self._startup_timer = 0.0
        self._entry_confirm_until = None
        self._current_game_time = 0.0
        self._pre_replay_game_time = 0.0
        self._active_duration = 10.0
        self._active_lead_in = 5.0
        self._queue: Deque[ReplayIncidentEvent] = deque()
        self._native_contacts = deque(maxlen=512)
        self._session_generation = None
        self._recent_automatic = deque(maxlen=128)

        self._current_event = ReplayIncidentEvent()
        self._last_manual_event = ReplayIncidentEvent()
        self._pending_manual = None
        self._manual_status = ''

        self._state_callback: Optional[Callable[[ReplayState, ReplayState], None]] = None

        self._driver_autopilot = None
        self._camera_autopilot = None
        self._driver_autopilot_was_enabled = False
        self._camera_autopilot_was_enabled = False

        self._focus_refresh_timer = 0.0
        self._camera_refresh_timer = 0.0
        self._replay_retry_count = 0
        self._return_to_live_retry_count = 0
        self._replay_verify_timer = 0.0

        # Guards queue/state mutations shared with the telemetry thread.
        self._lock = threading.Lock()
        self._diagnostics = shared_diagnostics()
        self._last_defer = None
        self._editorial_shadow_seen = deque(maxlen=256)
        from incidents.live_activity import LiveActivity
        self._live_activity = LiveActivity()
        self._activity_label = "unknown"
        self._activity_provider = None
        from incidents.replay_timeline import ReplayTimeline
        self._timeline = ReplayTimeline()
        self._last_status = 'unset'
        self._last_status_observed = None
        self._external_status = None
        self._external_check_at = 0.0

    def _diag(self, action, event=None, **fields):
        event = event if event is not None else self._current_event
        self._diagnostics.record(action, incident_id=event.incident_id,
            slot=event.driver_id, event_time=event.game_time, severity=event.severity_name,
            participants=list(event.involved_drivers), priority=event.priority,
            live_time=self._current_game_time, state=self._state.name, **fields)

    def _defer(self, event, reason):
        key = (event.driver_id, event.game_time, reason)
        if key != self._last_defer:
            self._diag('deferred', event, reason=reason)
            self._last_defer = key

    # -- Configuration / wiring -------------------------------------------------
    def set_live_activity_provider(self, provider):
        """Enable editorial protection using cached, read-only SHM frames."""
        self._activity_provider = provider
        self._live_activity.reset()
        self._activity_label = "unknown"

    def _observe_live_activity(self, clock_state):
        if self._activity_provider is None:
            return self._live_activity.observe(clock_state)
        try:
            frame = self._activity_provider()
        except Exception:
            frame = None
        # Keep the REST clock authoritative for replay positioning. SHM is
        # used only for the activity decision when the two clocks agree.
        if (frame is None or not math.isfinite(frame.game_time)
                or clock_state.game_time <= 0 or abs(frame.game_time-clock_state.game_time) > 2.0):
            self._live_activity.reset()
            return "unknown"
        return self._live_activity.observe(frame)

    def set_target_validator(self, validator):
        self._target_validator = validator

    def _target_reason(self, event):
        if self._target_validator is None:
            return None
        try:
            reason = self._target_validator(event)
        except Exception:
            logger.exception("[Replay] Cannot validate target")
            reason = "target_validation_error"
        return reason

    def _target_allowed(self, event):
        reason = self._target_reason(event)
        if reason is None:
            return True
        self._diag("discarded", event, reason=reason)
        logger.info("[Replay] Skipping unavailable target: slot=%s reason=%s",
                    event.driver_id, reason)
        return False

    def set_controller(self, controller: ReplayController) -> None:
        self._controller = controller

    def set_config(self, cfg: ReplayConfig) -> None:
        self._config = cfg

    def get_config(self) -> ReplayConfig:
        return self._config

    def set_state_callback(self, cb: Callable[[ReplayState, ReplayState], None]) -> None:
        self._state_callback = cb

    def set_autopilots(self, driver_autopilot=None, camera_autopilot=None) -> None:
        self._driver_autopilot = driver_autopilot
        self._camera_autopilot = camera_autopilot

    def live_detection_allowed(self) -> bool:
        return not self.is_replay_active() and self._external_status is False

    def narrator_replay_snapshot(self):
        """Cached observation only. Never resolve participants from live slots."""
        observed = self._last_status_observed
        if observed is None or self._last_status is not True:
            return None
        age = time.monotonic() - observed
        if not 0 <= age <= 5.0:
            return None
        state = self._state
        if state == ReplayState.PLAYING:
            event = self._current_event
            incident = event.automatic_incident or event.incident_id > 0 or len(event.participants) > 1
            payload = {"kind": "incident" if incident else "manual",
                       "driver_name": event.driver_name if incident else "",
                       "event_time": event.game_time if incident else None}
            if incident and len(event.participants) > 1:
                payload["participants"] = [car.payload() for car in event.participants]
            if incident and event.severity_name in ("LIGHT", "MODERATE", "SEVERE", "CRITICAL"):
                payload["severity"] = event.severity_name
                payload["severity_estimated"] = event.severity_estimated
            if self._state != state or self._current_event is not event:
                return None
        elif state in (ReplayState.IDLE, ReplayState.COOLDOWN) and self._external_status is True:
            payload = {"kind": "external"}
        else:
            return None
        if self._last_status is not True or self._last_status_observed != observed:
            return None
        return dict(payload, age_s=age)

    def narrator_live_allowed(self) -> bool:
        """Conservative cached live status for external read-only consumers."""
        return (self.live_detection_allowed()
                and self._external_check_at > 0
                and time.monotonic() <= self._external_check_at + 1.0)

    def _poll_external_replay(self) -> bool:
        now = time.monotonic()
        if now >= self._external_check_at:
            self._external_check_at = now + 1.0
            previous = self._external_status
            self._external_status = self._replay_status()
            if self._external_status is None and (previous is not None or not getattr(self, "_unknown_status_reported", False)):
                self._diag("detection_blocked", reason="replay_status_unconfirmed")
                self._unknown_status_reported = True
            elif self._external_status is not None:
                self._unknown_status_reported = False
        return self._external_status is False

    # -- Queries ----------------------------------------------------------------
    def is_replay_active(self) -> bool:
        return self._state != ReplayState.IDLE and self._state != ReplayState.COOLDOWN

    def is_playing_replay(self) -> bool:
        return self._state == ReplayState.PLAYING

    def get_state(self) -> ReplayState:
        return self._state

    def get_timer(self) -> float:
        return self._timer

    def get_active_duration(self) -> float:
        return self._active_duration

    def get_cooldown_remaining(self) -> float:
        return self._cooldown_timer

    def get_cooldown_seconds(self) -> float:
        return self._config.cooldown_seconds

    def has_last_manual_replay(self) -> bool:
        return self._last_manual_event.driver_id >= 0

    def get_current_event(self) -> Optional[ReplayIncidentEvent]:
        if self._state == ReplayState.IDLE or self._state == ReplayState.COOLDOWN:
            return None
        return self._current_event

    def get_queue(self) -> List[ReplayIncidentEvent]:
        with self._lock:
            return list(self._queue)

    def set_enabled(self, enabled: bool) -> None:
        self._config.enabled = enabled

    def is_enabled(self) -> bool:
        return self._config.enabled

    def manual_request_status(self):
        pending = self._pending_manual
        if pending is not None:
            event, deadline = pending
            remaining = max(0, math.ceil(deadline - time.monotonic()))
            return f"Replay pendiente: {event.driver_name} ({remaining}s)"
        return self._manual_status

    def get_state_name(self) -> str:
        names = {
            ReplayState.IDLE: "Idle",
            ReplayState.ENTERING_REPLAY: "Entering Replay",
            ReplayState.SEEKING: "Seeking",
            ReplayState.FOCUSING: "Focusing",
            ReplayState.FOCUSING_CAMERA: "Switching Camera",
            ReplayState.PLAYING: "Playing",
            ReplayState.RETURNING_TO_LIVE: "Returning to Live",
            ReplayState.COOLDOWN: "Cooldown",
        }
        return names.get(self._state, "Unknown")

    # -- Public control ---------------------------------------------------------
    def record_native_contact(self, contact, continued, slot, generation, group):
        """Enrich pending physical accidents; never enqueue a contact on its own."""
        if (generation is None or slot is None or slot < 0
                or not math.isfinite(contact.et) or not contact.player.strip()):
            return
        with self._lock:
            if self._session_generation is not None and generation < self._session_generation:
                return
            self._native_contacts.append((generation, slot, contact.player.strip().casefold(),
                                          contact.et, group, native_pair(contact, slot, group)))
            for event in self._queue:
                self._attach_participants(event)
                self._extend_from_native(event)
            # Native evidence can arrive after both SHM requests were queued.
            # Queue order already expresses editorial priority.
            retained = deque()
            for event in self._queue:
                if any(self._same_automatic_accident(other, event) for other in self._recent_automatic):
                    self._diag("discarded", event, reason="native_correlated_duplicate")
                    continue
                match = next((other for other in retained if self._same_automatic_accident(other, event)), None)
                if match is not None:
                    combine_events(match, event)
                    self._diag("discarded", event, reason="native_correlated_duplicate")
                else:
                    retained.append(event)
            self._queue = retained

    def _attach_participants(self, event):
        # Only classified automatic events may acquire extra participants.
        # Keep other recorded targets subject to the reciprocal-evidence rule.
        if not event.automatic_incident or event.target_generation is None:
            return
        for row in self._native_contacts:
            if row[0] == event.target_generation:
                bind_pair(event, row[5], row[3])

    def _extend_from_native(self, event):
        # Caller holds the queue lock. Never mutate the active replay or manual plans.
        if (not self._config.adaptive_timing or not event.requires_recorded_target
                or event.target_generation is None or event.automatic_duration is None
                or not event.driver_name.strip() or not math.isfinite(event.game_time)):
            return
        rows = sorted((row for row in self._native_contacts
                       if row[0] == event.target_generation
                       and abs(row[3]-event.game_time) <= 16.0), key=lambda row: row[3])
        seeds = [row for row in rows if row[1] == event.driver_id
                 and row[2] == event.driver_name.strip().casefold()
                 and abs(row[3]-event.game_time) <= 1.0]
        if not seeds:
            return
        seed = min(seeds, key=lambda row: abs(row[3]-event.game_time))
        last = seed[3]
        for row in rows:
            if row[4] != seed[4] or row[3] < last:
                continue
            if row[3] - last > 5.0 or row[3] - event.game_time > 15.0:
                break
            last = row[3]
        lead = event.automatic_lead_in or 0.0
        target = max(0.0, event.game_time-lead)
        duration = min(25.0, max(0.0, last+5.0-target))
        if duration > event.automatic_duration:
            event.automatic_duration = duration
            self._diag("native_replay_extended", event, last_contact_et=last,
                       duration=duration, lead_in=lead)

    def _same_automatic_accident(self, a, b):
        if (not a.requires_recorded_target or not b.requires_recorded_target
                or a.target_generation is None or a.target_generation != b.target_generation):
            return False
        if abs(a.game_time-b.game_time) > 5.0:
            return False
        if (a.driver_id == b.driver_id and bool(a.driver_name.strip())
                and a.driver_name.strip().casefold() == b.driver_name.strip().casefold()):
            return True
        if a.driver_id == b.driver_id or not a.driver_name.strip() or not b.driver_name.strip():
            return False
        if same_collision(a, b):
            return True
        # Older contact sources without a resolved partner name still need
        # reciprocal, identity-matched evidence.
        def groups(event):
            return {row[4] for row in self._native_contacts
                    if row[0] == event.target_generation
                    and row[1] == event.driver_id
                    and row[2] == event.driver_name.strip().casefold()
                    and abs(row[3]-event.game_time) <= 1.0
                    and row[4] == ("pair", *sorted((a.driver_id, b.driver_id)))}
        return bool(groups(a) & groups(b))

    def queue_incident(self, event: ReplayIncidentEvent) -> None:
        if not self._target_allowed(event):
            return
        with self._lock:
            if (self._session_generation is not None and event.target_generation is not None
                    and event.target_generation < self._session_generation):
                self._diag('rejected', event, reason='target_session_changed')
                return
            if not self._config.auto_replay_enabled:
                self._diag('rejected', event, reason='automatic_disabled')
                return
            self._attach_participants(event)
            if any(self._same_automatic_accident(e, event) for e in self._recent_automatic):
                self._diag('rejected', event, reason='recent_automatic_duplicate')
                return
            for e in self._queue:
                if self._same_automatic_accident(e, event):
                    # Prefer the highest-priority camera target before selection.
                    # Never replace an already selected replay.
                    if e.driver_id != event.driver_id and event.priority > e.priority:
                        combine_events(event, e)
                        self._queue.remove(e)
                        self._diag('discarded', e, reason='higher_priority_correlated_target')
                        break
                    combine_events(e, event)
                    self._diag('rejected', event, reason='correlated_duplicate')
                    return
                if e.driver_id == event.driver_id and \
                        abs(e.game_time - event.game_time) < 0.5:
                    self._diag('rejected', event, reason='queued_duplicate')
                    return
            if self._current_event.driver_id == event.driver_id and \
                    abs(self._current_event.game_time - event.game_time) < 0.5:
                self._diag('rejected', event, reason='active_duplicate')
                return

            self._extend_from_native(event)
            # Insert keeping the queue sorted by priority (highest first).
            idx = 0
            for e in self._queue:
                if e.priority < event.priority:
                    break
                idx += 1
            self._queue.insert(idx, event)
            self._diag('queued', event)
            while len(self._queue) > self._config.max_queue_size:
                self._diag('discarded', self._queue.pop(), reason='queue_capacity')

    def synchronize_session(self, generation):
        """Discard previous timeline state; preserve already received new events."""
        if generation is None or generation == self._session_generation:
            return False
        previous = self._session_generation
        self._cancel_pending_manual('session_changed')
        with self._lock:
            self._session_generation = generation
            retained = deque()
            for event in self._queue:
                if event.target_generation == generation:
                    retained.append(event)
                else:
                    self._diag("discarded", event, reason="session_changed")
            self._queue = retained
            self._native_contacts = deque((c for c in self._native_contacts
                                           if c[0] == generation), maxlen=512)
            self._recent_automatic.clear()
            self._editorial_shadow_seen.clear()
            self._last_manual_event = ReplayIncidentEvent()
            self._last_defer = None
            self._current_game_time = 0.0
            self._pre_replay_game_time = 0.0
            self._live_activity.reset()
            self._activity_label = "unknown"
        self._diag("replay_session_reset", previous_generation=previous,
                   generation=generation)
        if self.is_replay_active():
            self._return_to_live()
        else:
            self._cooldown_timer = 0.0
            self._set_state(ReplayState.IDLE)
        return True

    def discard_unavailable_target(self, slot, name, generation):
        def matches(event):
            return (event.driver_id == slot and event.target_generation == generation
                    and event.driver_name.strip() == name.strip())
        with self._lock:
            retained = deque()
            for event in self._queue:
                if matches(event):
                    self._diag('discarded', event, reason='driver_no_longer_present')
                else:
                    retained.append(event)
            self._queue = retained
            if matches(self._last_manual_event):
                self._last_manual_event = ReplayIncidentEvent()
        if self._pending_manual is not None and matches(self._pending_manual[0]):
            self._cancel_pending_manual('driver_no_longer_present')

    def clear_queue(self) -> None:
        with self._lock:
            for event in self._queue:
                self._diag('discarded', event, reason='queue_cleared')
            self._queue.clear()
            self._last_defer = None

    def trigger_manual_replay(self, seconds_back: float, driver_id: int = -1,
                              camera_id: int = 4) -> None:
        self._cancel_pending_manual('superseded')
        event = ReplayIncidentEvent(driver_id=driver_id, camera_id=camera_id,
                                    game_time=max(0.0, self._current_game_time - seconds_back),
                                    apply_lead_in=False)
        if not self._target_allowed(event):
            return
        if self._state != ReplayState.IDLE:
            self.abort_replay()
            if self._state == ReplayState.RETURNING_TO_LIVE:
                return
        if self._begin_replay(event):
            self._last_manual_event = event

    def trigger_incident_replay(self, driver_id: int, game_time: float,
                                camera_id: int = 4, *, driver_name="", target_generation=None, participants=()) -> bool:
        # LMU slot IDs are sparse identifiers, not a 0..63 grid index.
        if driver_id < 0:
            self._diag("manual_rejected", reason="invalid_slot", requested_slot=driver_id)
            return False
        event = ReplayIncidentEvent(driver_id=driver_id, camera_id=camera_id,
                                    game_time=game_time, driver_name=driver_name,
                                    target_generation=target_generation, participants=participants,
                                    requires_recorded_target=True)
        self._cancel_pending_manual('superseded')
        self._manual_status = ''
        self._diag("manual_requested", event, target_generation=target_generation)
        reason = self._target_reason(event)
        if reason == 'target_data_unready' and target_generation is not None and driver_name:
            return self._defer_manual(event, reason)
        if reason is not None:
            self._manual_status = f'Replay rechazado: {reason}'
            self._diag("manual_rejected", event, reason=reason)
            return False
        if not self._check_manual_history(event):
            return False
        if self._state not in (ReplayState.IDLE, ReplayState.COOLDOWN):
            self.abort_replay()
            if self._state == ReplayState.RETURNING_TO_LIVE:
                if target_generation is not None and driver_name:
                    return self._defer_manual(event, 'live_restoration_pending')
                self._diag("manual_rejected", event, reason="live_restoration_pending")
                return False
        if not self._begin_replay(event):
            self._diag("manual_rejected", event, reason="startup_not_accepted")
            return False
        self._last_manual_event = event
        self._manual_status = f'Replay aceptado: {event.driver_name}'
        self._diag("manual_accepted", event)
        return True

    def _check_manual_history(self, event, *, lead_in=None, deferred=False):
        """Keep a recorded incident tied to its original footage, including the lead-in."""
        if not event.requires_recorded_target or event.automatic_incident:
            return True
        if lead_in is None:
            lead_in = self._event_timing(event)[1]
        live = self._current_game_time
        earliest = max(0.0, live - self._config.max_replay_depth)
        if (math.isfinite(live) and math.isfinite(event.game_time)
                and 0 < event.game_time <= live and max(0.0, event.game_time - lead_in) >= earliest):
            return True
        if deferred:
            self._cancel_pending_manual('outside_history')
        else:
            self._diag('manual_rejected', event, reason='outside_history', earliest=earliest)
        self._manual_status = 'Repetición fuera del historial disponible'
        return False

    def _cancel_pending_manual(self, reason):
        pending, self._pending_manual = self._pending_manual, None
        if pending is not None:
            self._manual_status = f'Replay cancelado: {reason}'
            self._diag('manual_cancelled', pending[0], reason=reason)

    def _defer_manual(self, event, reason):
        self._pending_manual = (event, time.monotonic() + 8.0)
        self._diag('manual_deferred', event, reason=reason)
        return True

    def _retry_pending_manual(self):
        pending = self._pending_manual
        if pending is None:
            return False
        event, deadline = pending
        if time.monotonic() >= deadline:
            self._cancel_pending_manual('timeout')
            return False
        if self.is_replay_active() or self._external_status is not False:
            return True
        reason = self._target_reason(event)
        if reason == 'target_data_unready':
            return True
        if reason is not None:
            self._cancel_pending_manual(reason)
            return False
        if not self._check_manual_history(event, deferred=True):
            return False
        self._pending_manual = None
        if self._begin_replay(event):
            self._last_manual_event = event
            self._manual_status = f'Replay aceptado: {event.driver_name}'
            self._diag('manual_accepted', event, deferred=True)
        else:
            self._manual_status = 'Replay rechazado: startup_not_accepted'
            self._diag('manual_rejected', event, reason='startup_not_accepted')
        return True

    def repeat_last_manual_replay(self) -> bool:
        self._cancel_pending_manual('superseded')
        self._manual_status = ''
        event = self._last_manual_event
        if event.driver_id < 0 or not self._target_allowed(event) or not self._check_manual_history(event):
            return False
        if self._state != ReplayState.IDLE:
            self.abort_replay()
            if self._state == ReplayState.RETURNING_TO_LIVE:
                return False
        return self._begin_replay(event)

    def abort_replay(self) -> None:
        self._cancel_pending_manual('aborted')
        if self._state not in (ReplayState.IDLE, ReplayState.COOLDOWN):
            self._return_to_live()
            self._attempt_return_to_live()
            return
        self._finish_return_to_live()

    def _finish_return_to_live(self) -> None:
        if not self._restore_autopilots():
            logger.warning('[Replay] Live confirmed; autopilot restoration still pending')
            self._set_state(ReplayState.RETURNING_TO_LIVE)
            self._timer = 0.0
            return
        self._external_status = False
        self._external_check_at = 0.0
        self._diag('live_restored')
        self._current_event = ReplayIncidentEvent()
        self._replay_retry_count = 0
        self._return_to_live_retry_count = 0
        self._cooldown_timer = self._config.cooldown_seconds
        self._set_state(ReplayState.COOLDOWN)

    def _replay_status(self) -> Optional[bool]:
        if self._controller is None:
            return False
        try:
            status = self._controller.get_replay_status()
            status = status if isinstance(status, bool) else None
            if status != self._last_status:
                self._diag('simulator_status', replay_active=status)
            self._last_status = status
            self._last_status_observed = time.monotonic()
            return status
        except Exception as e:
            logger.warning("[Replay] Cannot confirm replay status: %s", e)
            self._last_status = None
            self._last_status_observed = None
            return None

    def _attempt_return_to_live(self) -> None:
        status = self._replay_status()
        if status is True:
            self._ctrl("toggle_replay_mode")
            status = self._replay_status()
        if status is False:
            self._finish_return_to_live()
        else:
            self._return_to_live_retry_count += 1
            if self._return_to_live_retry_count == MAX_RETURN_RETRIES:
                logger.error("[Replay] Live status unconfirmed; autopilots remain paused while retrying")
            self._timer = 0.0

    # -- Tick -------------------------------------------------------------------
    def tick(self, delta_time: float, state: GameState) -> None:
        if self._pending_manual is not None and time.monotonic() >= self._pending_manual[1]:
            self._cancel_pending_manual('timeout')
        # Never take ownership of an externally initiated replay while idle.
        if not self.is_replay_active() and not self._poll_external_replay():
            self._live_activity.reset()
            self._activity_label = "unknown"
            return
        if self.is_replay_active():
            self._live_activity.reset()
            self._activity_label = "unknown"
        else:
            activity = self._observe_live_activity(state)
            if activity != self._activity_label:
                self._activity_label = activity
                self._diag("live_activity_shadow", activity=activity,
                           mode="active" if self._activity_provider is not None else "shadow")
        # The replay cursor is not a live clock. Freeze the reference until live.
        if state.game_time > 0.0 and not self.is_replay_active():
            if self._current_game_time > 0 and state.game_time < self._current_game_time - 2.0:
                self.clear_queue()
                self._cancel_pending_manual('clock_reset')
                self._last_manual_event = ReplayIncidentEvent()
                logger.info("[Replay] Live clock reset; discarded previous timeline events")
            self._current_game_time = state.game_time

        if not self._config.enabled and self._state != ReplayState.RETURNING_TO_LIVE:
            self._cancel_pending_manual('disabled')
            if self.is_replay_active():
                self.abort_replay()
            return

        if not self._config.auto_replay_enabled:
            self.clear_queue()

        if not self.is_replay_active() and self._retry_pending_manual():
            return

        if self._state == ReplayState.IDLE:
            self._cooldown_timer = max(0.0, self._cooldown_timer - delta_time)
            if self._config.auto_replay_enabled and self._cooldown_timer <= 0.0 and self._queue:
                self._process_queue()

        elif self._state == ReplayState.COOLDOWN:
            self._cooldown_timer -= delta_time
            if self._cooldown_timer <= 0.0:
                self._set_state(ReplayState.IDLE)

        elif self._state == ReplayState.ENTERING_REPLAY:
            self._timer += delta_time
            self._startup_timer += delta_time
            if self._startup_timer > STARTUP_TIMEOUT:
                self._abort_startup("startup_timeout")
                return
            enter_delay = max(self._config.delay_seconds, 0.0)
            if self._entry_confirm_until is not None or self._timer >= enter_delay:
                self._try_toggle_replay()

        elif self._state == ReplayState.SEEKING:
            self._timer += delta_time
            self._startup_timer += delta_time
            if self._startup_timer > STARTUP_TIMEOUT:
                self._abort_startup("startup_timeout")
                return
            if self._timer >= SEEK_DELAY:
                lead_in = self._active_lead_in
                if not self._check_manual_history(self._current_event, lead_in=lead_in):
                    self._abort_startup("outside_history")
                    return
                target_time = max(0.0, self._current_event.game_time - lead_in)
                latest = self._current_game_time
                earliest = max(0.0, self._current_game_time - self._config.max_replay_depth)
                target_time = max(earliest, min(latest, target_time))

                if self._controller is None or \
                        self._ctrl("set_replay_time", target_time):
                    self._timeline.seek(target_time)
                    self._diag("replay_seek_accepted", **self._timeline.fields())
                    self._replay_retry_count = 0
                    self._set_state(ReplayState.FOCUSING)
                else:
                    self._replay_retry_count += 1
                    logger.warning("[Replay] Failed to seek to incident (attempt %s/%s)",
                                   self._replay_retry_count, MAX_REPLAY_RETRIES)
                    if self._replay_retry_count < MAX_REPLAY_RETRIES:
                        self._timer = 0.0
                    else:
                        logger.warning("[Replay] Aborting unprepared replay")
                        self._abort_startup("seek_rejected")

        elif self._state == ReplayState.FOCUSING:
            self._timer += delta_time
            self._startup_timer += delta_time
            if self._startup_timer > STARTUP_TIMEOUT:
                self._abort_startup("startup_timeout")
                return
            if self._timer >= FOCUS_DELAY:
                if self._current_event.driver_id >= 0:
                    if not self._ctrl("focus_driver", self._current_event.driver_id):
                        self._replay_retry_count += 1
                        if self._replay_retry_count >= MAX_REPLAY_RETRIES:
                            self._diag("focus_verification_failed", stage="focus_command", observed_slot=None)
                            self._abort_startup("focus_command_rejected")
                        else:
                            self._timer = 0.0
                        return
                # Preserve retry budget until the requested focus is verified.
                self._set_state(ReplayState.FOCUSING_CAMERA)

        elif self._state == ReplayState.FOCUSING_CAMERA:
            self._timer += delta_time
            self._startup_timer += delta_time
            if self._startup_timer > STARTUP_TIMEOUT:
                self._abort_startup("startup_timeout")
                return
            if self._timer >= CAMERA_SWITCH_DELAY:
                if self._current_event.driver_id >= 0:
                    if not self._ctrl("apply_camera", self._current_event.camera_id,
                                      self._current_event.driver_id):
                        self._abort_startup("camera_command_rejected")
                        return
                # HTTP acceptance does not prove that the simulator selected
                # the requested driver. Verify after applying the camera.
                focused = self._read_replay_focus()
                requested = self._current_event.driver_id
                if requested >= 0:
                    self._diag("focus_verification", requested_slot=requested,
                               observed_slot=focused, stage="startup")
                    if focused != requested:
                        self._replay_retry_count += 1
                        if self._replay_retry_count >= MAX_REPLAY_RETRIES:
                            self._diag("focus_verification_failed", stage="startup", observed_slot=focused)
                            self._abort_startup("focus_not_confirmed")
                        else:
                            self._set_state(ReplayState.FOCUSING)
                        return
                self._replay_retry_count = 0
                self._focus_refresh_timer = 0.0
                self._set_state(ReplayState.PLAYING)

        elif self._state == ReplayState.PLAYING:
            self._timer += delta_time
            if self._timeline.sample_due():
                self._diag("replay_clock_sample", rest_session_et=state.game_time,
                           **self._timeline.fields())

            # Keep the shot stable; repair focus only if the simulator reports
            # that it has actually changed. Never reissue camera commands blindly.
            self._replay_verify_timer += delta_time
            if self._replay_verify_timer >= REPLAY_VERIFY_INTERVAL:
                self._replay_verify_timer = 0.0
                if self._controller is not None and self._replay_status() is False:
                    logger.warning("[Replay] Game exited replay mode unexpectedly")
                    self._return_to_live()
                    return
                if self._current_event.driver_id >= 0 and self._controller is not None:
                    focused = self._read_replay_focus()
                    if focused == self._current_event.driver_id:
                        self._replay_retry_count = 0
                    if focused != self._current_event.driver_id:
                        self._diag("focus_verification", requested_slot=self._current_event.driver_id,
                                   observed_slot=focused, stage="playing")
                        self._replay_retry_count += 1
                        if self._replay_retry_count >= MAX_REPLAY_RETRIES:
                            self._diag("focus_verification_failed", stage="playing", observed_slot=focused)
                            self._return_to_live()
                            return
                        # Unknown focus may be a transient REST failure. Do not
                        # issue camera commands blindly; bound the verification retries.
                        if focused is None:
                            return
                        if not self._ctrl("focus_driver", self._current_event.driver_id):
                            self._return_to_live()
                            return
                        if not self._ctrl("apply_camera", self._current_event.camera_id,
                                          self._current_event.driver_id):
                            self._return_to_live()
                            return

            if self._timer >= self._active_duration:
                self._return_to_live()

        elif self._state == ReplayState.RETURNING_TO_LIVE:
            self._timer += delta_time
            if self._timer >= RETURN_TO_LIVE_DELAY:
                self._attempt_return_to_live()

    # -- Internals --------------------------------------------------------------
    def _set_state(self, new_state: ReplayState) -> None:
        if self._state == new_state:
            return
        old_state = self._state
        self._state = new_state
        if old_state == ReplayState.ENTERING_REPLAY:
            self._entry_confirm_until = None
        if new_state == ReplayState.PLAYING:
            self._timeline.start_playing()
            self._diag("replay_playback_started", **self._timeline.fields())
        elif old_state == ReplayState.PLAYING:
            self._diag("replay_playback_ended", **self._timeline.fields())
        self._diag('state_changed', previous=old_state.name, next_state=new_state.name)
        self._timer = 0.0
        if new_state in (ReplayState.PLAYING, ReplayState.RETURNING_TO_LIVE,
                         ReplayState.COOLDOWN, ReplayState.IDLE):
            self._startup_timer = 0.0
        if self._state_callback:
            self._state_callback(old_state, new_state)

    def _begin_replay(self, event: ReplayIncidentEvent) -> bool:
        if not self._target_allowed(event):
            return False
        with self._lock:
            self._current_event = event
            if event.requires_recorded_target:
                self._recent_automatic.append(event)
            self._active_duration, self._active_lead_in = self._event_timing(event)
            self._pre_replay_game_time = self._current_game_time
            self._replay_retry_count = 0
            self._return_to_live_retry_count = 0
            self._startup_timer = 0.0
            self._camera_refresh_timer = 0.0
            self._replay_verify_timer = 0.0
        self._last_defer = None
        self._timeline.begin(event.game_time)
        self._diag('replay_selected', duration=self._active_duration, lead_in=self._active_lead_in,
                   **self._timeline.fields())
        self._set_state(ReplayState.ENTERING_REPLAY)
        try:
            self._pause_autopilots()
        except Exception:
            logger.exception("[Replay] Cannot suspend autopilots")
            self._abort_startup("autopilot_pause_failed")
            return False
        return True

    def _pause_autopilots(self) -> None:
        self._driver_autopilot_was_enabled = False
        self._camera_autopilot_was_enabled = False
        if self._driver_autopilot is not None and hasattr(self._driver_autopilot, "is_active"):
            self._driver_autopilot_was_enabled = bool(self._driver_autopilot.is_active)
            if self._driver_autopilot_was_enabled:
                self._driver_autopilot.stop()
        if self._camera_autopilot is not None and hasattr(self._camera_autopilot, "is_active"):
            self._camera_autopilot_was_enabled = bool(self._camera_autopilot.is_active)
            if self._camera_autopilot_was_enabled:
                self._camera_autopilot.stop()

    def _restore_autopilots(self) -> bool:
        if self._driver_autopilot_was_enabled and self._driver_autopilot is not None:
            if self._try_resume(self._driver_autopilot, after_replay=True):
                self._driver_autopilot_was_enabled = False
        if self._camera_autopilot_was_enabled and self._camera_autopilot is not None:
            if self._try_resume(self._camera_autopilot, after_replay=True):
                self._camera_autopilot_was_enabled = False

        return not ((self._driver_autopilot_was_enabled and self._driver_autopilot is not None)
                    or (self._camera_autopilot_was_enabled and self._camera_autopilot is not None))

    def _try_resume(self, autopilot, attempts: int = 1, after_replay: bool = False) -> bool:
        """Resume an autopilot with a few bounded retries.

        A failing start (thread re-spawn race after a short join) must not
        leave the autopilot silently stopped right after a replay.
        """
        for i in range(max(1, attempts)):
            try:
                # The driver must invalidate pre-replay focus, but only
                # after the simulator has confirmed live mode. Older/test
                # autopilots without the hook retain their start contract.
                resume = getattr(autopilot, "resume_after_replay", None) if after_replay else None
                if callable(resume):
                    resume()
                else:
                    autopilot.start()
                if autopilot.is_active:
                    return True
                raise RuntimeError('Autopilot did not become active')
            except Exception:
                logger.warning(f"[Replay] Failed to resume autopilot "
                               f"(attempt {i + 1}/{attempts})")
                # Retry on the next state-machine tick rather than sleeping here.
                break
        return False

    def _read_replay_focus(self) -> Optional[int]:
        if self._controller is None:
            return None
        try:
            value = self._controller.get_focused_driver()
            return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
        except Exception:
            return None

    def _ctrl(self, what: str, *args) -> bool:
        """Call the replay controller, treating exceptions as failures.

        The LMU REST/control API is flaky mid-session: a raised exception must
        behave like a failed attempt (retried) rather than aborting the state
        machine before autopilots are restored after a replay.
        """
        if self._controller is None:
            return False
        try:
            fn = getattr(self._controller, what)
            result = bool(fn(*args))
            self._diag('command', command=what, arguments=list(args), accepted=result)
            return result
        except Exception as e:
            self._diag('command', command=what, arguments=list(args), accepted=False, error=str(e))
            logger.warning(f"[Replay] Controller {what} error: {e}")
            return False

    def _try_toggle_replay(self) -> None:
        if self._controller is None:
            logger.warning("[Replay] No controller available")
            self._abort_startup('controller_unavailable')
            return

        status = self._replay_status()
        if status is True:
            self._replay_retry_count = 0
            self._set_state(ReplayState.SEEKING)
            return

        if self._entry_confirm_until is not None:
            if self._startup_timer < self._entry_confirm_until:
                return
            self._entry_confirm_until = None
            self._diag("entry_confirmation_expired", observed_status=status)
            # Do not toggle against an unknown state. The original retry
            # budget still applies to commands, not confirmation polls.
            if self._replay_retry_count >= MAX_REPLAY_RETRIES:
                self._abort_startup("entry_not_confirmed" if status is False else "entry_status_unknown")
                return

        accepted = None
        observed = status
        if status is False:
            accepted = self._ctrl("toggle_replay_mode")
            if accepted:
                observed = self._replay_status()
                if observed is True:
                    self._replay_retry_count = 0
                    self._set_state(ReplayState.SEEKING)
                    return
                self._replay_retry_count += 1
                self._entry_confirm_until = self._startup_timer + ENTRY_CONFIRM_GRACE
                self._diag("entry_confirmation_pending", observed_status=observed,
                           attempt=self._replay_retry_count, grace_seconds=ENTRY_CONFIRM_GRACE)
                return

        reason = ('entry_status_unknown' if observed is None else
                  'entry_command_rejected' if accepted is False else
                  'entry_not_confirmed')
        self._replay_retry_count += 1
        self._diag('entry_retry', reason=reason, initial_status=status,
                   command_accepted=accepted, observed_status=observed,
                   attempt=self._replay_retry_count, max_attempts=MAX_REPLAY_RETRIES)
        logger.warning(f"[Replay] Failed to enter replay mode (attempt "
                       f"{self._replay_retry_count}/{MAX_REPLAY_RETRIES})")
        if self._replay_retry_count < MAX_REPLAY_RETRIES:
            self._timer = 0.0
        else:
            logger.warning("[Replay] Max retries reached, aborting")
            self._abort_startup(reason)

    def _abort_startup(self, reason="startup_failed") -> None:
        self._diag("startup_aborted", reason=reason, attempts=self._replay_retry_count,
                   elapsed=self._startup_timer, observed_status=self._last_status)
        logger.warning("[Replay] Replay startup failed, aborting to live")
        self._startup_timer = 0.0
        self._replay_retry_count = 0
        self._return_to_live_retry_count = 0
        self._return_to_live()

    def _return_to_live(self) -> None:
        self._set_state(ReplayState.RETURNING_TO_LIVE)

    def _event_timing(self, event: ReplayIncidentEvent):
        """Freeze a replay plan; manual events retain operator-selected timing."""
        duration = self._config.duration_seconds
        lead = self._config.offset_seconds if event.apply_lead_in else 0.0
        if self._config.adaptive_timing and event.automatic_duration is not None:
            duration = event.automatic_duration
            lead = event.automatic_lead_in or 0.0
        return max(0.0, duration), max(0.0, lead)

    def _sporting_protection(self) -> float:
        director = self._driver_autopilot
        if director is None:
            return 0.0
        try:
            remaining = getattr(director, "sporting_replay_protection_remaining", None)
            return max(0.0, float(remaining())) if callable(remaining) else 0.0
        except Exception:
            logger.debug("[Replay] Sporting protection unavailable", exc_info=True)
            return 0.0

    def _process_queue(self) -> None:
        # Read the director outside the queue lock, without issuing game commands.
        protection = self._sporting_protection()
        with self._lock:
            deferred = []
            selected = None
            while self._queue:
                event = self._queue.popleft()
                if event.driver_id < 0:
                    self._diag('discarded', event, reason='invalid_slot')
                    continue
                if event.max_editorial_age is not None:
                    age = self._current_game_time - event.game_time
                    if age > event.max_editorial_age:
                        self._diag('discarded', event, reason='editorial_expiry', age=age)
                        logger.info("[Replay] Discarded editorially stale incident: slot=%s age=%.1fs",
                                    event.driver_id, age)
                        continue
                    if age < -0.5 or self._current_game_time <= 0.0:
                        # Keep a not-yet-reached event queued until the live clock catches up.
                        self._defer(event, 'live_clock')
                        deferred.append(event)
                        continue
                if event.automatic_incident:
                    from incidents.replay_editorial import shadow_decision
                    decision = shadow_decision(event.severity_name, protection,
                                               event.severity_estimated)
                    if decision == "reserve_for_quiet_period" and self._activity_label == "quiet":
                        decision = "consider_reserved_replay"
                    key = (event.target_generation, event.driver_id, event.game_time, decision, self._activity_label)
                    if key not in self._editorial_shadow_seen:
                        self._editorial_shadow_seen.append(key)
                        self._diag("editorial_shadow", event, recommendation=decision,
                                   sporting_protection=protection,
                                   severity_estimated=event.severity_estimated,
                                   mode="shadow", sporting_consequence="unknown",
                                   live_activity=self._activity_label)
                if event.automatic_incident and self._activity_provider is not None:
                    from incidents.replay_editorial import automatic_decision
                    action = automatic_decision(event.severity_name, protection,
                                                self._activity_label, event.severity_estimated)
                    if action == "discard_low_editorial_value":
                        self._diag("discarded", event, reason=action)
                        continue
                    if action.startswith("defer_"):
                        self._defer(event, action)
                        deferred.append(event)
                        continue
                if event.max_editorial_age is not None and not event.urgent and protection > 0.0:
                    # Legacy paths still retain their previous policy.
                    self._defer(event, 'sporting_protection')
                    deferred.append(event)
                    continue
                duration, lead = self._event_timing(event)
                target = max(0.0, event.game_time - lead)
                if event.automatic_duration is not None and self._config.adaptive_timing:
                    # Do not request footage newer than the confirmed live clock.
                    # Retain this event until the desired aftermath exists.
                    if target + duration > self._current_game_time:
                        self._defer(event, 'aftermath_not_available')
                        deferred.append(event)
                        continue
                earliest = max(0.0, self._current_game_time - self._config.max_replay_depth)
                if target < earliest:
                    self._diag('discarded', event, reason='outside_history')
                    logger.info("[Replay] Discarded incident outside replay history: slot=%s time=%s",
                                event.driver_id, event.game_time)
                    continue
                selected = event
                break
            self._queue.extendleft(reversed(deferred))
        if selected is not None:
            self._begin_replay(selected)
