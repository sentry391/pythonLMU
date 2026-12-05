from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch
from services.lmu_client import LmuClient
from autopilot.driver_autopilot_learning import DriverAutopilotLearningMixin


def test_snapshot_creates_missing_directory(tmp_path):
    target = tmp_path / "nested" / "snapshots"
    snapshot = SimpleNamespace(timestamp=datetime(2026, 12, 4))
    with patch("autopilot.driver_autopilot_learning.TELEMETRY_EXPORT_DIR", str(target)):
        assert DriverAutopilotLearningMixin._save_telemetry_snapshot(None, snapshot)
    assert len(list(target.glob("*.pkl"))) == 1


def test_poll_warning_rate_limit_and_recovery():
    client = LmuClient()
    with patch("services.lmu_client.time.monotonic", side_effect=[1, 2, 12]), patch("services.lmu_client.logger") as log:
        client._warn_poll_failure("standings", "first")
        client._warn_poll_failure("standings", "second")
        client._warn_poll_failure("standings", "third")
        assert log.warning.call_count == 2
        assert "suppressed: 1" in log.warning.call_args.args[0]
        client._poll_recovered("standings")
        assert log.info.call_count == 1
        assert not client._poll_warnings


def test_camera_endpoint_separates_group_and_advance_from_driver():
    from unittest.mock import Mock
    client = LmuClient()
    client._session = Mock()
    client._session.put.return_value.status_code = 200
    assert client.focus_driver(17)
    assert client.select_camera_view(4, track_side_group=1, should_advance=True)
    assert client._session.put.call_args_list[0].args[0].endswith('/rest/watch/focus/17')
    assert client._session.put.call_args_list[1].args[0].endswith('/rest/watch/focus/4/1/true')
    assert client.change_camera(4, slot_id=1, cycle=False)
    assert client._session.put.call_args.args[0].endswith('/rest/watch/focus/4/1/false')
