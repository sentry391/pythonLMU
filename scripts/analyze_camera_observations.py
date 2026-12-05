"""Summarize camera observations without inferring actual video or causality."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path


def summarize(path):
    counts, groups, names = Counter(), Counter(), Counter()
    seconds = Counter()
    previous = None
    latencies = []
    with Path(path).open(encoding="utf-8") as source:
        for line in source:
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("not object")
                if row.get("kind") in ("start", "stop"):
                    previous = None
                    if row["kind"] == "stop":
                        counts["stop_records"] += 1
                    continue
                if row.get("kind") != "sample":
                    raise ValueError("unknown record")
                counts["samples"] += 1
                if "error" in row:
                    counts["failed_samples"] += 1
                    previous = None
                    continue
                name, group = row["camera_name"], row["camera_group"]
                if not all(isinstance(v, str) and v for v in (name, group)):
                    raise ValueError("invalid state")
                t, seq = row.get("elapsed_s"), row.get("seq")
                valid_time = type(t) in (int, float) and math.isfinite(t) and t >= 0
                valid_seq = type(seq) is int and seq > 0
                state = (name, group)
                counts["valid_samples"] += 1
                names[name] += 1
                groups[group] += 1
                latency = row.get("latency_ms")
                if type(latency) in (int, float) and math.isfinite(latency) and latency >= 0:
                    latencies.append(latency)
                before, after = row.get("context_before"), row.get("context_after")
                context = after if isinstance(after, dict) and before == after else None
                if context is None:
                    counts["unstable_context_samples"] += 1
                if not valid_time or not valid_seq:
                    previous = None
                    continue
                if previous is not None:
                    old_t, old_seq, old_state, old_context = previous
                    delta = t - old_t
                    if seq == old_seq + 1 and 0 < delta <= 8:
                        counts["comparable_sample_pairs"] += 1
                        counts["observed_name_changes"] += int(name != old_state[0])
                        counts["observed_group_changes"] += int(group != old_state[1])
                        if (state == old_state and context is not None
                                and context == old_context
                                and context.get("live") is True
                                and context.get("data_ready") is True):
                            seconds[group] += delta
                previous = (t, seq, state, context)
            except (ValueError, KeyError, TypeError, OverflowError):
                counts["invalid_records"] += 1
                previous = None
    return {"file": Path(path).name, "counts": dict(counts),
            "camera_name_samples": dict(names), "camera_group_samples": dict(groups),
            "same_state_sample_span_seconds": dict(seconds),
            "mean_latency_ms": sum(latencies) / len(latencies) if latencies else None,
            "note": "Sampled changes and spans only; not shot durations, video confirmation or command attribution."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path)
    args = parser.parse_args()
    paths = args.paths or sorted(Path("logs").glob("camera_observed_*.jsonl"))
    print(json.dumps([summarize(path) for path in paths], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
