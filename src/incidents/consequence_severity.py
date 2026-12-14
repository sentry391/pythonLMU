"""Provisional physical severity at detection time, never an active policy.

The raw SDK impact value and participant count cannot independently establish
severity. Missing or immature post-impact evidence must not imply no damage.
"""
import math
from incidents import config as C


def assess_physical_severity(*, new_dent=False, new_detached=False,
                             damage_delta=0.0, spin=False, off_track=False,
                             stopped=False, driver_available=True,
                             damage_observed=False):
    if not driver_available:
        return "UNKNOWN", ["driver_unavailable"]
    reasons = []
    strong_delta = (isinstance(damage_delta, (int, float))
                    and math.isfinite(damage_delta)
                    and damage_delta >= C.ACCIDENT_CORROBORATION_DAMAGE)
    if new_dent:
        reasons.append("new_dent")
    if new_detached:
        reasons.append("new_detached")
    if strong_delta:
        reasons.append("damage_delta")
    if spin:
        reasons.append("spin")
    if off_track:
        reasons.append("off_track")
    if stopped:
        reasons.append("stopped")
    if new_detached or (new_dent and (spin or stopped)):
        return "SEVERE", reasons
    if new_dent or spin or off_track or stopped or strong_delta:
        return "MODERATE", reasons
    # A single detection frame cannot exclude subsequent consequences.
    return "UNKNOWN", ["await_post_event_evidence"]
