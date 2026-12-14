"""Experimental editorial recommendations; never control live or replay.

Existing severity is not proof of physical consequences. Until verified
damage and sporting impact are available, even critical labels cannot
override a protected live shot in this proposed policy.
"""


def shadow_decision(severity, protection_seconds, estimated=False):
    if protection_seconds > 0:
        return "defer_protected_live"
    if severity in ("CRITICAL", "SEVERE") and not estimated:
        return "review_high_severity"
    if severity in ("MODERATE", "SEVERE", "CRITICAL"):
        return "reserve_for_quiet_period"
    return "low_editorial_value"
