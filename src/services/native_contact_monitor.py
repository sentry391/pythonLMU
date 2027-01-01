"""Isolated native contact diagnostics; never commands the simulator."""
from dataclasses import replace
import threading
import time
from incidents.participants import standing_car
from incidents.native_contacts import NativeContactTracker, resolve_player, contact_group, parse_contacts
from models.driver_identity import driver_identity
from incidents.diagnostics import shared_diagnostics

class NativeContactMonitor:
    def __init__(self, client, race_data, live_allowed, interval=3.0, on_contact=None, evidence=None, on_accident=None, on_evaluation=None):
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
        self._recent_pairs = {}
        self._baseline_et = None

    def start(self):
        if self.worker is not None and self.worker.is_alive():
            return
        self.tracker.reset()
        self._pending.clear()
        self._promoted.clear()
        self._recent_pairs.clear()
        self._baseline_et = None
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
            for contact, slot, _, group in self._pending:
                self._evaluation_skipped(contact, slot, self._pending_generation, "live_unavailable", group)
            self._pending.clear()
            self.tracker.reset()
            self._baseline_et = None
            self._recent_pairs.clear()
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
        contacts = parse_contacts(payload)
        if contacts is None:
            self._status("unavailable_or_invalid")
            return
        self._status("available", count=len(contacts), generation=generation)
        _, _, session, rows = current
        key = (generation, session.session, session.track_name)
        live_time = session.current_event_time
        baseline = self._baseline_et is None or self.tracker.session_key != key
        updates = self.tracker.ingest_parsed(contacts, key, rows)
        if baseline:
            self._baseline_et = live_time
            self._recent_pairs.clear()
            shared_diagnostics().record("native_contact_baseline", generation=generation,
                live_time=live_time, historical_rows=len(contacts))
            return
        # The API may deliver old rows after its first successful snapshot.
        # Never turn historical or out-of-window rows into broadcast incidents.
        self._recent_pairs = {g:c for g,c in self._recent_pairs.items()
                              if live_time-c.et <= 10}
        stale = duplicates = 0
        for contact, continued in updates:
            age = live_time-contact.et
            if contact.et <= self._baseline_et or not -2.0 <= age <= 8.0:
                stale += 1
                continue
            group = contact_group(contact, rows)
            previous = self._recent_pairs.get(group)
            # Collapse opposite-direction reports of the same uniquely
            # resolved pair within 1 s. Retain the first event timestamp;
            # never merge unrelated cars or extend the window by chaining.
            if (group[0] == "pair" and previous is not None
                    and abs(contact.et-previous.et) <= 1.0
                    and driver_identity(previous.player) == driver_identity(contact.contact_with)
                    and driver_identity(previous.contact_with) == driver_identity(contact.player)):
                duplicates += 1
                continue
            if group[0] == "pair":
                self._recent_pairs[group] = contact
            slot = resolve_player(contact.player, rows)
            shared_diagnostics().record("native_contact_observed", player=contact.player,
                contact_with=contact.contact_with, et=contact.et, slot=slot,
                continuation=continued, generation=generation,
                live_time=live_time, time_delta=age, replay_enabled=False)
            if self.on_contact is not None and not self.stop_event.is_set():
                if group[0] == "pair":
                    pair = tuple(standing_car(row) for row in rows if row.slot_id in group[1:]
                                 and not getattr(row, "disconnected", False)
                                 and not getattr(row, "suspended", False))
                    contact = replace(contact, participants=pair)
                self.on_contact(contact, continued, slot, generation, group)
            if self.evidence is not None and slot is not None:
                if -2.0 <= session.current_event_time-contact.et <= 8.0:
                    self._pending.append((contact, slot, time.monotonic(), group))
                    if len(self._pending) > 256:
                        old, old_slot, _, old_group = self._pending.pop(0)
                        self._evaluation_skipped(old, old_slot, generation, "queue_capacity", old_group)
                else:
                    self._evaluation_skipped(contact, slot, generation, "outside_time_window", group)
            else:
                self._evaluation_skipped(contact, slot, generation,
                    "unresolved_driver" if slot is None else "evidence_unavailable", group)
        if stale or duplicates:
            shared_diagnostics().record("native_contact_filtered", generation=generation,
                stale=stale, reciprocal_duplicates=duplicates)

    def _evaluation_skipped(self, contact, slot, generation, reason, group):
        shared_diagnostics().record("native_contact_evaluation_skipped", player=contact.player,
            contact_with=contact.contact_with, et=contact.et, slot=slot,
            generation=generation, reason=reason)
        if self.on_evaluation is not None and not self.stop_event.is_set():
            self.on_evaluation(contact, generation, group, "unknown")

    def _finish_evidence(self, generation, session, rows):
        if self._pending_generation != generation:
            for contact, slot, _, group in self._pending:
                self._evaluation_skipped(contact, slot, self._pending_generation, "session_changed", group)
            self._pending.clear()
            self._pending_generation = generation
            self._promoted.clear()
        pending = self._pending
        self._pending = []
        for contact, slot, started, group in pending:
            if resolve_player(contact.player, rows) != slot:
                self._evaluation_skipped(contact, slot, generation, "identity_changed", group)
                continue
            age = time.monotonic() - started
            if age > 10:
                shared_diagnostics().record("native_contact_evaluated", player=contact.player,
                    et=contact.et, slot=slot, generation=generation, status="expired")
                self._evaluation_skipped(contact, slot, generation, "expired", group)
                continue
            if session.current_event_time < contact.et + 3.0:
                self._pending.append((contact, slot, started, group))
                continue
            result = self.evidence.assess(slot, contact.player, contact.et)
            from incidents.contact_evidence import assess_consequences
            # Reuse the same contact timestamp for the other named participant,
            # but only if both identities still resolve to the original pair.
            other_slot = resolve_player(contact.contact_with, rows)
            other_result = None
            if (group[0] == "pair" and other_slot is not None and other_slot != slot
                    and contact_group(contact, rows) == group):
                other_result = self.evidence.assess(other_slot, contact.contact_with, contact.et)
            other_consequence = assess_consequences(other_result) if other_result is not None else None
            if (assess_consequences(result) == "unknown" or other_consequence == "unknown") and age < 6:
                self._pending.append((contact, slot, started, group))
                continue
            consequence = assess_consequences(result)
            from incidents.native_promotion import preferred_contact_target
            preferred = preferred_contact_target([
                (slot, contact.player, result),
                (other_slot, contact.contact_with, other_result),
            ])
            shared_diagnostics().record("native_contact_evaluated", player=contact.player,
                contact_with=contact.contact_with, et=contact.et, slot=slot,
                generation=generation, physical_evidence=result,
                consequence=consequence, replay_enabled=False,
                other_slot=other_slot if other_result is not None else None,
                other_physical_evidence=other_result, other_consequence=other_consequence,
                preferred_target=preferred, selection_mode="shadow")
            if self.on_evaluation is not None and not self.stop_event.is_set():
                self.on_evaluation(contact, generation, group, consequence)
                if other_consequence is not None:
                    self.on_evaluation(contact, generation, group, other_consequence)
            if self.on_accident is not None and not self.stop_event.is_set() and self.live_allowed():
                from incidents.native_promotion import build_native_accident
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
