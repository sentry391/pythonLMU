import json
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_adaptive_reports import load_reports, summarize


def report(sid, n=100, mse=0.1, baseline=0.2, reason="stopped", mode="race"):
    heads = ("position_change", "pitted") if mode == "race" else ("personal_best", "first_time", "class_best")
    return {"schema_version": 1, "started_utc": "2026-01-01T00:00:00+00:00",
            "updated_utc": "2026-01-01T00:01:00+00:00", "reason": reason,
            "metrics": {"mode": mode, "session_id": sid, "matured": n+100, "updates": 5,
                        "heads": {h: {"evaluated": n, "positive": None if h == "position_change" else n//2,
                                      "mse": mse, "baseline_mse": baseline} for h in heads}},
            "cpu": {"unit": "percent_of_one_logical_core", "mean": 20, "peak_window": 30, "measured_seconds": n}}


def save(directory, name, data):
    (directory / ("adaptive_" + name + ".json")).write_text(json.dumps(data), encoding="utf-8")


def test_weighted_errors_and_separate_modes():
    rows = [report("a", 100, .1, .2), report("b", 200, .3, .4), report("c", 100, .1, .2),
            report("d", mode="practice")]
    result = summarize(rows)
    h = result["race"]["heads"]["position_change"]
    assert h["evaluated"] == 400
    assert h["mse"] == pytest.approx(.2)
    assert h["baseline_mse"] == pytest.approx(.3)
    assert h["skill"] == pytest.approx(1/3)
    assert result["practice"]["included_sessions"] == 1
    assert result["practice"]["heads"]["personal_best"]["skill"] is None


def test_partial_reports_not_silently_counted():
    rows = [report("a"), report("b", reason="cpu_overload"), report("c", reason="checkpoint")]
    result = summarize(rows)["race"]
    assert result["included_sessions"] == 1
    assert result["reasons"]["cpu_overload"] == 1
    assert result["heads"]["pitted"]["skill"] is None
    assert summarize(rows, include_partial=True)["race"]["included_sessions"] == 3


def test_reject_corruption_and_deduplicate(tmp_path):
    old = report("a", reason="checkpoint")
    new = report("a", n=200)
    new["updated_utc"] = "2026-01-01T00:02:00+00:00"
    save(tmp_path, "old", old)
    save(tmp_path, "new", new)
    invalid = report("b")
    invalid["metrics"]["heads"]["pitted"]["mse"] = float("nan")
    save(tmp_path, "invalid", invalid)
    (tmp_path / "adaptive_broken.json").write_text("{")
    rows, rejected, duplicates = load_reports(tmp_path)
    assert len(rows) == 1
    assert rows[0]["metrics"]["heads"]["pitted"]["evaluated"] == 200
    assert duplicates == 1
    assert len(rejected) == 2


def test_perfect_reference_and_rare_events_do_not_claim_skill():
    rows = [report(str(i), baseline=0) for i in range(3)]
    for row in rows:
        row["metrics"]["heads"]["pitted"]["positive"] = 0
    heads = summarize(rows)["race"]["heads"]
    assert heads["position_change"]["skill"] is None
    assert not heads["pitted"]["sufficient_examples"]
    assert heads["pitted"]["skill"] is None


def test_empty_directory(tmp_path):
    rows, rejected, duplicates = load_reports(tmp_path)
    assert (rows, rejected, duplicates) == ([], [], 0)
    assert summarize(rows)["race"]["heads"]["pitted"]["mse"] is None
