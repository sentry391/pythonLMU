import importlib.util
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("capture_native_incidents",
    Path(__file__).resolve().parents[1] / "scripts" / "capture_native_incidents.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def test_discovery_uses_actual_schema_route_first():
    route = "/rest/watch/getIncidentsList/{value}"
    doc = {"paths": {route: {"get": {"parameters": [{"name": "value", "in": "path"}]}}}}
    with patch.object(probe, "get", return_value={"status": 200, "data": doc}) as get:
        attempts, routes = probe.discover(None)
    get.assert_called_once_with(None, "/swagger-schema.json")
    assert routes[0]["path"] == route
    assert routes[0]["parameters"][0]["name"] == "value"


def test_snapshot_only_reads_explicit_contact_routes():
    output = {}
    row = {"player": "A", "contactWith": "B", "et": 123}
    with patch.object(probe, "discover", return_value=({}, [])), patch.object(
            probe, "get", return_value={"status": 200, "data": [row], "bytes": 42, "latency_ms": 1}) as get:
        probe.capture_snapshot([7, 8], output)
    assert [c.args[1] for c in get.call_args_list] == [
        "/rest/watch/getIncidentsList/0", "/rest/watch/getIncidentsList/7",
        "/rest/watch/getIncidentsList/8"]
    assert output["rest"][0]["row_count"] == 1
    assert output["rest"][0]["players"] == ["A"]
