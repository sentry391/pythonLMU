"""Offline candidate training policy. Never changes live inference."""
import math


def label_weights(positive, negative, cap=10.0):
    """Return bounded positive/negative loss weights or None for absent classes.

    Counts must come exclusively from the training partition, after cleaning.
    Validation and test metrics must retain their natural class distribution.
    """
    if any(type(n) is not int or n < 0 for n in (positive, negative)):
        raise ValueError("Counts must be nonnegative integers")
    if type(cap) not in (int, float) or not math.isfinite(cap) or cap < 1:
        raise ValueError("Invalid weight cap")
    if not positive or not negative:
        return None
    ratio = negative / positive
    # Cap the ratio and normalize the average sample weight to one.
    ratio = min(cap, max(1 / cap, ratio))
    scale = (positive + negative) / (positive * ratio + negative)
    return {"positive": ratio * scale, "negative": scale}


def training_weight_plan(rows):
    """Compute one policy per mode/head from clean training rows only."""
    from .timed_dataset_audit import LABELS, valid_row
    counts = {}
    seen = set()
    for row in rows:
        if not valid_row(row):
            raise ValueError("Invalid training sample")
        mode = row["mode"]
        key = (mode, row["session_id"], row["car_id"], row["sequence"][-1]["game_time"])
        if key in seen:
            raise ValueError("Duplicate or conflicting training sample")
        seen.add(key)
        outcome = row["outcome"]
        labels = {label: outcome[label] for label in LABELS}
        if mode == "qualifying" and "grid_gain" in outcome:
            labels["grid_gain"] = outcome["grid_gain"] > 0
        for label, value in labels.items():
            pair = counts.setdefault(mode, {}).setdefault(label, [0, 0])
            pair[0 if value else 1] += 1
    return {mode: {label: {"positive": p, "negative": n,
                           "weights": label_weights(p, n)}
                   for label, (p, n) in heads.items()}
            for mode, heads in counts.items()}
