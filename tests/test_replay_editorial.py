from incidents.replay_editorial import shadow_decision


def test_protected_live_is_not_overridden_by_unverified_critical_label():
    assert shadow_decision("CRITICAL", 8) == "defer_protected_live"
    assert shadow_decision("LIGHT", 1) == "defer_protected_live"


def test_unprotected_shot_does_not_prove_quiet_period():
    assert shadow_decision("MODERATE", 0) == "reserve_for_quiet_period"
    assert shadow_decision("CRITICAL", 0, True) == "reserve_for_quiet_period"
    assert shadow_decision("CRITICAL", 0) == "review_high_severity"
    assert shadow_decision("LIGHT", 0) == "low_editorial_value"
