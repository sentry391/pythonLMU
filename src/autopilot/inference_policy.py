"""Conservative, vendor-neutral inference evaluation (no live actuation)."""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class InferenceMeasurement:
    device: str
    median_ms: float
    p95_ms: float
    parity_ok: bool
    accelerated_nodes: int = 0


def recommend(cpu, candidates, minimum_gain=0.20):
    """Return a measured candidate, never merely a registered GPU provider.

    This is an offline recommendation, not permission to control LMU.
    """
    def valid(m):
        return (m.parity_ok and math.isfinite(m.median_ms)
                and math.isfinite(m.p95_ms) and 0 < m.median_ms <= m.p95_ms)
    if not valid(cpu) or not 0 <= minimum_gain < 1:
        return "cpu"
    eligible = [m for m in candidates if valid(m)
                and m.accelerated_nodes > 0
                and m.p95_ms < cpu.p95_ms
                and m.p95_ms <= cpu.p95_ms * (1 - minimum_gain)
                and m.median_ms < cpu.median_ms]
    return min(eligible, key=lambda m: (m.p95_ms, m.median_ms, m.device)).device if eligible else "cpu"
