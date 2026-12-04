"""Fail-closed eligibility for a future supervised hybrid trial.

This is a diagnostic gate, not authority to actuate. Evidence is descriptive
and restricted to one live learner/session. No LMU or camera imports.
"""
import math

MAX_INFLUENCE = 0.20
MIN_EVALUATED = 200
MIN_CHANGED_PAIRS = 30
MIN_RESOLUTION = 0.80
MIN_SKILL = 0.05
MAX_CPU = 60.0
MAX_STATUS_AGE = 3.0
MIN_FOCUS_SECONDS = 10.0


def finite(v):
    return type(v) in (float, int) and math.isfinite(v)


def count(v):
    return type(v) is int and v >= 0


def assess(stats, mode, session_id, now):
    """Return descriptive evidence blockers; missing data never authorizes."""
    blockers = []
    if (stats.get("status") != "observing" or mode not in ("practice", "qualifying", "race")
            or not session_id or stats.get("mode") != mode or stats.get("session_id") != session_id):
        return ["session"]
    stamp = stats.get("published_monotonic")
    if not finite(stamp) or not finite(now) or not 0 <= now - stamp <= MAX_STATUS_AGE:
        blockers.append("stale")
    cpu = stats.get("cpu_percent_one_core")
    if not finite(cpu) or not 0 <= cpu < MAX_CPU:
        blockers.append("cpu")
    if type(stats.get("queue_dropped")) is not int or stats["queue_dropped"] != 0:
        blockers.append("queue")
    head = stats.get("heads", {}).get("position_change" if mode == "race" else "personal_best", {})
    n, skill = head.get("evaluated"), head.get("skill")
    if (not count(n) or n < MIN_EVALUATED or head.get("sufficient_examples") is not True
            or not finite(skill) or not MIN_SKILL <= skill <= 1):
        blockers.append("prediction")
    ranking = stats.get("shadow_ranking", {})
    changed, resolved, better, worse, tied = (ranking.get(k) for k in
        ("changed", "changed_paired", "changed_better", "changed_worse", "changed_tied"))
    delta = ranking.get("changed_mean_delta")
    if (not all(count(v) for v in (changed, resolved, better, worse, tied))
            or resolved < MIN_CHANGED_PAIRS or resolved > changed
            or better + worse + tied != resolved or resolved < MIN_RESOLUTION * changed
            or better <= worse or not finite(delta) or not 0 < delta <= 1):
        blockers.append("ranking")
    return blockers


def decision(stats, mode, session_id, now, *, opted_in=False, live=False,
             incident=False, pinned=False, protected=None, focus_seconds=None,
             competing_model=False):
    """Never grants control. Review-ready requires evidence AND live safeguards."""
    reasons = assess(stats, mode, session_id, now)
    if not opted_in:
        reasons.append("manual_review_disabled")
    if not live:
        reasons.append("not_live")
    if incident:
        reasons.append("incident")
    if pinned:
        reasons.append("pinned")
    if competing_model:
        reasons.append("competing_model")
    if not finite(protected) or protected != 0:
        reasons.append("protected_shot")
    if not finite(focus_seconds) or focus_seconds < MIN_FOCUS_SECONDS:
        reasons.append("minimum_focus")
    return {"state": "blocked" if reasons else "review_ready", "reasons": reasons,
            "max_influence": MAX_INFLUENCE, "actuation_enabled": False}
