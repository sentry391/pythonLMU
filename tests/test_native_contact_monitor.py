from types import SimpleNamespace
from unittest.mock import Mock, patch
from services.native_contact_monitor import NativeContactMonitor

def test_monitor_baselines_and_reports_new_contact_without_replay():
    client = Mock()
    race = Mock()
    session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=99.0)
    race.get_narrator_snapshot.return_value = (1, 0.1, session, [
        SimpleNamespace(driver_name="Driver", slot_id=7)])
    monitor = NativeContactMonitor(client, race, lambda: True)
    client.get_native_incidents.return_value = [
        {"player":"Driver", "contactWith":"Immovable", "et":90.0}]
    with patch("services.native_contact_monitor.shared_diagnostics") as diagnostics:
        monitor.poll()
        session.current_event_time=102.0
        client.get_native_incidents.return_value.append(
            {"player":"Driver", "contactWith":"Immovable", "et":101.0})
        monitor.poll()
        monitor.poll()
        calls = [c for c in diagnostics.return_value.record.call_args_list
                 if c.args == ("native_contact_observed",)]
        assert len(calls) == 1
        assert calls[0].kwargs["slot"] == 7
        assert calls[0].kwargs["time_delta"] == 1.0
        assert calls[0].kwargs["replay_enabled"] is False

def test_monitor_does_not_poll_during_replay():
    client = Mock()
    race = Mock()
    monitor = NativeContactMonitor(client, race, lambda: False)
    monitor.poll()
    client.get_native_incidents.assert_not_called()


def test_delayed_evaluation_waits_for_post_contact_window():
    client, race, evidence = Mock(), Mock(), Mock()
    session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=99.0)
    race.get_narrator_snapshot.return_value = (1, 0.1, session, [
        SimpleNamespace(driver_name="Driver", slot_id=7)])
    monitor = NativeContactMonitor(client, race, lambda: True, evidence=evidence)
    evidence.assess.return_value = {"status":"observed", "contact_et":100,
        "before_et":99.8, "after_et":102.8, "new_body_damage":True}
    client.get_native_incidents.return_value = []
    with patch("services.native_contact_monitor.shared_diagnostics") as diagnostics:
        monitor.poll()
        client.get_native_incidents.return_value = [
            {"player":"Driver","contactWith":"Immovable","et":100.0}]
        monitor.poll()
        session.current_event_time=102.0
        monitor.poll()
        assert not any(c.args == ("native_contact_evaluated",)
                       for c in diagnostics.return_value.record.call_args_list)
        session.current_event_time=103.0
        monitor.poll()
        monitor.poll()
        calls=[c for c in diagnostics.return_value.record.call_args_list
               if c.args == ("native_contact_evaluated",)]
        assert len(calls)==1
        assert calls[0].kwargs["consequence"]=="physical_damage"
        assert not calls[0].kwargs["replay_enabled"]


def test_pair_evaluates_both_participants_without_promoting_other():
    client, race, evidence, display, promote = Mock(), Mock(), Mock(), Mock(), Mock()
    session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=99.0)
    race.get_narrator_snapshot.return_value = (1, 0.1, session, [
        SimpleNamespace(driver_name="Driver", slot_id=7),
        SimpleNamespace(driver_name="Other", slot_id=8)])
    monitor = NativeContactMonitor(client, race, lambda: True, evidence=evidence,
                                   on_evaluation=display, on_accident=promote)
    evidence.assess.side_effect = lambda slot, name, et: {
        "status":"observed", "contact_et":et, "before_et":et-.2,
        "after_et":et+2.8, "new_body_damage":slot==8}
    client.get_native_incidents.return_value = []
    monitor.poll()
    client.get_native_incidents.return_value = [
        {"player":"Driver","contactWith":"Other","et":100.0}]
    monitor.poll()
    session.current_event_time=103.0
    with patch("services.native_contact_monitor.shared_diagnostics") as diagnostics:
        monitor.poll()
        records=[c for c in diagnostics.return_value.record.call_args_list
                 if c.args == ("native_contact_evaluated",)]
        assert len(records)==1
        assert records[0].kwargs["other_slot"]==8
        assert records[0].kwargs["other_consequence"]=="physical_damage"
    assert [c.args[-1] for c in display.call_args_list] == [
        "no_strong_evidence", "physical_damage"]
    promote.assert_not_called()


def test_old_contact_never_notifies_display():
    client, race, evidence, callbacks = Mock(), Mock(), Mock(), Mock()
    session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=99.0)
    race.get_narrator_snapshot.return_value = (1, 0.1, session, [
        SimpleNamespace(driver_name="Driver", slot_id=7)])
    monitor = NativeContactMonitor(client, race, lambda: True, evidence=evidence,
                                   on_contact=callbacks.contact, on_evaluation=callbacks.evaluation)
    client.get_native_incidents.return_value=[]
    monitor.poll()
    client.get_native_incidents.return_value=[
        {"player":"Driver","contactWith":"Immovable","et":80.0}]
    monitor.poll()
    assert callbacks.mock_calls == []
    evidence.assess.assert_not_called()


def test_reciprocal_pair_is_evaluated_once_and_unrelated_pair_kept():
    client, race, evidence, display = Mock(), Mock(), Mock(), Mock()
    session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=99.0)
    race.get_narrator_snapshot.return_value = (1, .1, session, [
        SimpleNamespace(driver_name=name, slot_id=slot) for slot,name in
        [(7,"A"),(8,"B"),(9,"C")]])
    monitor = NativeContactMonitor(client, race, lambda: True, evidence=evidence,
                                   on_contact=display)
    assert monitor.interval == 3.0
    client.get_native_incidents.return_value = []
    monitor.poll()
    session.current_event_time = 101.0
    client.get_native_incidents.return_value = [
        {"player":"A", "contactWith":"B", "et":100.0},
        {"player":"B", "contactWith":"A", "et":100.8},
        {"player":"A", "contactWith":"C", "et":100.9}]
    monitor.poll()
    assert display.call_count == 2
    assert len(monitor._pending) == 2
    evidence.assess.assert_not_called()


def test_delayed_history_and_replay_reconnect_are_baselined():
    client, race, display = Mock(), Mock(), Mock()
    session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=100)
    race.get_narrator_snapshot.return_value = (1,.1,session,[])
    monitor = NativeContactMonitor(client,race,lambda:True,on_contact=display)
    client.get_native_incidents.return_value=[]
    monitor.poll()
    session.current_event_time=102
    client.get_native_incidents.return_value=[{"player":"A","contactWith":"B","et":99}]
    monitor.poll()
    display.assert_not_called()
    monitor.live_allowed=lambda:False
    monitor.poll()
    monitor.live_allowed=lambda:True
    session.current_event_time=110
    client.get_native_incidents.return_value.append({"player":"A","contactWith":"B","et":109})
    monitor.poll()
    display.assert_not_called()
