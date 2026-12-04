"""Historical editorial summaries, separate from adaptive session IDs."""
from collections import Counter
import json
from pathlib import Path
from analyze_adaptive_reports import number, integer, timestamp, HEADS, FINAL

FIELDS = ("observed_seconds", "close_battle_seconds", "close_battle_focused_seconds",
          "approaching_battle_seconds", "approaching_battle_focused_seconds")
COUNTS = ("focus_changes", "short_focus_changes", "camera_state_changes")


def validate(data):
    if type(data["schema_version"]) is not int or data["schema_version"] != 1 or data["mode"] not in HEADS:
        raise ValueError("Invalid editorial schema")
    if not isinstance(data["session_id"], str) or not data["session_id"]:
        raise ValueError("Invalid editorial ID")
    if timestamp(data["updated_utc"]) < timestamp(data["started_utc"]) or data["reason"] not in FINAL | {"checkpoint"}:
        raise ValueError("Invalid editorial metadata")
    m = data["metrics"]
    if not all(number(m[k]) for k in FIELDS) or not all(integer(m[k]) for k in COUNTS):
        raise ValueError("Invalid editorial counters")
    if m["short_focus_changes"] > m["focus_changes"]:
        raise ValueError("Invalid short focus count")
    for kind in ("close_battle", "approaching_battle"):
        if not m[kind+"_focused_seconds"] <= m[kind+"_seconds"] <= m["observed_seconds"]:
            raise ValueError("Invalid battle duration")
    mean = m["mean_completed_focus_seconds"]
    if (m["focus_changes"] and not number(mean, m["observed_seconds"])
            or not m["focus_changes"] and mean is not None):
        raise ValueError("Invalid mean focus")
    for k in ("class_seconds", "class_available_seconds"):
        if not isinstance(m[k], dict) or not all(number(v, m["observed_seconds"]) for v in m[k].values()):
            raise ValueError("Invalid class durations")
    if abs(sum(m["class_seconds"].values()) - m["observed_seconds"]) > 1e-6 * max(1, m["observed_seconds"]):
        raise ValueError("Invalid focus total")
    for category, seconds in m["class_seconds"].items():
        if seconds > m["class_available_seconds"].get(category, 0) + 1e-6:
            raise ValueError("Invalid category availability")
    return data


def load_editorial(directory):
    selected, rejected = {}, []
    duplicates = 0
    for path in sorted(Path(directory).glob("editorial_*.json")):
        try:
            if path.stat().st_size > 1024*1024:
                raise ValueError("Report exceeds 1 MiB")
            row = validate(json.loads(path.read_text(encoding="utf-8")))
            key = (row["mode"], row["session_id"])
            rank = (timestamp(row["updated_utc"]), row["reason"] in FINAL, path.name)
            if key in selected:
                duplicates += 1
            if key not in selected or rank > selected[key][0]:
                selected[key] = (rank, row)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            rejected.append({"file": path.name, "reason": str(exc)})
    return [v[1] for v in selected.values()], rejected, duplicates


def ratio(a, b):
    return a / b if b else None


def summarize_editorial(rows, include_partial=False):
    result = {}
    for mode in HEADS:
        all_rows = [r for r in rows if r["mode"] == mode]
        metrics = [r["metrics"] for r in all_rows if include_partial or r["reason"] in FINAL]
        sums = {k: sum(m[k] for m in metrics) for k in FIELDS + COUNTS}
        focus, available = Counter(), Counter()
        for m in metrics:
            focus.update(m["class_seconds"])
            available.update(m["class_available_seconds"])
        n = sums["focus_changes"]
        result[mode] = {"reported_sessions": len(all_rows), "included_sessions": len(metrics), **sums,
                        "mean_completed_focus_seconds": ratio(sum((m["mean_completed_focus_seconds"] or 0)*m["focus_changes"] for m in metrics), n),
                        "short_focus_fraction": ratio(sums["short_focus_changes"], n),
                        "class_coverage": {k: {"focused_seconds": focus[k], "available_seconds": available[k],
                                                "share_of_observed_time": ratio(focus[k], sums["observed_seconds"])}
                                           for k in sorted(available)},
                        "close_battle_coverage": ratio(sums["close_battle_focused_seconds"], sums["close_battle_seconds"]),
                        "approaching_battle_coverage": ratio(sums["approaching_battle_focused_seconds"], sums["approaching_battle_seconds"])}
    return result
