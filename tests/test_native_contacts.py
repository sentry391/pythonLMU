from types import SimpleNamespace
from incidents.native_contacts import NativeContactTracker, parse_contacts, resolve_player

def row(t, player="Francesco Salvini"):
    return {"contactWith": "Immovable", "et": t, "player": player}

def test_baseline_and_repeated_poll():
    tracker = NativeContactTracker()
    assert tracker.ingest([row(6104.08)], "race") == []
    data = [row(6104.08), row(6107.61), row(6109.1900000000005)]
    result = tracker.ingest(data, "race")
    assert len(result) == 2
    assert [continued for _, continued in result] == [False, True]
    assert tracker.ingest(data, "race") == []

def test_other_driver_not_grouped_by_time_alone():
    tracker = NativeContactTracker()
    tracker.ingest([], "race")
    result = tracker.ingest([row(6150.31, "Aron Papito"), row(6150.93, "Damian Krueger"),
                             row(6151.03, "Damian Krueger")], "race")
    assert [continued for _, continued in result] == [False, False, True]

def test_failure_does_not_reset_baseline_and_session_change_does():
    tracker = NativeContactTracker()
    tracker.ingest([row(1)], "race")
    assert tracker.ingest(None, "race") == []
    assert len(tracker.ingest([row(1), row(2)], "race")) == 1
    assert tracker.ingest([row(2)], "next") == []

def test_malformed_snapshot_rejected():
    assert parse_contacts([row(float("nan"))]) is None
    assert parse_contacts([row(True)]) is None
    assert parse_contacts({}) is None

def test_ambiguous_names_not_resolved():
    a = SimpleNamespace(driver_name="Damian Krueger", slot_id=2)
    b = SimpleNamespace(driver_name="Damian Krueger", slot_id=3)
    assert resolve_player("Damian Krueger", [a]) == 2
    assert resolve_player("Damian Krueger", [a,b]) is None
