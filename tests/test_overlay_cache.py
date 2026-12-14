from services.overlay_server_service import OverlayServerService


def test_cache_isolation_between_services():
    first = OverlayServerService()
    second = OverlayServerService()
    first._handler._set_cached("/api/session", b'{"lap":1}')
    second._handler._set_cached("/api/session", b'{"lap":2}')
    assert first._handler._get_cached("/api/session") == b'{"lap":1}'
    assert second._handler._get_cached("/api/session") == b'{"lap":2}'
    first.update_session({"lap": 3})
    assert first._handler._get_cached("/api/session") is None
    assert second._handler._get_cached("/api/session") == b'{"lap":2}'


def test_update_invalidates_only_changed_endpoint():
    service = OverlayServerService()
    service.update_session({"lap": 1})
    service._handler._set_cached("/api/session", b'{"lap":1}')
    service._handler._set_cached("/api/standings", b'{"cars":[]}')
    service.update_session({"lap": 1})
    assert service._handler._get_cached("/api/session") == b'{"lap":1}'
    service.update_session({"lap": 2})
    assert service._handler._get_cached("/api/session") is None
    assert service._handler._get_cached("/api/standings") == b'{"cars":[]}'


def test_mutated_source_does_not_change_published_snapshot():
    service = OverlayServerService()
    source = {"cars": [{"position": 1}]}
    service.update_standings(source)
    source["cars"][0]["position"] = 2
    assert service._standings_data["cars"][0]["position"] == 1
    service.update_standings(source)
    assert service._standings_data["cars"][0]["position"] == 2


def test_rate_limit_isolated_between_services():
    first = OverlayServerService()
    second = OverlayServerService()
    for _ in range(first._handler._rate_limit_per_second):
        assert not first._handler._is_rate_limited("127.0.0.1")
    assert first._handler._is_rate_limited("127.0.0.1")
    assert not second._handler._is_rate_limited("127.0.0.1")


def test_unchanged_overlay_does_not_copy_data_again():
    from unittest.mock import patch
    from copy import deepcopy
    service = OverlayServerService()
    for update, data in [
        (service.update_standings, [{"slot_id": 1}]),
        (service.update_session, {"elapsed": 10}),
        (service.update_focused_car, {"slot_id": 1}),
        (service.update_events, [{"description": "Accident"}]),
    ]:
        with patch("services.overlay_server_service.deepcopy", wraps=deepcopy) as copy_data:
            update(data)
            update(data)
            assert copy_data.call_count == 1
    service.update_events([])
    assert service._events_data == []
