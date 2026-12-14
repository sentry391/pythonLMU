"""Isolated native contact diagnostics; never commands the simulator."""
import threading
import time
from incidents.native_contacts import NativeContactTracker, resolve_player, contact_group
from incidents.diagnostics import shared_diagnostics

class NativeContactMonitor:
    def __init__(self, client, race_data, live_allowed, interval=1.0, on_contact=None, evidence=None, on_accident=None, on_evaluation=None):
        self.client = client
        self.race_data = race_data
        self.live_allowed = live_allowed
        self.interval = interval
        self.on_contact = on_contact
        self.evidence = evidence
        self.on_accident = on_accident
        self.on_evaluation = on_evaluation
        self.tracker = NativeContactTracker()
        self.stop_event = threading.Event()
        self.worker = None
        self._last_status = None
        self._pending = []
        self._pending_generation = None
        self._promoted = {}

    def start(self):
        if self.worker is not None and self.worker.is_alive():
            return
        self.tracker.reset()
        self._pending.clear()
        self._promoted.clear()
        self._pending_generation = None
        self._last_status = None
        self.stop_event.clear()
        self.worker = threading.Thread(target=self._run, daemon=True,
                                       name="native-contact-monitor")
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        if self.worker is not None and self.worker is not threading.current_thread():
            self.worker.join(timeout=3)

    def _status(self, status, **fields):
        if status != self._last_status:
            self._last_status = status
            shared_diagnostics().record("native_contact_status", status=status, **fields)

    def poll(self):
        frame = self.race_data.get_narrator_snapshot()
        if frame is None or not self.live_allowed():
            for contact, slot, _ in self._pending:
                self._evaluation_skipped(contact, slot, self._pending_generation, "live_unavailable")
            self._pending.clear()
            self._status("waiting_live")
            return
        generation, _, session, _ = frame
        payload = self.client.get_native_incidents()
        current = self.race_data.get_narrator_snapshot()
        if (self.stop_event.is_set() or current is None or current[0] != generation
                or not self.live_allowed()):
            return
        _, _, session, rows = current
        self._finish_evidence(generation, session, rows)
        from incidents.native_contacts import parse_contacts
        contacts = parse_contacts(payload)
        if contacts is None:
            self._status("unavailable_or_invalid")
            return
        self._status("available", count=len(contacts), generation=generation)
        _, _, session, rows = current
        key = (generation, session.session, session.track_name)
        for contact, continued in self.tracker.ingest(payload, key, rows):
            slot = resolve_player(contact.player, rows)
            shared_diagnostics().record("native_contact_observed", player=contact.player,
                contact_with=contact.contact_with, et=contact.et, slot=slot,
                continuation=continued, generation=generation,
                live_time=session.current_event_time,
                time_delta=session.current_event_time-contact.et,
                replay_enabled=False,
                physical_evidence=self.evidence.assess(slot, contact.player, contact.et)
                if self.evidence is not None else None)
            if self.evidence is not None and slot is not None:
                if -2.0 <= session.current_event_time-contact.et <= 8.0:
                    self._pending.append((contact, slot, time.monotonic()))
                    if len(self._pending) > 256:
                        old, old_slot, _ = self._pending.pop(0)
                        self._evaluation_skipped(old, old_slot, generation, "queue_capacity")
                else:
                    self._evaluation_skipped(contact, slot, generation, "outside_time_window")
            else:
                self._evaluation_skipped(contact, slot, generation,
                    "unresolved_driver" if slot is None else "evidence_unavailable")
            if self.on_contact is not None and not self.stop_event.is_set():
                self.on_contact(contact, continued, slot, generation,
                                contact_group(contact, rows))

    def _evaluation_skipped(self, contact, slot, generation, reason):
        shared_diagnostics().record("native_contact_evaluation_skipped", player=contact.player,
            contact_with=contact.contact_with, et=contact.et, slot=slot,
            generation=generation, reason=reason)

    def _finish_evidence(self, generation, session, rows):
        if self._pending_generation != generation:
            for contact, slot, _ in self._pending:
                self._evaluation_skipped(contact, slot, self._pending_generation, "session_changed")
            self._pending.clear()
            self._pending_generation = generation
            self._promoted.clear()
        pending = self._pending
        self._pending = []
        for contact, slot, started in pending:
            if resolve_player(contact.player, rows) != slot:
                self._evaluation_skipped(contact, slot, generation, "identity_changed")
                continue
            age = time.monotonic() - started
            if age > 10:
                shared_diagnostics().record("native_contact_evaluated", player=contact.player,
                    et=contact.et, slot=slot, generation=generation, status="expired")
                continue
            if session.current_event_time < contact.et + 3.0:
                self._pending.append((contact, slot, started))
                continue
            result = self.evidence.assess(slot, contact.player, contact.et)
            from incidents.contact_evidence import assess_consequences
            if assess_consequences(result) == "unknown" and age < 6:
                self._pending.append((contact, slot, started))
                continue
            consequence = assess_consequences(result)
            shared_diagnostics().record("native_contact_evaluated", player=contact.player,
                contact_with=contact.contact_with, et=contact.et, slot=slot,
                generation=generation, physical_evidence=result,
                consequence=consequence, replay_enabled=False)
            if self.on_evaluation is not None and not self.stop_event.is_set():
                self.on_evaluation(contact, generation, contact_group(contact, rows), consequence)
            if self.on_accident is not None and not self.stop_event.is_set() and self.live_allowed():
                from incidents.native_promotion import build_native_accident
                group = contact_group(contact, rows)
                incident = build_native_accident(contact, slot, generation, group, result,
                                                 session.current_event_time)
                if incident is not None:
                    previous = self._promoted.get(group)
                    if previous is None or contact.et - previous > 5:
                        self._promoted[group] = contact.et
                        self.on_accident(incident)
                    elif contact.et > previous:
                        self._promoted[group] = contact.et

    def _run(self):
        while not self.stop_event.is_set():
            try:
                self.poll()
            except Exception as exc:
                self._status("error", detail=type(exc).__name__)
            self.stop_event.wait(self.interval)
