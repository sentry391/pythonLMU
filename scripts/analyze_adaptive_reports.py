"""Offline comparison of anonymous adaptive session reports (stdlib only).

No model loading, camera commands, or writes to the source reports.
"""
import argparse
from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path

HEADS = {"practice": ("personal_best", "first_time", "class_best"),
         "qualifying": ("personal_best", "first_time", "class_best", "grid_gain"),
         "race": ("position_change", "pitted")}
FINAL = {"session_changed", "stopped"}
REASONS = FINAL | {"checkpoint", "cpu_overload", "worker_error"}


def number(value, upper=None):
    return (type(value) in (float, int) and 0 <= value <= (upper if upper is not None else 1e15)
            and math.isfinite(value))


def integer(value, upper=10**9):
    return type(value) is int and 0 <= value <= upper


def timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include timezone")
    return dt


def validate_report(data):
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError("Unsupported report schema")
    started = timestamp(data["started_utc"])
    updated = timestamp(data["updated_utc"])
    if updated < started or data["reason"] not in REASONS:
        raise ValueError("Invalid report metadata")
    m = data["metrics"]
    mode = m["mode"]
    if mode not in HEADS or not isinstance(m["session_id"], str) or not m["session_id"]:
        raise ValueError("Invalid session")
    if not integer(m["matured"]) or not integer(m["updates"]):
        raise ValueError("Invalid counters")
    if set(m["heads"]) != set(HEADS[mode]):
        raise ValueError("Unexpected prediction targets")
    for head, values in m["heads"].items():
        n = values["evaluated"]
        if not integer(n, m["matured"]):
            raise ValueError("Invalid evaluated count")
        positive = values["positive"]
        if (head == "position_change" and positive is not None
                or head != "position_change" and not integer(positive, n)):
            raise ValueError("Invalid positive count")
        for key in ("mse", "baseline_mse"):
            value = values[key]
            if (n == 0 and value is not None
                    or n > 0 and not number(value, 4 if head == "position_change" else 1)):
                raise ValueError("Invalid squared error")
    cpu = data["cpu"]
    if cpu["unit"] != "percent_of_one_logical_core" or not number(cpu["measured_seconds"]):
        raise ValueError("Invalid CPU metadata")
    if cpu["measured_seconds"]:
        if not number(cpu["mean"]) or not number(cpu["peak_window"]) or cpu["mean"] > cpu["peak_window"] + 1e-8:
            raise ValueError("Invalid CPU values")
    elif cpu["mean"] is not None or cpu["peak_window"] is not None:
        raise ValueError("Unexpected CPU values")
    return data


def load_reports(directory):
    directory = Path(directory)
    if not directory.is_dir():
        return [], [], 0
    selected = {}
    rejected = []
    duplicates = 0
    for path in sorted(directory.glob("adaptive_*.json")):
        try:
            if path.stat().st_size > 1024 * 1024:
                raise ValueError("Report exceeds 1 MiB")
            data = validate_report(json.loads(path.read_text(encoding="utf-8")))
            key = (data["metrics"]["mode"], data["metrics"]["session_id"])
            # One snapshot per reported session ID. Never add cumulative checkpoints.
            rank = (timestamp(data["updated_utc"]), data["reason"] in FINAL, path.name)
            if key in selected:
                duplicates += 1
            if key not in selected or rank > selected[key][0]:
                selected[key] = (rank, data)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            rejected.append({"file": path.name, "reason": str(exc)})
    return [v[1] for v in selected.values()], rejected, duplicates


def summarize_shadow(rows):
    keys = ("compared", "changed", "paired", "better", "worse", "tied", "pending", "expired")
    changed_keys = ("changed_paired", "changed_better", "changed_worse", "changed_tied")
    valid, changed = [], []
    for row in rows:
        v = row["metrics"].get("shadow_ranking")
        if not isinstance(v, dict) or not all(integer(v.get(k)) for k in keys):
            continue
        if not (v["better"] + v["worse"] + v["tied"] == v["paired"]
                and v["paired"] + v["pending"] + v["expired"] == v["compared"]
                and v["changed"] <= v["compared"]):
            continue
        valid.append(v)
        delta = v.get("changed_mean_delta")
        if (all(integer(v.get(k)) for k in changed_keys)
                and v["changed_better"] + v["changed_worse"] + v["changed_tied"] == v["changed_paired"]
                and v["changed_paired"] <= min(v["changed"], v["paired"])
                and ((v["changed_paired"] == 0 and delta is None)
                     or (v["changed_paired"] > 0 and type(delta) in (float, int) and -1 <= delta <= 1))):
            changed.append(v)
    sums = {k: sum(v[k] for v in valid) for k in keys}
    more = {k: sum(v[k] for v in changed) for k in changed_keys}
    n = more["changed_paired"]
    return {"reports_with_ranking": len(valid), "reports_with_changed_pairs": len(changed), **sums, **more,
            "changed_mean_delta": sum((v["changed_mean_delta"] or 0)*v["changed_paired"] for v in changed)/n if n else None}


def summarize(reports, include_partial=False):
    groups = {}
    for mode, heads in HEADS.items():
        all_rows = [r for r in reports if r["metrics"]["mode"] == mode]
        rows = [r for r in all_rows if include_partial or r["reason"] in FINAL]
        result = {"reported_sessions": len(all_rows), "included_sessions": len(rows),
                  "reasons": dict(Counter(r["reason"] for r in all_rows)),
                  "matured": sum(r["metrics"]["matured"] for r in rows),
                  "updates": sum(r["metrics"]["updates"] for r in rows), "heads": {}}
        measured = [r["cpu"] for r in rows if r["cpu"]["measured_seconds"] > 0]
        seconds = sum(r["measured_seconds"] for r in measured)
        result["cpu"] = {"unit": "percent_of_one_logical_core", "measured_seconds": seconds,
                         "mean": sum(r["mean"] * r["measured_seconds"] for r in measured) / seconds if seconds else None,
                         "peak_window": max((r["peak_window"] for r in measured), default=None)}
        for head in heads:
            values = [r["metrics"]["heads"][head] for r in rows]
            scored = [v for v in values if v["evaluated"]]
            n = sum(v["evaluated"] for v in scored)
            positives = None if head == "position_change" else sum(v["positive"] for v in scored)
            mse = sum(v["mse"] * v["evaluated"] for v in scored) / n if n else None
            baseline = sum(v["baseline_mse"] * v["evaluated"] for v in scored) / n if n else None
            sufficient = len(scored) >= 3 and n >= 100 and (positives is None or min(positives, n-positives) >= 10)
            skill = 1 - mse / baseline if sufficient and baseline > 1e-12 else None
            result["heads"][head] = {"evaluated": n, "positive": positives, "sessions_scored": len(scored),
                                     "sessions_better": sum(v["mse"] < v["baseline_mse"] for v in scored),
                                     "mse": mse, "baseline_mse": baseline, "skill": skill,
                                     "sufficient_examples": sufficient}
        result["shadow_ranking"] = summarize_shadow(rows)
        groups[mode] = result
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports-dir", type=Path, default=Path("reports/adaptive"))
    parser.add_argument("--editorial-dir", type=Path, default=Path("reports/editorial"))
    parser.add_argument("--include-partial", action="store_true", help="Include checkpoints, overload and worker errors")
    args = parser.parse_args()
    reports, rejected, duplicates = load_reports(args.reports_dir)
    from analyze_editorial_reports import load_editorial, summarize_editorial
    editorial, editorial_rejected, editorial_duplicates = load_editorial(args.editorial_dir)
    print(json.dumps({"schema_version": 1, "research_only": True, "include_partial": args.include_partial,
                      "valid_reported_sessions": len(reports), "duplicate_snapshots": duplicates,
                      "rejected": rejected, "modes": summarize(reports, args.include_partial),
                      "editorial": {"valid_reports": len(editorial), "rejected": editorial_rejected,
                                    "duplicate_snapshots": editorial_duplicates,
                                    "modes": summarize_editorial(editorial, args.include_partial)},
                      "note": "Separate mode-level summaries, not matched sessions or evidence of improved broadcast quality."},
                     ensure_ascii=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
