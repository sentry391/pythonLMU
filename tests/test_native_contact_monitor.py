from types import SimpleNamespace
from unittest.mock import Mock, patch
from services.native_contact_monitor import NativeContactMonitor

def test_monitor_baselines_and_reports_new_contact_without_replay():
    client = Mock()
    race = Mock()
    session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=102.0)
    race.get_narrator_snapshot.return_value = (1, 0.1, session, [
        SimpleNamespace(driver_name="Driver", slot_id=7)])
    monitor = NativeContactMonitor(client, race, lambda: True)
    client.get_native_incidents.return_value = [
        {"player":"Driver", "contactWith":"Immovable", "et":90.0}]
    with patch("services.native_contact_monitor.shared_diagnostics") as diagnostics:
        monitor.poll()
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
    session = SimpleNamespace(session="RACE", track_name="Spa", current_event_time=100.0)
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
