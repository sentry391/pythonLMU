import json
from narrador_lmu.diagnostic_history import DiagnosticHistory
from narrador_lmu.narrador import NarratorDiagnostics


def test_history_rotates_and_retains_newest_files(tmp_path):
    history = DiagnosticHistory(tmp_path / "narrator.json", max_bytes=1, keep_files=2)
    for n in range(3):
        history.append(dict(unix_time=1700000000, value=n))
    files = sorted(tmp_path.glob("narrator_history_*.jsonl"))
    assert len(files) == 2
    assert [json.loads(p.read_text())["value"] for p in files] == [1, 2]


def test_snapshot_and_history_share_editorial_events(tmp_path):
    path = tmp_path / "narrator.json"
    diagnostics = NarratorDiagnostics(path)
    for n in range(405):
        diagnostics.observe(dict(status="live", story=str(n)), 1.0)
    diagnostics.observe(dict(status="live", story="404"), 1.0)
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    rows = [json.loads(line) for p in sorted(tmp_path.glob("narrator_history_*.jsonl"))
            for line in p.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 405
    assert snapshot["events"] == rows[-400:]
