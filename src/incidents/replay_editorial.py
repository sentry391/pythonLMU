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


def automatic_decision(severity, protection_seconds, activity, estimated=False):
    """Decide on an already classified accident, not on raw contact records.

    Protected shots always win. Moderate accidents wait for confirmed
    activity to subside; severe physical accidents may run in an unprotected
    shot. Unknown board activity falls back to existing shot protection
    rather than making an otherwise valid SHM replay impossible.
    """
    if severity == "LIGHT":
        return "discard_low_editorial_value"
    if protection_seconds > 0:
        return "defer_protected_live"
    high = severity in ("SEVERE", "CRITICAL") and not estimated
    if not high and activity == "active":
        return "defer_live_activity"
    return "eligible"
