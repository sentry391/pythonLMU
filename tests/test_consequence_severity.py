from incidents.consequence_severity import assess_physical_severity


def test_missing_consequences_are_not_confirmed_minor_damage():
    assert assess_physical_severity()[0] == "UNKNOWN"
    assert assess_physical_severity(driver_available=False)[0] == "UNKNOWN"


def test_new_damage_and_loss_of_control_are_separate_evidence():
    assert assess_physical_severity(new_dent=True)[0] == "MODERATE"
    assert assess_physical_severity(spin=True)[0] == "MODERATE"
    assert assess_physical_severity(new_dent=True, spin=True)[0] == "SEVERE"
    assert assess_physical_severity(new_detached=True)[0] == "SEVERE"


def test_stopped_or_off_track_does_not_establish_critical_accident():
    assert assess_physical_severity(stopped=True, off_track=True)[0] == "MODERATE"
    assert assess_physical_severity(damage_delta=float("nan"))[0] == "UNKNOWN"
