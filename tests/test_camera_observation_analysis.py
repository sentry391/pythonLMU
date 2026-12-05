import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from analyze_camera_observations import summarize


def test_observed_transitions_and_gaps(tmp_path):
    p = tmp_path / "camera_observed_test.jsonl"
    ctx = {"generation": 1, "live": True, "data_ready": True, "last_commanded_slot": 4}

    def row(seq, t, name, group="Trackside", before=ctx, after=ctx):
        return {"kind": "sample", "seq": seq, "elapsed_s": t, "camera_name": name,
                "camera_group": group, "context_before": before, "context_after": after}

    rows = [{"kind": "start"}, row(1, 0, "A"), row(2, 4, "A"),
            row(3, 8, "B"), {"kind": "sample", "seq": 4, "error": "timeout"},
            row(5, 24, "C"), row(6, 28, "C", "TracksideCycle"),
            row(7, 42, "D"), row(8, 46, "D", before=ctx, after={**ctx, "generation": 2}),
            {"kind": "stop"}]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    result = summarize(p)
    assert result["counts"]["valid_samples"] == 7
    assert result["counts"]["failed_samples"] == 1
    assert result["counts"]["observed_name_changes"] == 1
    assert result["counts"]["observed_group_changes"] == 1
    assert result["same_state_sample_span_seconds"] == {"Trackside": 4}
    assert result["counts"]["unstable_context_samples"] == 1


def test_corrupt_rows_interrupt_comparison(tmp_path):
    p = tmp_path / "camera_observed_test.jsonl"
    r = {"kind": "sample", "seq": 1, "elapsed_s": 0, "camera_name": "A", "camera_group": "Driving"}
    p.write_text(json.dumps(r) + "\n{\n" + json.dumps({**r, "seq": 2, "elapsed_s": 4, "camera_name": "B"}))
    result = summarize(p)
    assert result["counts"]["invalid_records"] == 1
    assert result["counts"].get("observed_name_changes", 0) == 0
