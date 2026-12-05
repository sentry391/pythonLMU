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
