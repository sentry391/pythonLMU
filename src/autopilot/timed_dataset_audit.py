"""Read-only quality audit for timed_v1 batches; no model training."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path


LABELS = ("personal_best", "first_time", "class_best")


def valid_number(x):
    return type(x) in (float, int) and math.isfinite(x)


def valid_row(row):
    if not isinstance(row, dict) or row.get("schema_version") != "timed_v1":
        return False
    if row.get("mode") not in ("practice", "qualifying"):
        return False
    if any(not isinstance(row.get(k), str) or not row[k].strip()
           for k in ("session_id", "car_id", "car_class", "track")):
        return False
    seq = row.get("sequence")
    if not isinstance(seq, list) or len(seq) != 30:
        return False
    times = []
    for frame in seq:
        if not isinstance(frame, dict) or not valid_number(frame.get("game_time")):
            return False
        vector = frame.get("feature_vector")
        if not isinstance(vector, list) or len(vector) != 38 or not all(map(valid_number, vector)):
            return False
        times.append(frame["game_time"])
    if not all(.95-1e-8 <= b-a <= 1.5+1e-8 for a,b in zip(times,times[1:])):
        return False
    if not 27 <= times[-1]-times[0] <= 35:
        return False
    outcome = row.get("outcome")
    if not isinstance(outcome, dict) or any(type(outcome.get(k)) is not bool for k in LABELS):
        return False
    h = outcome.get("horizon_seconds")
    if not valid_number(h) or not 10 <= h <= 12:
        return False
    if "grid_gain" in outcome and (row["mode"] != "qualifying" or type(outcome["grid_gain"]) is not int or outcome["grid_gain"] < 0):
        return False
    return True


def audit(root):
    root = Path(root)
    if not root.is_dir():
        raise ValueError("Dataset directory does not exist")
    counts = Counter()
    groups = defaultdict(Counter)
    sessions = defaultdict(set)
    seen = {}
    conflicted = set()
    file_errors = []
    for path in sorted(root.rglob("training_batch_*.json")):
        counts["files"] += 1
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(rows, list):
                raise ValueError("Expected batch list")
        except (OSError, ValueError, UnicodeError) as exc:
            file_errors.append({"file": str(path.relative_to(root)), "error": type(exc).__name__})
            continue
        for row in rows:
            counts["rows"] += 1
            if not valid_row(row):
                counts["invalid"] += 1
                continue
            identity = (row["mode"], row["session_id"], row["car_id"],
                        row["sequence"][-1]["game_time"])
            digest = hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            if identity in seen:
                if seen[identity][0] == digest:
                    counts["duplicates"] += 1
                else:
                    counts["conflicts"] += 1
                    conflicted.add(identity)
                continue
            seen[identity] = (digest, row["car_class"], row["outcome"])
    counts["conflicted_identities"] = len(conflicted)
    for identity, (_, car_class, outcome) in seen.items():
        if identity in conflicted:
            continue
        mode, session_id, _, _ = identity
        counts["valid_unique"] += 1
        sessions[mode].add(session_id)
        group = groups[(mode, car_class)]
        group["samples"] += 1
        for label in LABELS:
            group[label + ("_positive" if outcome[label] else "_negative")] += 1
        group["any_positive" if any(outcome[k] for k in LABELS) or outcome.get("grid_gain", 0) > 0 else "all_negative"] += 1
        if mode == "qualifying":
            gain = outcome.get("grid_gain")
            group["grid_gain_unknown" if gain is None else "grid_gain_positive" if gain > 0 else "grid_gain_negative"] += 1
    return {"schema": "pythonlmu.timed_dataset_audit.v1",
            "counts": dict(counts), "file_errors": file_errors,
            "sessions": {mode: len(ids) for mode, ids in sorted(sessions.items())},
            "groups": [{"mode": mode, "car_class": cls, **dict(group)}
                       for (mode, cls), group in sorted(groups.items())],
            "warnings": ["fewer_than_two_recorded_segments:" + mode
                         for mode, ids in sorted(sessions.items()) if len(ids) < 2],
            "note": "Recorded segment IDs do not prove independent real sessions. No training or split performed."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory")
    args = parser.parse_args()
    print(json.dumps(audit(args.directory), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
