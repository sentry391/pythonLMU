from incidents.replay_timeline import ReplayTimeline


def test_replay_timeline_distinguishes_requested_and_measured_clock(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("incidents.replay_timeline.time.monotonic", lambda: clock[0])
    t = ReplayTimeline()
    t.begin(500)
    first_id = t.replay_id
    clock[0] = 102
    t.seek(494)
    clock[0] = 104
    t.start_playing()
    fields = t.fields()
    assert fields["requested_seek_et"] == 494
    assert fields["estimated_cursor_et"] == 496
    assert fields["estimated_offset_from_incident"] == -4
    assert fields["observed_cursor_et"] is None
    assert fields["seconds_since_selection"] == 4
    assert t.sample_due() and not t.sample_due()
    clock[0] = 105
    assert t.sample_due()
    t.begin(600)
    assert t.replay_id != first_id
    assert t.fields()["estimated_cursor_et"] is None
