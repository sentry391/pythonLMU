"""Offline split planning; segments alone do not prove session independence."""
from collections import defaultdict
import hashlib
from autopilot.timed_dataset_audit import valid_row
from autopilot.timed_label_weights import training_weight_plan


def split_sessions(rows, verified_sessions, seed="pythonlmu-v1"):
    """Map recorded segment IDs to independently verified sporting session IDs.

    All segments of one sporting session stay together, across modes.
    Refuse missing mappings and datasets without both partitions per mode.
    """
    if not isinstance(seed, str):
        raise ValueError("Invalid seed")
    groups = defaultdict(list)
    seen = set()
    for row in rows:
        if not valid_row(row):
            raise ValueError("Invalid sample")
        key = (row["mode"], row["session_id"], row["car_id"],
               row["sequence"][-1]["game_time"])
        if key in seen:
            raise ValueError("Duplicate or conflicting sample")
        seen.add(key)
        group = verified_sessions.get(row["session_id"])
        if not isinstance(group, str) or not group.strip():
            raise ValueError("Missing verified sporting session mapping")
        groups[group].append(row)
    if len(groups) < 3:
        raise ValueError("At least three independent sessions required")
    ordered = sorted(groups, key=lambda g: (
        hashlib.sha256((seed + ":" + g).encode()).hexdigest(), g))
    n = max(1, round(len(ordered) * .2))
    held = set(ordered[:n])
    train = [row for g in ordered if g not in held for row in groups[g]]
    validation = [row for g in ordered if g in held for row in groups[g]]
    if {r["mode"] for r in train} != {r["mode"] for r in validation}:
        raise ValueError("A mode lacks independent training or validation sessions")
    return {"train": train, "validation": validation,
            "train_sessions": sorted(set(groups)-held),
            "validation_sessions": sorted(held),
            "training_weights": training_weight_plan(train)}
