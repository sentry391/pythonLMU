import ctypes

from sharedmemory.lmu_sdk import (
    TelemVect3, TelemWheelV01, TelemInfoV01,
    VehicleScoringInfoV01, ScoringInfoV01, ApplicationStateV01,
    SharedMemoryGeneric, SharedMemoryPathData,
)


def test_sdk_structure_sizes():
    for struct, expected in (
        (TelemVect3, 24), (TelemWheelV01, 260),
        (TelemInfoV01, 1888), (VehicleScoringInfoV01, 584),
        (ScoringInfoV01, 548), (ApplicationStateV01, 260),
        (SharedMemoryGeneric, 332), (SharedMemoryPathData, 1300),
    ):
        assert ctypes.sizeof(struct) == expected
        assert struct._pack_ == 4


def test_sdk_integer_widths():
    assert TelemInfoV01.mID.size == 4
    assert TelemInfoV01.mGear.size == 4
    assert ScoringInfoV01.mNumVehicles.size == 4
    assert ScoringInfoV01.mServerPublicIP.size == 4
    assert ApplicationStateV01.mWidth.size == 4
    assert SharedMemoryGeneric.events.size == 64
    telemetry = TelemInfoV01()
    telemetry.mGear = -1
    assert telemetry.mGear == -1
