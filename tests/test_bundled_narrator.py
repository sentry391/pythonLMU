"""Run the actual bundled narrator through the main program lifecycle."""
import json
import time
from urllib.request import build_opener, ProxyHandler
from services.embedded_narrator_service import EmbeddedNarratorService
from narrador_lmu import narrador


def test_bundled_narrator_serves_overlay_and_can_restart(monkeypatch, tmp_path):
    from incidents import diagnostics
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(diagnostics, "_default", None)
    monkeypatch.setattr(diagnostics, "program_log_directory", lambda: tmp_path / "program" / "logs")
    server = narrador.ThreadingHTTPServer
    monkeypatch.setattr(narrador, "ThreadingHTTPServer",
                        lambda addr, handler: server((addr[0], 0), handler))
    def no_network(*args, **kwargs):
        raise AssertionError("Integrated narrator must use the in-process provider")
    monkeypatch.setattr(narrador, "read_bridge", no_network)
    monkeypatch.setattr(narrador, "fetch", no_network)
    current = dict(schema="narrador.lmu.v1", instance="test", status="live",
                   generation=1, age_s=0, session=narrador.DEMO_SESSION,
                   standings=narrador.DEMO_CARS)
    service = EmbeddedNarratorService()
    opener = build_opener(ProxyHandler({}))
    def wait_state(url, expected):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            with opener.open(url + "/api/state", timeout=2) as response:
                data = json.load(response)
            if data["status"] == expected:
                return data
            time.sleep(.05)
        raise AssertionError("Narrator did not reach " + expected)
    try:
        assert service.start(lambda: dict(current), enabled=False) is False
        assert service.snapshot() == ("inactive", "")
        assert service.start(lambda: dict(current))
        service._worker.join(5)
        assert service.snapshot() == ("active", "")
        url = "http://127.0.0.1:" + str(service.runtime.server.server_port)
        with opener.open(url + "/overlay", timeout=2) as response:
            assert b"NarradorLMU" in response.read()
        live = wait_state(url, "live")
        assert live["source"] == "embedded"
        assert live["name"] == "María García"
        current.update(status="replay", replay=dict(kind="incident", driver_name="Driver",
                       severity="SEVERE", event_time=100, age_s=0))
        replay = wait_state(url, "replay")
        assert replay["replay_driver"] == "Driver"
        assert "ve" not in replay
        current["status"] = "live"
        assert wait_state(url, "live")["name"] == "María García"
        assert service.request_enabled(None, False)
        service._worker.join(5)
        assert service.snapshot() == ("inactive", "")
        path = service.diagnostics_path()
        rows = [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines()]
        assert {"narrator_story", "narrator_voice"} <= {row["action"] for row in rows}
        assert any(row.get("replay_driver") == "Driver" for row in rows)
        assert not list((tmp_path / "PythonLMU" / "logs").glob("narrator*"))
        assert service.request_enabled(lambda: dict(current), True)
        service._worker.join(5)
        assert service.snapshot() == ("active", "")
        assert service.diagnostics_path() == path
    finally:
        service.stop()


def test_default_start_reports_activation_error_without_raising(monkeypatch):
    service = EmbeddedNarratorService()
    def occupied(provider):
        raise OSError("address in use")
    monkeypatch.setattr(service, "_activate", occupied)
    try:
        assert service.start(lambda: {})
        service._worker.join(5)
        status, error = service.snapshot()
        assert status == "error"
        assert "address in use" in error
    finally:
        service.stop()
