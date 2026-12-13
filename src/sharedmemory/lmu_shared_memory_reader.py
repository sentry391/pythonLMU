"""LMU Shared Memory Reader - Based on official LMU Plugin SDK

Reads telemetry and scoring data from LMU shared memory.
Memory layout matches InternalsPlugin.hpp / SharedMemoryInterface.hpp from the
LMU SDK, using the exact ctypes structures in sharedmemory.lmu_sdk. All
offsets are computed from those structures (no hardcoded byte guesses), so a
reader is always consistent with the struct definitions.

Some LMU builds ship a ScoringInfoV01 that differs from the published SDK
header, shifting the vehicle scoring array and telemetry section by a few
bytes. ``_detect_layout`` auto-detects the real offsets from the live map and
``_copy_from_mapped`` normalises them into the SDK-layout local copy.

In addition to the legacy dataclass API (VehicleTelemetryData /
VehicleScoringData / ScoringInfo) this module builds incidents.models.GameState
with fully populated DriverInfo objects for the incident engine.
"""
import ctypes
import math
import time
import logging
import threading
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field

from sharedmemory.lmu_sdk import (
    SharedMemoryObjectOut,
    SharedMemoryScoringData,
    SharedMemoryTelemetryData,
    ScoringInfoV01,
    VehicleScoringInfoV01,
    TelemInfoV01,
    MAX_VEHICLES,
    SCORING_STREAM_SIZE,
    SME_ENTER,
    SME_EXIT,
    SME_SET_ENVIRONMENT,
    SME_UPDATE_SCORING,
    SME_UPDATE_TELEMETRY,
)
from incidents import config as C
from incidents.models import (
    Category,
    DriverInfo,
    DriverStatus,
    GameState,
    RacePhase,
    SurfaceType,
    Vector3,
    WheelTelemetry,
)

logger = logging.getLogger(__name__)

# Shared memory names from LMU SDK
LMU_SHARED_MEMORY_FILE = "LMU_Data"
LMU_SHARED_MEMORY_EVENT = "LMU_Data_Event"
LMU_SHARED_MEMORY_HOLD_EVENT = "LMU_Data_HoldEvent"
LMU_SHARED_MEMORY_DATA_EVENT = "LMU_Data_DataEvent"
LMU_SHARED_MEMORY_LOCK = "LMU_SharedMemoryLockData"
LMU_SHARED_MEMORY_LOCK_EVENT = "LMU_SharedMemoryLockEvent"

# Windows constants used by the SDK-style readers
FILE_MAP_ALL_ACCESS = 0x000F001F
FILE_MAP_READ = 0x0002 | 0x0004
SYNCHRONIZE = 0x00100000
PAGE_READWRITE = 0x04
PAGE_EXECUTE_READ = 0x20
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
WAIT_FAILED = 0xFFFFFFFF
INFINITE = 0xFFFFFFFF
INVALID_HANDLE_VALUE = -1
ERROR_ALREADY_EXISTS = 183
MAX_SPINS = 4000


def _configure_kernel32() -> ctypes.WinDLL:
    """Set return types and argtypes for all kernel32 handles we use.

    Without argtypes, ctypes truncates 64-bit HANDLE values to c_int, which
    corrupts mapping views and event handles. Must run once before use.
    """
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileMappingA.restype = ctypes.c_void_p
    k.CreateFileMappingA.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong,
        ctypes.c_ulong, ctypes.c_ulong, ctypes.c_char_p,
    ]
    k.MapViewOfFile.restype = ctypes.c_void_p
    k.MapViewOfFile.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
        ctypes.c_ulong, ctypes.c_size_t,
    ]
    k.CreateEventA.restype = ctypes.c_void_p
    k.CreateEventA.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_char_p,
    ]
    k.OpenFileMappingW.restype = ctypes.c_void_p
    k.OpenFileMappingW.argtypes = [
        ctypes.c_ulong, ctypes.c_int, ctypes.c_wchar_p,
    ]
    k.OpenEventW.restype = ctypes.c_void_p
    k.OpenEventW.argtypes = [
        ctypes.c_ulong, ctypes.c_int, ctypes.c_wchar_p,
    ]
    k.CloseHandle.restype = ctypes.c_int
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.UnmapViewOfFile.restype = ctypes.c_int
    k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    k.WaitForSingleObject.restype = ctypes.c_ulong
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    k.SetEvent.restype = ctypes.c_int
    k.SetEvent.argtypes = [ctypes.c_void_p]
    return k


KERNEL32 = _configure_kernel32()


def _install_interlocked() -> "tuple":
    """Provide the x64 Interlocked* primitives as executable machine-code stubs.

    On x64 Windows the Interlocked* functions are compiler intrinsics (C++
    inlines LOCK CMPXCHG / XADD) and are NOT exported by kernel32. We inject
    tiny functions into executable memory so ctypes can call them, which is
    what the C++ SharedMemoryLock relies on.
    """
    kernel32_local = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32_local.VirtualAlloc.restype = ctypes.c_void_p
    kernel32_local.VirtualAlloc.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.c_ulong,
    ]
    kernel32_local.VirtualFree.restype = ctypes.c_int
    kernel32_local.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong]
    kernel32_local.VirtualProtect.restype = ctypes.c_int
    kernel32_local.VirtualProtect.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.c_void_p,
    ]

    MEM_COMMIT = 0x1000
    MEM_RELEASE = 0x8000

    # x64 machine code using the Microsoft x64 calling convention passed
    # straight through ctypes (function pointer called via the c_void_p cast).
    stub_bytes = {
        # InterlockedCompareExchange(Dest=RCX, Exchange=RDX, Comparand=R8)
        #   mov eax, r8d ; lock cmpxchg [rcx], edx ; ret
        "compare_exchange": bytes([0x41, 0x8B, 0xC0, 0xF0, 0x0F, 0xB1, 0x11, 0xC3]),
        # InterlockedIncrement(Dest=RCX) -> new value
        #   mov eax, 1 ; lock xadd [rcx], eax ; inc eax ; ret
        "increment": bytes([0xB8, 0x01, 0x00, 0x00, 0x00,
                            0xF0, 0x0F, 0xC1, 0x01, 0xFF, 0xC0, 0xC3]),
        # InterlockedDecrement(Dest=RCX) -> new value
        #   mov eax, -1 ; lock xadd [rcx], eax ; dec eax ; ret
        "decrement": bytes([0xB8, 0xFF, 0xFF, 0xFF, 0xFF,
                            0xF0, 0x0F, 0xC1, 0x01, 0xFF, 0xC8, 0xC3]),
        # InterlockedExchange(Dest=RCX, Value=RDX) -> old value
        #   xchg [rcx], edx ; mov eax, edx ; ret
        "exchange": bytes([0x87, 0x11, 0x8B, 0xC2, 0xC3]),
    }

    handles = []
    addrs = {}
    try:
        for name, code in stub_bytes.items():
            total = len(code) + 8  # room for header + code
            page = kernel32_local.VirtualAlloc(None, total, MEM_COMMIT,
                                               PAGE_READWRITE)
            if not page:
                raise OSError(f"VirtualAlloc failed for {name}")
            handles.append(page)
            # Keep the entry point offset-aligned and copy the code there.
            entry = page + 8
            ctypes.memmove(entry, code, len(code))
            # W^X: drop write access after the stub bytes are written so the
            # executable region cannot be modified at runtime (C5).
            old_protect = ctypes.c_ulong(0)
            if not kernel32_local.VirtualProtect(page, total, PAGE_EXECUTE_READ,
                                                 ctypes.byref(old_protect)):
                raise OSError(f"VirtualProtect failed for {name}")
            addrs[name] = int(entry)
    except OSError:
        for page in handles:
            kernel32_local.VirtualFree(page, 0, MEM_RELEASE)
        raise
    return addrs


_INTERLOCKED = _install_interlocked()

_ICEX = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_long, ctypes.c_long)
_ICINC = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
_ICDEC = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
_ICXCHG = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_long)


def interlocked_compare_exchange(address: int, exchange: int, comparand: int) -> int:
    return _ICEX(_INTERLOCKED["compare_exchange"])(address, exchange, comparand)


def interlocked_increment(address: int) -> int:
    return _ICINC(_INTERLOCKED["increment"])(address)


def interlocked_decrement(address: int) -> int:
    return _ICDEC(_INTERLOCKED["decrement"])(address)


def interlocked_exchange(address: int, value: int) -> int:
    return _ICXCHG(_INTERLOCKED["exchange"])(address, value)


class SharedMemoryLock:
    """Python mirror of the C++ SharedMemoryLock (docs/SharedMemoryInterface.hpp).

    A named spinlock + event used by LMU to serialize writers and readers of the
    shared memory block. Lock() spins briefly, then registers as a waiter and
    blocks on the wait event; Unlock() clears the busy flag and wakes waiters.
    """

    class LockData(ctypes.Structure):
        _pack_ = 4
        _fields_ = [
            ("waiters", ctypes.c_long),
            ("busy", ctypes.c_long),
        ]

    def __init__(self):
        self._map_handle = None
        self._map_data = None
        self._event_handle = None
        self._initialized = False

    def init(self) -> bool:
        """Create/open the lock mapping + event. Returns True on success."""
        if self._initialized:
            return True
        try:
            kernel32 = KERNEL32
            size = ctypes.sizeof(self.LockData)
            self._map_handle = kernel32.CreateFileMappingA(
                ctypes.c_void_p(INVALID_HANDLE_VALUE), None,
                PAGE_READWRITE, 0, size, LMU_SHARED_MEMORY_LOCK.encode())
            if not self._map_handle:
                return False
            last_error = ctypes.get_last_error()
            self._map_data = kernel32.MapViewOfFile(
                self._map_handle, FILE_MAP_ALL_ACCESS, 0, 0, 0)
            if not self._map_data:
                kernel32.CloseHandle(self._map_handle)
                self._map_handle = None
                return False
            if last_error != ERROR_ALREADY_EXISTS:
                self._reset()

            self._event_handle = kernel32.CreateEventA(None, False, False,
                                                       LMU_SHARED_MEMORY_LOCK_EVENT.encode())
            if not self._event_handle:
                kernel32.UnmapViewOfFile(self._map_data)
                kernel32.CloseHandle(self._map_handle)
                self._map_data = None
                self._map_handle = None
                return False

            self._initialized = True
            return True
        except Exception:
            return False

    def _reset(self):
        data = self.LockData.from_address(self._map_data)
        data.waiters = 0
        data.busy = 0

    def _interlocked_compare_exchange(self, address: int, exchange: int, comparand: int) -> int:
        return interlocked_compare_exchange(address, exchange, comparand)

    def _interlocked_increment(self, address: int) -> int:
        return interlocked_increment(address)

    def _interlocked_decrement(self, address: int) -> int:
        return interlocked_decrement(address)

    def _interlocked_exchange(self, address: int, value: int) -> int:
        return interlocked_exchange(address, value)

    @property
    def _waiters_address(self) -> int:
        return self._map_data  # waiters is the 1st field of LockData

    @property
    def _busy_address(self) -> int:
        return self._map_data + 4  # busy is the 2nd field of LockData

    def lock(self, timeout_ms: int = INFINITE) -> bool:
        """Acquire the lock (mirrors C++ SharedMemoryLock::Lock)."""
        if not self._initialized:
            return False
        for _ in range(MAX_SPINS):
            if self._interlocked_compare_exchange(self._busy_address, 1, 0) == 0:
                return True

        self._interlocked_increment(self._waiters_address)
        # Bound the TOTAL wait, not just each WaitForSingleObject call: a
        # maxed/manually-reset event could otherwise keep returning
        # WAIT_OBJECT_0 forever and the loop would never time out (medium fix).
        deadline = None
        if timeout_ms != INFINITE:
            deadline = time.monotonic() + (timeout_ms / 1000.0)
        while True:
            if self._interlocked_compare_exchange(self._busy_address, 1, 0) == 0:
                self._interlocked_decrement(self._waiters_address)
                return True
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._interlocked_decrement(self._waiters_address)
                    return False
                wait_ms = max(1, int(remaining * 1000.0))
            else:
                wait_ms = timeout_ms
            result = KERNEL32.WaitForSingleObject(self._event_handle, wait_ms)
            if result == WAIT_FAILED or result == WAIT_TIMEOUT:
                self._interlocked_decrement(self._waiters_address)
                return False

    def unlock(self):
        """Release the lock (mirrors C++ SharedMemoryLock::Unlock)."""
        if not self._initialized:
            return
        self._interlocked_exchange(self._busy_address, 0)
        waiters = ctypes.c_long.from_address(self._waiters_address).value
        if waiters > 0:
            KERNEL32.SetEvent(self._event_handle)

    def close(self):
        if self._event_handle:
            KERNEL32.CloseHandle(self._event_handle)
            self._event_handle = None
        if self._map_data:
            KERNEL32.UnmapViewOfFile(self._map_data)
            self._map_data = None
        if self._map_handle:
            KERNEL32.CloseHandle(self._map_handle)
            self._map_handle = None
        self._initialized = False

# LMU mSurfaceType -> SurfaceType (0=dry,1=wet,2=grass,3=dirt,4=gravel,5=kerb,6=special)
_SURFACE_LOOKUP = {
    0: SurfaceType.DRY,
    1: SurfaceType.WET,
    2: SurfaceType.GRASS,
    3: SurfaceType.DIRT,
    4: SurfaceType.GRAVEL,
    5: SurfaceType.RUMBLE_STRIP,
    6: SurfaceType.SPECIAL,
}

# LMU mVehicleClass (uint8) -> Category
_CLASS_TO_CATEGORY = {
    0x00: Category.HYPERCAR,   # Hypercar
    0x02: Category.LMP2,       # LMP2_ELMS
    0x03: Category.LMP2,       # LMP2
    0x04: Category.LMP3,       # LMP3
    0x05: Category.LMGTE,      # GTE
    0x06: Category.LMGT3,      # GT3
    0x07: Category.IC,         # Innovative (SDK IP_VehicleClass)
    0x08: Category.UNKNOWN,    # PaceCar
}

# LMU mFinishStatus (0=none,1=finished,2=dnf,3=dq) -> DriverStatus
_FINISH_TO_STATUS = {
    0: DriverStatus.RUNNING,
    1: DriverStatus.RUNNING,
    2: DriverStatus.DNF,
    3: DriverStatus.DSQ,
}

# LMU mControl: -1=nobody, 0=player, 1=AI, 2=remote, 3=replay
_PIT_STATE_PITTING = {2, 3, 4}  # entering, stopped, exiting


@dataclass
class WheelInfo:
    """Full wheel telemetry mirroring TelemWheelV01."""
    suspension_deflection: float = 0.0
    ride_height: float = 0.0
    susp_force: float = 0.0
    brake_temp: float = 0.0
    brake_pressure: float = 0.0
    rotation: float = 0.0
    lateral_patch_vel: float = 0.0
    longitudinal_patch_vel: float = 0.0
    lateral_ground_vel: float = 0.0
    longitudinal_ground_vel: float = 0.0
    camber: float = 0.0
    lateral_force: float = 0.0
    longitudinal_force: float = 0.0
    tire_load: float = 0.0
    grip_fract: float = 0.0
    pressure: float = 0.0
    temperature: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    wear: float = 0.0
    terrain_name: str = ""
    surface_type: int = 0
    flat: bool = False
    detached: bool = False
    static_undeflected_radius: float = 0.0
    vertical_tire_deflection: float = 0.0
    wheel_y_location: float = 0.0
    toe: float = 0.0
    tire_carcass_temperature: float = 0.0
    tire_inner_layer_temperature: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    optimal_temp: float = 0.0
    compound_index: int = 0
    compound_type: int = 0


@dataclass
class VehicleTelemetryData:
    """Parsed telemetry data for a single vehicle."""
    slot_id: int = 0
    speed: float = 0.0  # km/h
    gx: float = 0.0  # m/s^2 local lateral (+x = left, rFactor convention)
    gy: float = 0.0  # m/s^2 local vertical (+y = up)
    gz: float = 0.0  # m/s^2 local longitudinal (+z = back)
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 0.0
    rpm: float = 0.0
    gear: int = 0
    throttle: float = 0.0
    brake: float = 0.0
    steering: float = 0.0
    fuel: float = 0.0
    fuel_capacity: float = 0.0
    battery: float = 0.0
    last_impact_time: float = 0.0
    last_impact_magnitude: float = 0.0
    last_impact_pos: Vector3 = field(default_factory=Vector3)
    lap_number: int = 0
    elapsed_time: float = 0.0
    delta_best: float = 0.0
    vehicle_class: int = 0
    vehicle_name: str = ""
    track_name: str = ""

    # Tire compounds (from telemetry)
    front_tire_compound: str = ""
    rear_tire_compound: str = ""

    # Local vectors / rotation (rFactor convention, docs/InternalsPlugin.hpp):
    # x=lateral (+left), y=vertical (+up), z=longitudinal (+back); rotations
    # x=pitch, y=yaw (+right), z=roll.
    local_vel_x: float = 0.0
    local_vel_y: float = 0.0
    local_vel_z: float = 0.0
    local_rot_z: float = 0.0  # roll rate, rad/s
    local_rot_accel_z: float = 0.0

    # Wheel data (index 0=FL, 1=FR, 2=RL, 3=RR)
    wheel_surface: List[int] = field(default_factory=lambda: [0] * 4)
    wheel_flat: List[bool] = field(default_factory=lambda: [False] * 4)
    wheel_detached: List[bool] = field(default_factory=lambda: [False] * 4)
    wheel_rotation: List[float] = field(default_factory=lambda: [0.0] * 4)
    wheel_brake_pressure: List[float] = field(default_factory=lambda: [0.0] * 4)
    wheel_long_patch_vel: List[float] = field(default_factory=lambda: [0.0] * 4)
    wheel_static_radius: List[float] = field(default_factory=lambda: [0.0] * 4)

    # Damage
    dent_severity: List[int] = field(default_factory=lambda: [0] * 8)
    has_detached_parts: bool = False

    # Flags
    speed_limiter_active: bool = False
    m_detached: bool = False
    under_yellow: bool = False
    in_garage_stall: bool = False
    pit_state: int = 0

    # Time / session
    delta_time: float = 0.0
    lap_start_et: float = 0.0

    # Orientation / rotation (full vectors and matrix)
    ori_xx: float = 0.0
    ori_xy: float = 0.0
    ori_xz: float = 0.0
    ori_yx: float = 0.0
    ori_yy: float = 0.0
    ori_yz: float = 0.0
    ori_zx: float = 0.0
    ori_zy: float = 0.0
    ori_zz: float = 0.0
    local_rot_x: float = 0.0
    local_rot_y: float = 0.0
    local_rot_accel_x: float = 0.0
    local_rot_accel_y: float = 0.0

    # Engine / coolant
    engine_water_temp: float = 0.0
    engine_oil_temp: float = 0.0
    clutch_rpm: float = 0.0
    engine_max_rpm: float = 0.0
    engine_torque: float = 0.0
    scheduled_stops: int = 0
    overheating: bool = False
    headlights: bool = False

    # Inputs (filtered + clutch)
    unfiltered_clutch: float = 0.0
    filtered_throttle: float = 0.0
    filtered_brake: float = 0.0
    filtered_steering: float = 0.0
    filtered_clutch: float = 0.0

    # Steering / suspension
    steering_shaft_torque: float = 0.0
    front_3rd_deflection: float = 0.0
    rear_3rd_deflection: float = 0.0

    # Aero
    front_wing_height: float = 0.0
    front_ride_height: float = 0.0
    rear_ride_height: float = 0.0
    drag: float = 0.0
    front_downforce: float = 0.0
    rear_downforce: float = 0.0

    # Sector / gears / compound indices
    current_sector: int = 0
    speed_limiter: int = 0
    max_gears: int = 0
    front_tire_compound_index: int = 0
    rear_tire_compound_index: int = 0

    # Flaps / starter
    front_flap_activated: int = 0
    rear_flap_activated: int = 0
    rear_flap_legal_status: int = 0
    ignition_starter: int = 0
    speed_limiter_available: int = 0
    anti_stall_activated: int = 0

    # Steering ranges / setup
    visual_steering_wheel_range: float = 0.0
    physical_steering_wheel_range: float = 0.0
    rear_brake_bias: float = 0.0
    turbo_boost_pressure: float = 0.0
    physics_to_graphics_offset: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])

    # Electric boost motor
    electric_boost_torque: float = 0.0
    electric_boost_rpm: float = 0.0
    electric_boost_temperature: float = 0.0
    electric_boost_water_temperature: float = 0.0
    electric_boost_state: int = 0

    # Validity / assists
    lap_invalidated: bool = False
    abs_active: bool = False
    tc_active: bool = False
    wiper_state: int = 0
    tc: int = 0
    tc_max: int = 0
    tc_slip: int = 0
    tc_slip_max: int = 0
    tc_cut: int = 0
    tc_cut_max: int = 0
    abs: int = 0
    abs_max: int = 0
    motor_map: int = 0
    motor_map_max: int = 0
    migration: int = 0
    migration_max: int = 0
    front_anti_sway: int = 0
    front_anti_sway_max: int = 0
    rear_anti_sway: int = 0
    rear_anti_sway_max: int = 0
    lift_and_coast_progress: int = 0
    track_limits_steps: int = 0

    # Energy (hybrid)
    regen: float = 0.0
    soc_percent: float = 0.0
    virtual_energy: float = 0.0

    # Gaps
    time_gap_car_ahead: float = 0.0
    time_gap_car_behind: float = 0.0
    time_gap_place_ahead: float = 0.0
    time_gap_place_behind: float = 0.0

    # Vehicle identity / class
    vehicle_model: str = ""
    vehicle_championship: int = 0

    # Full wheel blocks
    wheel_info: List[WheelInfo] = field(default_factory=lambda: [WheelInfo() for _ in range(4)])


@dataclass
class VehicleScoringData:
    """Parsed scoring data for a single vehicle."""
    slot_id: int = 0
    driver_name: str = ""
    vehicle_name: str = ""
    vehicle_class: str = ""
    position: int = 0
    laps_completed: int = 0
    sector: int = 0
    finish_status: int = 0
    lap_distance: float = 0.0
    path_lateral: float = 0.0
    track_edge: float = 0.0
    best_lap_time: float = 0.0
    last_lap_time: float = 0.0
    time_behind_next: float = 0.0
    time_behind_leader: float = 0.0
    laps_behind_next: int = 0
    laps_behind_leader: int = 0
    in_pits: bool = False
    pit_state: int = 0
    is_player: bool = False
    control: int = 0
    num_pitstops: int = 0
    num_penalties: int = 0
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 0.0
    speed: float = 0.0  # km/h (from local velocity)
    gx: float = 0.0  # m/s^2
    gy: float = 0.0  # m/s^2
    gz: float = 0.0  # m/s^2
    fuel_fraction: float = 0.0
    drs_state: bool = False
    headlights: bool = False
    lap_start_et: float = 0.0
    pit_group: str = ""
    under_yellow: bool = False
    in_garage_stall: bool = False
    is_pace_car: bool = False

    # Sector / lap timings
    best_sector1: float = 0.0
    best_sector2: float = 0.0
    last_sector1: float = 0.0
    last_sector2: float = 0.0
    cur_sector1: float = 0.0
    cur_sector2: float = 0.0
    best_lap_sector1: float = 0.0
    best_lap_sector2: float = 0.0

    # Qualification / timing
    qualification: int = 0
    time_into_lap: float = 0.0
    estimated_lap_time: float = 0.0

    # Scoring misc
    server_scored: bool = False
    individual_phase: int = 0
    flag: int = 0
    count_lap_flag: int = 0
    upgrade_pack: List[int] = field(default_factory=lambda: [0] * 16)
    pit_lap_dist: float = 0.0

    # Steam / vehicle identity
    steam_id: int = 0
    veh_filename: str = ""
    attack_mode: int = 0


@dataclass
class ScoringInfo:
    """Parsed scoring info."""
    track_name: str = ""
    session: int = 0
    current_et: float = 0.0
    end_et: float = 0.0
    max_laps: int = 0
    lap_distance: float = 0.0
    num_vehicles: int = 0
    game_phase: int = 0
    yellow_flag_state: int = 0
    sector_flag: List[int] = field(default_factory=list)
    start_light: int = 0
    num_red_lights: int = 0
    in_realtime: bool = False
    player_name: str = ""
    ambient_temp: float = 0.0
    track_temp: float = 0.0
    raining: float = 0.0
    dark_cloud: float = 0.0
    wind_x: float = 0.0
    wind_y: float = 0.0
    wind_z: float = 0.0
    min_path_wetness: float = 0.0
    max_path_wetness: float = 0.0
    avg_path_wetness: float = 0.0
    session_time_remaining: float = 0.0
    time_of_day: float = 0.0
    track_grip_level: int = 0
    cloud_coverage: int = 0

    # Player / server
    plr_file_name: str = ""
    game_mode: int = 0
    is_password_protected: bool = False
    server_port: int = 0
    server_public_ip: int = 0
    max_players: int = 0
    server_name: str = ""
    start_et: float = 0.0
    is_fixed_setup: bool = False
    track_limits_steps_per_penalty: int = 0
    track_limits_steps_per_point: int = 0


class LMUSharedMemoryReader:
    """
    Reader for LMU shared memory telemetry and scoring data.

    Uses the official LMU Plugin SDK memory layout. All byte offsets are
    derived from the ctypes structures in lmu_sdk (pack(4)), so no manual
    offset guessing is required. If the game updates its SDK, only lmu_sdk
    needs to change.
    """

    # Section offsets computed from the SDK structures.
    GENERIC_SECTION_SIZE = SharedMemoryObjectOut.generic.size
    PATH_SECTION_SIZE = SharedMemoryObjectOut.paths.size
    SCORING_SECTION_OFFSET = SharedMemoryObjectOut.scoring.offset
    TELEMETRY_SECTION_OFFSET = SharedMemoryObjectOut.telemetry.offset

    SCORING_INFO_SIZE = SharedMemoryScoringData.scoringInfo.size
    VEHICLE_SCORING_OFFSET = SharedMemoryScoringData.vehScoringInfo.offset
    VEHICLE_SCORING_SIZE = VehicleScoringInfoV01.sizeof() if hasattr(VehicleScoringInfoV01, "sizeof") else ctypes.sizeof(VehicleScoringInfoV01)
    SCORING_STREAM_SIZE = SCORING_STREAM_SIZE

    TELEMETRY_HEADER_SIZE = SharedMemoryTelemetryData.telemInfo.offset
    TELEMETRY_VEHICLE_OFFSET = SharedMemoryTelemetryData.telemInfo.offset
    TELEMETRY_VEHICLE_SIZE = ctypes.sizeof(TelemInfoV01)

    # Sanity bounds for data validation
    MAX_REASONABLE_SPEED_KPH = 450.0
    MAX_REASONABLE_G_FORCE = 20.0
    MAX_REASONABLE_RPM = 25000.0
    MAX_REASONABLE_FUEL_LITERS = 200.0
    MIN_REASONABLE_SLOT_ID = 0
    MAX_REASONABLE_POSITION = MAX_VEHICLES

    def __init__(self):
        self._map_handle = None
        self._map_data = None
        self._event_handle = None
        self._hold_event = None
        self._data_event = None
        self._awaiting_data = False
        self._connected = False
        self._last_update_time = 0.0
        self._has_copied = False

        # Local, consistent copy of the full SharedMemoryObjectOut (like the
        # C++ "copiedMem"). All reads happen here, never against the live map.
        self._data = SharedMemoryObjectOut()
        # SDK spinlock shared with LMU writers (docs/SharedMemoryInterface.hpp).
        self._sm_lock = SharedMemoryLock()
        # Guards the local copy against interleaved _copy/_read.
        self._data_lock = threading.Lock()

        # Cached data
        self._last_telemetry: Dict[int, VehicleTelemetryData] = {}
        self._last_scoring: Dict[int, VehicleScoringData] = {}
        self._last_scoring_info: Optional[ScoringInfo] = None
        self._player_slot_id: int = -1

        # Slot identity tracking (driver name per slot) to detect resets.
        self._slot_identity: Dict[int, str] = {}

        # Impact detection state
        self._last_speeds: Dict[int, float] = {}
        self._last_g_forces: Dict[int, float] = {}
        self._last_impact_times: Dict[int, float] = {}
        self._last_impact_magnitudes: Dict[int, float] = {}
        self._impact_cooldown: float = 2.0
        self._speed_drop_threshold: float = 60.0  # km/h - sudden stop
        self._g_force_threshold: float = 4.5  # G - physical limit of car

        # Guards shared impact state when the reader is used by multiple threads
        self._impact_lock = threading.Lock()

        # Layout detection state. The game has shipped updates where the C++
        # scoring struct grew (ScoringInfoV01 differs from the published SDK
        # header), shifting the vehicle scoring array and the telemetry section
        # relative to the offsets in lmu_sdk. We auto-detect the real offsets
        # from the live map on first read and adjust the copies accordingly.
        self._layout_detected: bool = False
        self._veh_scoring_delta: int = 0
        self._telemetry_section_offset: int = self.TELEMETRY_SECTION_OFFSET

    @property
    def is_connected(self) -> bool:
        return self._connected

    def _read_memory(self, offset: int, size: int) -> Optional[bytes]:
        """Read a chunk from the local copied object (C++ "copiedMem")."""
        if offset < 0 or size < 1:
            logger.warning(f"[SharedMemory] Invalid read parameters: offset={offset}, size={size}")
            return None
        if offset + size > ctypes.sizeof(self._data):
            logger.warning(f"[SharedMemory] Read out of bounds: offset={offset}, size={size}")
            return None
        try:
            buf = ctypes.create_string_buffer(size)
            ctypes.memmove(buf, ctypes.addressof(self._data) + offset, size)
            return bytes(buf.raw)
        except (ValueError, TypeError) as e:
            logger.warning(f"[SharedMemory] Read error at offset {offset}: {e}")
            return None

    def _read_struct(self, offset: int, struct_type: Any) -> Optional[Any]:
        """Read and parse a ctypes structure from shared memory."""
        raw = self._read_memory(offset, ctypes.sizeof(struct_type))
        if raw is None:
            return None
        try:
            return struct_type.from_buffer_copy(raw)
        except Exception as e:
            logger.debug(f"[SharedMemory] Struct parse error at {offset}: {e}")
            return None

    def _validate_telemetry_data(self, data: VehicleTelemetryData) -> bool:
        """Validate telemetry data sanity ranges. Returns False if data looks corrupted."""
        if data.slot_id < self.MIN_REASONABLE_SLOT_ID or data.slot_id >= MAX_VEHICLES:
            return False
        if data.speed < 0 or data.speed > self.MAX_REASONABLE_SPEED_KPH:
            return False
        if data.rpm < 0 or data.rpm > self.MAX_REASONABLE_RPM:
            return False
        if data.fuel < 0 or data.fuel > self.MAX_REASONABLE_FUEL_LITERS:
            return False
        if data.fuel_capacity < 0 or data.fuel_capacity > self.MAX_REASONABLE_FUEL_LITERS:
            return False
        if data.gear < -2 or data.gear > 16:
            return False
        return True

    def _validate_scoring_data(self, data: VehicleScoringData) -> bool:
        """Validate scoring data sanity ranges. Returns False if data looks corrupted."""
        if data.slot_id < self.MIN_REASONABLE_SLOT_ID or data.slot_id >= MAX_VEHICLES:
            return False
        if data.position < 0 or data.position > self.MAX_REASONABLE_POSITION:
            return False
        # Reject zero-filled "ghost" entries (nothing copied for this slot).
        if (data.driver_name == "" and data.position == 0 and data.laps_completed == 0
                and data.best_lap_time <= 0 and data.speed == 0 and data.num_pitstops == 0):
            return False
        if data.laps_completed < 0 or data.laps_completed > 9999:
            return False
        if data.best_lap_time < -1 or data.best_lap_time > 36000:
            return False
        if data.speed < 0 or data.speed > self.MAX_REASONABLE_SPEED_KPH:
            return False
        if data.num_pitstops < 0 or data.num_pitstops > 999:
            return False
        return True

    def connect(self) -> bool:
        """Connect to LMU shared memory. Idempotent: safe to call multiple times.

        Mirrors the C++ reference: OpenFileMapping + MapViewOfFile + OpenEvent,
        plus the shared lock. All reads are snapshots into self._data.
        """
        if self._connected:
            return True
        try:
            kernel32 = KERNEL32

            # Open the shared lock first (SDK lock used by the game writers).
            if not self._sm_lock.init():
                logger.warning("[SharedMemory] Failed to init SharedMemoryLock")

            # Open the shared memory file mapping
            self._map_handle = kernel32.OpenFileMappingW(
                FILE_MAP_READ,
                False,
                LMU_SHARED_MEMORY_FILE
            )

            if not self._map_handle:
                logger.debug(f"[SharedMemory] Failed to open {LMU_SHARED_MEMORY_FILE}")
                return False

            # Map the view
            self._map_data = kernel32.MapViewOfFile(
                self._map_handle,
                FILE_MAP_READ,
                0, 0, 0
            )

            if not self._map_data:
                logger.warning("[SharedMemory] Failed to map view of file")
                kernel32.CloseHandle(self._map_handle)
                self._map_handle = None
                return False

            # Prefer the SDK event pair; retain the older event as fallback.
            self._hold_event = kernel32.OpenEventW(SYNCHRONIZE, False, LMU_SHARED_MEMORY_HOLD_EVENT)
            self._data_event = kernel32.OpenEventW(SYNCHRONIZE, False, LMU_SHARED_MEMORY_DATA_EVENT)
            self._awaiting_data = False
            if not (self._hold_event and self._data_event):
                for handle in (self._hold_event, self._data_event):
                    if handle:
                        kernel32.CloseHandle(handle)
                self._hold_event = self._data_event = None
                self._event_handle = kernel32.OpenEventW(SYNCHRONIZE, False, LMU_SHARED_MEMORY_EVENT)

            self._connected = True
            self._has_copied = False
            logger.info(f"[SharedMemory] Connected to {LMU_SHARED_MEMORY_FILE}")
            return True

        except Exception as e:
            logger.warning(f"[SharedMemory] Connection failed: {e}")
            return False

    def disconnect(self):
        """Disconnect from shared memory."""
        try:
            # Unmap while holding the data lock so a concurrent copy/read from
            # another thread never touches freed memory (access violation).
            with self._data_lock:
                if self._map_data:
                    KERNEL32.UnmapViewOfFile(self._map_data)
                    self._map_data = None
                for handle in (self._hold_event, self._data_event):
                    if handle:
                        KERNEL32.CloseHandle(handle)
                self._hold_event = self._data_event = None
                self._awaiting_data = False
                if self._event_handle:
                    KERNEL32.CloseHandle(self._event_handle)
                    self._event_handle = None
                if self._map_handle:
                    KERNEL32.CloseHandle(self._map_handle)
                    self._map_handle = None
                self._sm_lock.close()
        except Exception as e:
            logger.debug(f"[SharedMemory] Disconnect error: {e}")

        self._connected = False
        self._has_copied = False
        # Replace (not mutate) the shared dicts so iterators of the old dicts
        # keep working; also clear baselines played against after a reconnect.
        with self._data_lock:
            self._last_telemetry = {}
            self._last_scoring = {}
            self._last_scoring_info = None
            self._player_slot_id = -1
            self._slot_identity.clear()
        with self._impact_lock:
            self._last_speeds.clear()
            self._last_g_forces.clear()
            self._last_impact_times.clear()
            self._last_impact_magnitudes.clear()

    # ------------------------------------------------------------------
    # C++-style snapshot: CopySharedMemoryObj
    # ------------------------------------------------------------------
    def copy_shared_memory_obj(self, timeout_ms: int = 0) -> bool:
        """Copy the mapped shared memory into self._data, section-aware.

        Mirrors CopySharedMemoryObj (docs/SharedMemoryInterface.hpp): only the
        sections whose update events are set are copied. The shared lock is held
        for the duration of the copy. The event (LMU_Data_Event) is optionally
        waited on first so the copy picks up a freshly written frame.
        """
        if not self._connected or not self._map_data:
            return False

        # A nonblocking poll may observe Hold before Data: retain that state.
        if self._hold_event and self._data_event:
            deadline = time.monotonic() + max(0, timeout_ms) / 1000
            if not self._awaiting_data:
                result = KERNEL32.WaitForSingleObject(self._hold_event, timeout_ms)
                if result == WAIT_TIMEOUT:
                    return self._has_copied
                if result != WAIT_OBJECT_0:
                    return False
                self._awaiting_data = True
            remaining = max(0, math.ceil((deadline - time.monotonic()) * 1000))
            result = KERNEL32.WaitForSingleObject(self._data_event, remaining)
            if result == WAIT_TIMEOUT:
                return self._has_copied
            self._awaiting_data = False
            if result != WAIT_OBJECT_0:
                return False
        elif self._event_handle:
            result = KERNEL32.WaitForSingleObject(self._event_handle, timeout_ms)
            if result not in (WAIT_OBJECT_0, WAIT_TIMEOUT):
                logger.debug(f"[SharedMemory] WaitForSingleObject failed: {result}")
                return False

        # The shared lock is best-effort: it exists for multi-reader sync and
        # may not be present in every LMU build. Without it we copy unlocked.
        # Bounded timeout: if LMU crashes while holding the lock we must NOT
        # block forever (the C++ loop escapes via the parent-process handle).
        locked = self._sm_lock.lock(1000)
        if self._hold_event and self._data_event and not locked:
            return self._has_copied
        try:
            self._copy_from_mapped()
            return True
        except Exception as e:
            logger.debug(f"[SharedMemory] CopySharedMemoryObj failed: {e}")
            return False
        finally:
            if locked:
                self._sm_lock.unlock()

    # ------------------------------------------------------------------
    # Layout detection — single-shot offset correction
    # ------------------------------------------------------------------

    def _detect_layout(self) -> None:
        """Probe the live map to find the real section offsets.

        When the game binary ships a struct that differs from the published SDK
        (e.g. ScoringInfoV01 grew by 4 bytes) the vehicle scoring array, the
        scoring stream and the telemetry section shift by the same delta. We
        test a handful of candidate deltas against plausibility checks and
        store the winner so that ``_copy_from_mapped`` copies from the right
        source addresses while normalising into the SDK-layout local copy.

        This method is a no-op when no live data is available yet (returns
        without setting ``_layout_detected`` so that detection is retried on
        the next successful copy).
        """
        if self._layout_detected or not self._map_data:
            return

        base = self._map_data
        CANDIDATE_DELTAS = (0, 4, 8)

        # ---- ScoringInfo sanity: is there a live session? ----
        try:
            info = ScoringInfoV01.from_address(base + self.SCORING_SECTION_OFFSET)
            num = int(info.mNumVehicles)
        except Exception:
            num = -1
        if not (0 <= num <= MAX_VEHICLES):
            return                         # no live data yet — retry later

        # ---- Best vehicle scoring offset ----
        veh_size = self.VEHICLE_SCORING_SIZE
        best_score, best_veh_off = -10, self.VEHICLE_SCORING_OFFSET
        for delta in CANDIDATE_DELTAS:
            cand = self.VEHICLE_SCORING_OFFSET + delta
            score = 0
            for i in range(min(num, 6)):
                try:
                    v = VehicleScoringInfoV01.from_address(
                        base + self.SCORING_SECTION_OFFSET + cand + i * veh_size)
                except Exception:
                    break
                mid = int(v.mID)
                raw_name = bytes(v.mDriverName[:64])
                printable = sum(1 for b in raw_name if 32 <= b < 127)
                if mid < 0 or mid > MAX_VEHICLES or printable < 3:
                    score -= 3
                else:
                    score += 2
            if score > best_score:
                best_score, best_veh_off = score, cand
        self._veh_scoring_delta = best_veh_off - self.VEHICLE_SCORING_OFFSET

        # ---- Best telemetry section offset ----
        best_score, best_tel_off = -1, self.TELEMETRY_SECTION_OFFSET
        for delta in CANDIDATE_DELTAS:
            cand = self.TELEMETRY_SECTION_OFFSET + delta
            try:
                hdr_raw = ctypes.string_at(base + cand, self.TELEMETRY_HEADER_SIZE)
            except Exception:
                continue
            active = hdr_raw[0]
            player_idx = hdr_raw[1]
            if not (0 < active <= MAX_VEHICLES) or player_idx >= MAX_VEHICLES:
                continue
            try:
                v = TelemInfoV01.from_address(
                    base + cand + self.TELEMETRY_HEADER_SIZE)
                v_mid = int(v.mID)
                v_et = float(v.mElapsedTime)
                v_gear = int(v.mGear)
            except Exception:
                continue
            score = 0
            if 0 <= v_mid <= MAX_VEHICLES:
                score += 2
            if 0.0 < v_et < 7200.0:
                score += 2
            if -2 <= v_gear <= 8:
                score += 1
            if sum(1 for b in bytes(v.mVehicleName[:64]) if 32 <= b < 127) >= 2:
                score += 1
            if score > best_score:
                best_score, best_tel_off = score, cand

        # Only latch once a telemetry candidate actually scored; otherwise the
        # unverified offset would be frozen forever, shifting every later copy.
        if best_score < 0:
            return

        self._telemetry_section_offset = best_tel_off
        self._layout_detected = True
        veh_delta = self._veh_scoring_delta
        tel_delta = self._telemetry_section_offset - self.TELEMETRY_SECTION_OFFSET
        logger.debug(
            "[SharedMemory] Layout detected: veh_delta=%+d, telemetry_delta=%+d",
            veh_delta, tel_delta,
        )

    # ------------------------------------------------------------------
    # Section copy — source addresses corrected for the real layout
    # ------------------------------------------------------------------

    def _copy_from_mapped(self):
        """Per-section memcpy mirroring C++ CopySharedMemoryObj.

        All copies normalise into the SDK-layout local ``self._data`` so the
        existing readers (``_read_telemetry_section``, ``_read_scoring_section``,
        ``_read_single_telemetry``, ...) keep working without changes.
        """
        src_base = self._map_data
        dst = self._data
        src_generic = SharedMemoryObjectOut.from_address(src_base).generic

        # generic is always copied.
        ctypes.memmove(ctypes.byref(dst.generic), ctypes.byref(src_generic),
                       ctypes.sizeof(dst.generic))

        # Lazy layout detection on first successful copy attempt (needs live data).
        if not self._layout_detected:
            self._detect_layout()

        # Current SDK stores event IDs in a queue; legacy builds used flags.
        events = tuple(src_generic.events)
        queued = bool(self._hold_event and self._data_event)
        def has_event(event):
            return event in events if queued else bool(events[event])

        # Initial native snapshot must populate both sections even if only
        # one update is present in the queue.
        initial = queued and not self._has_copied
        if initial or has_event(SME_UPDATE_SCORING):
            scoring_base_src = src_base + self.SCORING_SECTION_OFFSET

            # scoringInfo always sits at offset 0 within the scoring section,
            # so its source offset is reliable regardless of layout drift.
            ctypes.memmove(ctypes.byref(dst.scoring.scoringInfo),
                           scoring_base_src,
                           ctypes.sizeof(ScoringInfoV01))
            num = dst.scoring.scoringInfo.mNumVehicles
            # re-point the SDK pointer members into our local copy
            scoring_base = ctypes.addressof(dst.scoring)
            dst.scoring.scoringInfo.mVehicle = scoring_base + SharedMemoryScoringData.vehScoringInfo.offset
            dst.scoring.scoringInfo.mResultsStream = scoring_base + SharedMemoryScoringData.scoringStream.offset

            # vehScoringInfo: shifted by _veh_scoring_delta relative to the SDK.
            if 0 <= num <= MAX_VEHICLES:
                veh_src_off = (SharedMemoryScoringData.vehScoringInfo.offset
                               + self._veh_scoring_delta)
                ctypes.memmove(ctypes.byref(dst.scoring.vehScoringInfo),
                               scoring_base_src + veh_src_off,
                               num * ctypes.sizeof(VehicleScoringInfoV01))

            # scoringStreamSize: right after vehScoringInfo — read at the real
            # (corrected) offset, since it also drifts with the layout delta.
            stream_size_off = (SharedMemoryScoringData.scoringStreamSize.offset
                               + self._veh_scoring_delta)
            try:
                raw = ctypes.string_at(scoring_base_src + stream_size_off, 8)
                stream_size = int.from_bytes(raw, byteorder='little')
            except Exception:
                stream_size = 0

            # scoringStream (results stream) size-limited copy.
            if 0 < stream_size <= SCORING_STREAM_SIZE:
                stream_src_off = (SharedMemoryScoringData.scoringStream.offset
                                  + self._veh_scoring_delta)
                ctypes.memmove(
                    scoring_base + SharedMemoryScoringData.scoringStream.offset,
                    scoring_base_src + stream_src_off,
                    stream_size)
            dst.scoring.scoringStreamSize = stream_size

        # Telemetry section: only when the game signaled SME_UPDATE_TELEMETRY.
        if initial or has_event(SME_UPDATE_TELEMETRY):
            tel_src = src_base + self._telemetry_section_offset
            ctypes.memmove(ctypes.byref(dst.telemetry), tel_src,
                           ctypes.sizeof(SharedMemoryTelemetryData))

        # Paths section: only on enter/exit/environment events, like the C++.
        # NB: in SharedMemoryObjectOut, "paths" precedes "scoring", so its
        # offset is NOT affected by the layout delta (only scoring-internal
        # fields and everything after the scoring section drift).
        if (initial or has_event(SME_ENTER) or has_event(SME_EXIT)
                or has_event(SME_SET_ENVIRONMENT)):
            ctypes.memmove(ctypes.byref(dst.paths),
                           src_base + SharedMemoryObjectOut.paths.offset,
                           ctypes.sizeof(dst.paths))

        self._has_copied = True

    def _sync(self) -> bool:
        """Snapshot the latest frame (if any) into self._data.

        Non-blocking poll: WaitForSingleObject(0) on the SDK event; if the game
        has signaled a new frame it is copied, otherwise the previous snapshot
        in self._data is kept (C++ copiedMem persistence).
        """
        return self.copy_shared_memory_obj(0)

    def get_all_vehicle_telemetry(self) -> Dict[int, VehicleTelemetryData]:
        """Get telemetry data for all vehicles."""
        if not self._connected or not self._map_data:
            return {}

        try:
            with self._data_lock:
                self._sync()
                telemetry = self._read_telemetry_section(self.TELEMETRY_SECTION_OFFSET)
            self._last_telemetry = telemetry
            self._last_update_time = time.time()
            return telemetry

        except Exception as e:
            logger.warning(f"[SharedMemory] Telemetry read error: {e}")
            return {}

    def get_all_vehicle_scoring(self) -> Dict[int, VehicleScoringData]:
        """Get scoring data for all vehicles."""
        if not self._connected or not self._map_data:
            return {}

        try:
            with self._data_lock:
                self._sync()
                scoring, scoring_info = self._read_scoring_section(self.SCORING_SECTION_OFFSET)
            self._last_scoring = scoring
            self._last_scoring_info = scoring_info
            self._last_update_time = time.time()
            return scoring

        except Exception as e:
            logger.warning(f"[SharedMemory] Scoring read error: {e}")
            return {}

    def get_scoring_info(self) -> Optional[ScoringInfo]:
        """Get session scoring info."""
        return self._last_scoring_info

    def get_graphics_data(self) -> Optional[Dict[str, Any]]:
        """Get graphics data for backwards compatibility."""
        if not self._connected or not self._map_data:
            return None

        try:
            # GraphicsInfoV02 is after scoring and telemetry sections
            telemetry_size = self.TELEMETRY_HEADER_SIZE + (self.TELEMETRY_VEHICLE_SIZE * MAX_VEHICLES)
            graphics_offset = self.TELEMETRY_SECTION_OFFSET + telemetry_size

            self._read_memory(graphics_offset, 200)

            return {
                'gameState': self._last_scoring_info.game_phase if self._last_scoring_info else 0,
                'playerCarIndex': self._player_slot_id,
                'cameraState': 'OnTrack',
            }
        except Exception as e:
            logger.debug(f"[SharedMemory] Graphics read error: {e}")
            return None

    def get_realtime_data(self) -> Optional[Dict[str, Any]]:
        """Get realtime data for the player's car (backwards compatibility)."""
        # Snapshot the dict reference once: another thread may replace
        # `_last_telemetry` mid-method (telemetry loop vs UI).
        telemetry = self._last_telemetry
        if not telemetry:
            telemetry = self.get_all_vehicle_telemetry()

        if not telemetry:
            return None

        # Prefer the player's car; fall back to the first telemetry entry.
        slot_id = self._player_slot_id if self._player_slot_id in telemetry \
            else next(iter(telemetry))
        telem = telemetry[slot_id]

        return {
            'slot_id': slot_id,
            'speed': telem.speed,
            'gx': telem.gx,
            'gy': telem.gy,
            'gz': telem.gz,
            'rpm': telem.rpm,
            'throttle': telem.throttle,
            'brake': telem.brake,
            'gear': telem.gear,
            'fuel': telem.fuel,
            'battery': telem.battery,
            'front_tire_compound': telem.front_tire_compound,
            'rear_tire_compound': telem.rear_tire_compound,
        }

    # ------------------------------------------------------------------
    # SDK section readers
    # ------------------------------------------------------------------
    def _read_telemetry_section(self, offset: int) -> Dict[int, VehicleTelemetryData]:
        """Read telemetry data from shared memory using the SDK structures."""
        result = {}

        try:
            raw = self._read_memory(offset, self.TELEMETRY_HEADER_SIZE)
            if raw is None:
                return result
            active_vehicles = raw[0]
            self._player_slot_id = raw[1] if len(raw) > 1 else -1

            if active_vehicles == 0 or active_vehicles > MAX_VEHICLES:
                if active_vehicles > MAX_VEHICLES:
                    logger.warning(f"[SharedMemory] Corrupted active_vehicle count: {active_vehicles}")
                return result

            for i in range(active_vehicles):
                telem = self._read_single_telemetry(offset + self.TELEMETRY_HEADER_SIZE + i * self.TELEMETRY_VEHICLE_SIZE)
                if telem and self._validate_telemetry_data(telem):
                    result[telem.slot_id] = telem
                elif telem:
                    logger.debug(f"[SharedMemory] Telemetry validation failed for slot {telem.slot_id}")

        except Exception as e:
            logger.debug(f"[SharedMemory] Telemetry section error: {e}")

        return result

    def _read_single_telemetry(self, offset: int) -> Optional[VehicleTelemetryData]:
        """Read a single TelemInfoV01 structure."""
        sdk = self._read_struct(offset, TelemInfoV01)
        if sdk is None:
            return None

        data = VehicleTelemetryData()
        data.slot_id = sdk.mID
        data.delta_time = sdk.mDeltaTime
        data.elapsed_time = sdk.mElapsedTime
        data.lap_number = sdk.mLapNumber
        data.lap_start_et = sdk.mLapStartET
        data.pos_x, data.pos_y, data.pos_z = sdk.mPos.x, sdk.mPos.y, sdk.mPos.z
        vx, vy, vz = sdk.mLocalVel.x, sdk.mLocalVel.y, sdk.mLocalVel.z
        data.speed = math.sqrt(vx * vx + vy * vy + vz * vz) * 3.6
        # x = longitudinal, y = vertical, z = lateral (local coordinates)
        data.gx, data.gy, data.gz = sdk.mLocalAccel.x, sdk.mLocalAccel.y, sdk.mLocalAccel.z
        data.local_vel_x, data.local_vel_y, data.local_vel_z = vx, vy, vz
        data.ori_xx, data.ori_xy, data.ori_xz = sdk.mOri[0].x, sdk.mOri[0].y, sdk.mOri[0].z
        data.ori_yx, data.ori_yy, data.ori_yz = sdk.mOri[1].x, sdk.mOri[1].y, sdk.mOri[1].z
        data.ori_zx, data.ori_zy, data.ori_zz = sdk.mOri[2].x, sdk.mOri[2].y, sdk.mOri[2].z
        data.local_rot_x, data.local_rot_y, data.local_rot_z = sdk.mLocalRot.x, sdk.mLocalRot.y, sdk.mLocalRot.z
        data.local_rot_accel_x, data.local_rot_accel_y, data.local_rot_accel_z = (
            sdk.mLocalRotAccel.x, sdk.mLocalRotAccel.y, sdk.mLocalRotAccel.z)
        data.gear = sdk.mGear
        data.rpm = sdk.mEngineRPM
        data.engine_water_temp = sdk.mEngineWaterTemp
        data.engine_oil_temp = sdk.mEngineOilTemp
        data.clutch_rpm = sdk.mClutchRPM
        data.throttle = sdk.mUnfilteredThrottle
        data.brake = sdk.mUnfilteredBrake
        data.steering = sdk.mUnfilteredSteering
        data.unfiltered_clutch = sdk.mUnfilteredClutch
        data.filtered_throttle = sdk.mFilteredThrottle
        data.filtered_brake = sdk.mFilteredBrake
        data.filtered_steering = sdk.mFilteredSteering
        data.filtered_clutch = sdk.mFilteredClutch
        data.steering_shaft_torque = sdk.mSteeringShaftTorque
        data.front_3rd_deflection = sdk.mFront3rdDeflection
        data.rear_3rd_deflection = sdk.mRear3rdDeflection
        data.front_wing_height = sdk.mFrontWingHeight
        data.front_ride_height = sdk.mFrontRideHeight
        data.rear_ride_height = sdk.mRearRideHeight
        data.drag = sdk.mDrag
        data.front_downforce = sdk.mFrontDownforce
        data.rear_downforce = sdk.mRearDownforce
        data.fuel = sdk.mFuel
        data.fuel_capacity = sdk.mFuelCapacity
        data.engine_max_rpm = sdk.mEngineMaxRPM
        data.engine_torque = sdk.mEngineTorque
        data.scheduled_stops = sdk.mScheduledStops
        data.overheating = bool(sdk.mOverheating)
        data.headlights = bool(sdk.mHeadlights)
        data.last_impact_time = sdk.mLastImpactET
        data.last_impact_magnitude = sdk.mLastImpactMagnitude
        data.last_impact_pos = Vector3(sdk.mLastImpactPos.x,
                                       sdk.mLastImpactPos.y,
                                       sdk.mLastImpactPos.z)
        data.current_sector = sdk.mCurrentSector
        data.speed_limiter = sdk.mSpeedLimiter
        data.max_gears = sdk.mMaxGears
        data.front_tire_compound_index = sdk.mFrontTireCompoundIndex
        data.rear_tire_compound_index = sdk.mRearTireCompoundIndex
        data.front_flap_activated = sdk.mFrontFlapActivated
        data.rear_flap_activated = sdk.mRearFlapActivated
        data.rear_flap_legal_status = sdk.mRearFlapLegalStatus
        data.ignition_starter = sdk.mIgnitionStarter
        data.speed_limiter_available = sdk.mSpeedLimiterAvailable
        data.anti_stall_activated = sdk.mAntiStallActivated
        data.visual_steering_wheel_range = sdk.mVisualSteeringWheelRange
        data.rear_brake_bias = sdk.mRearBrakeBias
        data.turbo_boost_pressure = sdk.mTurboBoostPressure
        data.physics_to_graphics_offset = list(sdk.mPhysicsToGraphicsOffset)
        data.physical_steering_wheel_range = sdk.mPhysicalSteeringWheelRange
        data.delta_best = sdk.mDeltaBest
        data.battery = sdk.mBatteryChargeFraction
        data.electric_boost_torque = sdk.mElectricBoostMotorTorque
        data.electric_boost_rpm = sdk.mElectricBoostMotorRPM
        data.electric_boost_temperature = sdk.mElectricBoostMotorTemperature
        data.electric_boost_water_temperature = sdk.mElectricBoostWaterTemperature
        data.electric_boost_state = sdk.mElectricBoostMotorState
        data.lap_invalidated = bool(sdk.mLapInvalidated)
        data.abs_active = bool(sdk.mABSActive)
        data.tc_active = bool(sdk.mTCActive)
        data.wiper_state = sdk.mWiperState
        data.tc = sdk.mTC
        data.tc_max = sdk.mTCMax
        data.tc_slip = sdk.mTCSlip
        data.tc_slip_max = sdk.mTCSlipMax
        data.tc_cut = sdk.mTCCut
        data.tc_cut_max = sdk.mTCCutMax
        data.abs = sdk.mABS
        data.abs_max = sdk.mABSMax
        data.motor_map = sdk.mMotorMap
        data.motor_map_max = sdk.mMotorMapMax
        data.migration = sdk.mMigration
        data.migration_max = sdk.mMigrationMax
        data.front_anti_sway = sdk.mFrontAntiSway
        data.front_anti_sway_max = sdk.mFrontAntiSwayMax
        data.rear_anti_sway = sdk.mRearAntiSway
        data.rear_anti_sway_max = sdk.mRearAntiSwayMax
        data.lift_and_coast_progress = sdk.mLiftAndCoastProgress
        data.track_limits_steps = sdk.mTrackLimitsSteps
        data.regen = sdk.mRegen
        data.soc_percent = sdk.mSoC
        data.virtual_energy = sdk.mVirtualEnergy
        data.time_gap_car_ahead = sdk.mTimeGapCarAhead
        data.time_gap_car_behind = sdk.mTimeGapCarBehind
        data.time_gap_place_ahead = sdk.mTimeGapPlaceAhead
        data.time_gap_place_behind = sdk.mTimeGapPlaceBehind
        data.vehicle_class = sdk.mVehicleClass
        data.vehicle_model = sdk.mVehicleModel.split(b'\x00')[0].decode('utf-8', errors='ignore').strip()
        data.vehicle_championship = sdk.mVehicleChampionship
        data.vehicle_name = sdk.mVehicleName.split(b'\x00')[0].decode('utf-8', errors='ignore').strip()
        data.track_name = sdk.mTrackName.split(b'\x00')[0].decode('utf-8', errors='ignore').strip()
        data.front_tire_compound = sdk.mFrontTireCompoundName.split(b'\x00')[0].decode('utf-8', errors='ignore').strip()
        data.rear_tire_compound = sdk.mRearTireCompoundName.split(b'\x00')[0].decode('utf-8', errors='ignore').strip()

        data.wheel_info.clear()
        for i in range(4):
            w = sdk.mWheel[i]
            data.wheel_surface[i] = w.mSurfaceType
            data.wheel_flat[i] = w.mFlat
            data.wheel_detached[i] = w.mDetached
            data.wheel_rotation[i] = w.mRotation
            data.wheel_brake_pressure[i] = w.mBrakePressure
            data.wheel_long_patch_vel[i] = w.mLongitudinalPatchVel
            data.wheel_static_radius[i] = w.mStaticUndeflectedRadius / 100.0  # cm -> m

            winfo = WheelInfo()
            winfo.suspension_deflection = w.mSuspensionDeflection
            winfo.ride_height = w.mRideHeight
            winfo.susp_force = w.mSuspForce
            winfo.brake_temp = w.mBrakeTemp
            winfo.brake_pressure = w.mBrakePressure
            winfo.rotation = w.mRotation
            winfo.lateral_patch_vel = w.mLateralPatchVel
            winfo.longitudinal_patch_vel = w.mLongitudinalPatchVel
            winfo.lateral_ground_vel = w.mLateralGroundVel
            winfo.longitudinal_ground_vel = w.mLongitudinalGroundVel
            winfo.camber = w.mCamber
            winfo.lateral_force = w.mLateralForce
            winfo.longitudinal_force = w.mLongitudinalForce
            winfo.tire_load = w.mTireLoad
            winfo.grip_fract = w.mGripFract
            winfo.pressure = w.mPressure
            winfo.temperature = list(w.mTemperature)
            winfo.wear = w.mWear
            winfo.terrain_name = w.mTerrainName.split(b'\x00')[0].decode('utf-8', errors='ignore').strip()
            winfo.surface_type = w.mSurfaceType
            winfo.flat = w.mFlat
            winfo.detached = w.mDetached
            winfo.static_undeflected_radius = w.mStaticUndeflectedRadius
            winfo.vertical_tire_deflection = w.mVerticalTireDeflection
            winfo.wheel_y_location = w.mWheelYLocation
            winfo.toe = w.mToe
            winfo.tire_carcass_temperature = w.mTireCarcassTemperature
            winfo.tire_inner_layer_temperature = list(w.mTireInnerLayerTemperature)
            winfo.optimal_temp = w.mOptimalTemp
            winfo.compound_index = w.mCompoundIndex
            winfo.compound_type = w.mCompoundType
            data.wheel_info.append(winfo)

        data.dent_severity = list(sdk.mDentSeverity)
        data.has_detached_parts = sdk.mDetached
        data.m_detached = sdk.mDetached
        data.speed_limiter_active = sdk.mSpeedLimiterActive
        return data

    def _read_scoring_section(self, offset: int) -> tuple:
        """Read scoring data from shared memory using the SDK structures."""
        result = {}
        scoring_info = ScoringInfo()

        try:
            sdk_info = self._read_struct(offset, ScoringInfoV01)
            if sdk_info is None:
                return result, scoring_info

            scoring_info.track_name = sdk_info.mTrackName.split(b'\x00')[0].decode('utf-8', errors='ignore')
            scoring_info.session = sdk_info.mSession
            scoring_info.current_et = sdk_info.mCurrentET
            scoring_info.end_et = sdk_info.mEndET
            scoring_info.max_laps = sdk_info.mMaxLaps
            scoring_info.lap_distance = sdk_info.mLapDist
            scoring_info.num_vehicles = sdk_info.mNumVehicles
            scoring_info.game_phase = sdk_info.mGamePhase
            scoring_info.yellow_flag_state = sdk_info.mYellowFlagState
            scoring_info.sector_flag = list(sdk_info.mSectorFlag)
            scoring_info.start_light = sdk_info.mStartLight
            scoring_info.num_red_lights = sdk_info.mNumRedLights
            scoring_info.in_realtime = sdk_info.mInRealtime
            scoring_info.player_name = sdk_info.mPlayerName.split(b'\x00')[0].decode('utf-8', errors='ignore')
            scoring_info.ambient_temp = sdk_info.mAmbientTemp
            scoring_info.track_temp = sdk_info.mTrackTemp
            scoring_info.raining = sdk_info.mRaining
            scoring_info.dark_cloud = sdk_info.mDarkCloud
            scoring_info.wind_x, scoring_info.wind_y, scoring_info.wind_z = sdk_info.mWind.x, sdk_info.mWind.y, sdk_info.mWind.z
            scoring_info.min_path_wetness = sdk_info.mMinPathWetness
            scoring_info.max_path_wetness = sdk_info.mMaxPathWetness
            scoring_info.avg_path_wetness = sdk_info.mAvgPathWetness
            scoring_info.session_time_remaining = sdk_info.mSessionTimeRemaining
            scoring_info.time_of_day = sdk_info.mTimeOfDay
            scoring_info.track_grip_level = sdk_info.mTrackGripLevel
            scoring_info.cloud_coverage = sdk_info.mCloudCoverage
            scoring_info.plr_file_name = sdk_info.mPlrFileName.split(b'\x00')[0].decode('utf-8', errors='ignore')
            scoring_info.game_mode = sdk_info.mGameMode
            scoring_info.is_password_protected = bool(sdk_info.mIsPasswordProtected)
            scoring_info.server_port = sdk_info.mServerPort
            scoring_info.server_public_ip = sdk_info.mServerPublicIP
            scoring_info.max_players = sdk_info.mMaxPlayers
            scoring_info.server_name = sdk_info.mServerName.split(b'\x00')[0].decode('utf-8', errors='ignore')
            scoring_info.start_et = sdk_info.mStartET
            scoring_info.is_fixed_setup = bool(sdk_info.mIsFixedSetup)
            scoring_info.track_limits_steps_per_penalty = sdk_info.mTrackLimitsStepsPerPenalty
            scoring_info.track_limits_steps_per_point = sdk_info.mTrackLimitsStepsPerPoint

            if sdk_info.mNumVehicles < 0 or sdk_info.mNumVehicles > MAX_VEHICLES:
                logger.warning(f"[SharedMemory] Corrupted num_vehicles: {sdk_info.mNumVehicles}")
                return result, scoring_info

            for i in range(sdk_info.mNumVehicles):
                vehicle = self._read_single_vehicle_scoring(
                    offset + self.VEHICLE_SCORING_OFFSET + i * self.VEHICLE_SCORING_SIZE)
                if vehicle and self._validate_scoring_data(vehicle):
                    result[vehicle.slot_id] = vehicle
                elif vehicle:
                    logger.debug(f"[SharedMemory] Scoring validation failed for slot {vehicle.slot_id}")

        except Exception as e:
            logger.debug(f"[SharedMemory] Scoring section error: {e}")

        return result, scoring_info

    def _read_single_vehicle_scoring(self, offset: int) -> Optional[VehicleScoringData]:
        """Read a single VehicleScoringInfoV01 structure."""
        sdk = self._read_struct(offset, VehicleScoringInfoV01)
        if sdk is None:
            return None

        data = VehicleScoringData()
        data.slot_id = sdk.mID
        data.driver_name = sdk.mDriverName.split(b'\x00')[0].decode('utf-8', errors='ignore')
        data.vehicle_name = sdk.mVehicleName.split(b'\x00')[0].decode('utf-8', errors='ignore')
        data.vehicle_class = sdk.mVehicleClass.split(b'\x00')[0].decode('utf-8', errors='ignore')
        data.laps_completed = sdk.mTotalLaps
        data.sector = sdk.mSector
        data.finish_status = sdk.mFinishStatus
        data.lap_distance = sdk.mLapDist
        data.path_lateral = sdk.mPathLateral
        data.track_edge = sdk.mTrackEdge
        data.best_sector1 = sdk.mBestSector1
        data.best_sector2 = sdk.mBestSector2
        data.last_sector1 = sdk.mLastSector1
        data.last_sector2 = sdk.mLastSector2
        data.cur_sector1 = sdk.mCurSector1
        data.cur_sector2 = sdk.mCurSector2
        data.best_lap_sector1 = sdk.mBestLapSector1
        data.best_lap_sector2 = sdk.mBestLapSector2
        data.best_lap_time = sdk.mBestLapTime
        data.last_lap_time = sdk.mLastLapTime
        data.num_pitstops = sdk.mNumPitstops
        data.num_penalties = sdk.mNumPenalties
        data.qualification = sdk.mQualification
        data.time_into_lap = sdk.mTimeIntoLap
        data.estimated_lap_time = sdk.mEstimatedLapTime
        data.is_player = sdk.mIsPlayer
        data.control = sdk.mControl
        data.in_pits = sdk.mInPits
        data.position = sdk.mPlace
        data.server_scored = bool(sdk.mServerScored)
        data.individual_phase = sdk.mIndividualPhase
        data.time_behind_next = sdk.mTimeBehindNext
        data.laps_behind_next = sdk.mLapsBehindNext
        data.time_behind_leader = sdk.mTimeBehindLeader
        data.laps_behind_leader = sdk.mLapsBehindLeader
        data.pit_state = sdk.mPitState
        data.flag = sdk.mFlag
        data.count_lap_flag = sdk.mCountLapFlag
        data.headlights = sdk.mHeadlights > 0
        data.fuel_fraction = sdk.mFuelFraction / 255.0
        data.drs_state = sdk.mDRSState
        data.lap_start_et = sdk.mLapStartET
        data.pit_group = sdk.mPitGroup.split(b'\x00')[0].decode('utf-8', errors='ignore')
        data.under_yellow = sdk.mUnderYellow
        data.in_garage_stall = sdk.mInGarageStall
        data.upgrade_pack = list(sdk.mUpgradePack)
        data.pit_lap_dist = sdk.mPitLapDist
        data.steam_id = sdk.mSteamID
        data.veh_filename = sdk.mVehFilename.split(b'\x00')[0].decode('utf-8', errors='ignore')
        data.attack_mode = sdk.mAttackMode
        data.is_pace_car = sdk.mFlag == 5  # pace car flag value
        data.pos_x, data.pos_y, data.pos_z = sdk.mPos.x, sdk.mPos.y, sdk.mPos.z
        vx, vy, vz = sdk.mLocalVel.x, sdk.mLocalVel.y, sdk.mLocalVel.z
        data.speed = math.sqrt(vx * vx + vy * vy + vz * vz) * 3.6
        data.gx, data.gy, data.gz = sdk.mLocalAccel.x, sdk.mLocalAccel.y, sdk.mLocalAccel.z
        return data

    # ------------------------------------------------------------------
    # GameState builder for the incident engine
    # ------------------------------------------------------------------
    def get_game_state(self) -> Optional[GameState]:
        """Read both sections and build a GameState with full DriverInfo.

        Returns None when the game is not running / no data available.
        """
        if not self._connected or not self._map_data:
            return None

        try:
            with self._data_lock:
                if not self._sync() or not self._has_copied:
                    return None
                telemetry = self._read_telemetry_section(self.TELEMETRY_SECTION_OFFSET)
                scoring, scoring_info = self._read_scoring_section(self.SCORING_SECTION_OFFSET)
            self._last_telemetry = telemetry
            self._last_scoring = scoring
            self._last_scoring_info = scoring_info
            self._last_update_time = time.time()
            return self.build_game_state(scoring, scoring_info, telemetry)
        except Exception as e:
            logger.warning(f"[SharedMemory] Game state read error: {e}")
            return None

    def build_game_state(self, scoring: Dict[int, VehicleScoringData],
                         scoring_info: Optional[ScoringInfo],
                         telemetry: Dict[int, VehicleTelemetryData]) -> GameState:
        """Build a GameState from the parsed scoring/telemetry dictionaries."""
        state = GameState()

        if scoring_info is None:
            return state

        state.game_time = scoring_info.current_et
        state.session_time_remaining = scoring_info.session_time_remaining
        state.session_laps = scoring_info.max_laps
        state.game_phase = scoring_info.game_phase
        state.track_name = scoring_info.track_name
        state.session = str(scoring_info.session)
        state.ambient_temp = scoring_info.ambient_temp
        state.track_temp = scoring_info.track_temp
        state.is_raining = scoring_info.raining > 0.05
        state.is_yellow_flag = any(f == 1 for f in scoring_info.sector_flag) or \
            scoring_info.yellow_flag_state >= 1
        state.is_full_course_yellow = scoring_info.game_phase == 6
        state.is_safety_car = scoring_info.game_phase == 6
        state.weather = self._weather_name(scoring_info)
        state.race_phase = self._race_phase(scoring_info)

        drivers: List[DriverInfo] = []
        for slot_id, sc in scoring.items():
            tv = telemetry.get(slot_id)
            d = self._driver_from_scoring(sc, tv)
            if d is not None:
                drivers.append(d)

        # Class positions and slot resets
        resets = []
        for d in drivers:
            d.position_class = self._class_position(d, drivers)
            identity = self._slot_identity.get(d.id)
            if identity is not None and identity != d.name:
                resets.append(d.id)
            self._slot_identity[d.id] = d.name
        state.slot_resets = resets

        if state.game_time > 0.0:
            freshest_et = state.game_time - C.IMPACT_FRESH_SECONDS
            for d in drivers:
                d.has_impact = 0.0 < d.last_impact_et <= state.game_time + 0.1 and d.last_impact_et >= freshest_et

        state.drivers = drivers
        return state

    def _driver_from_scoring(self, sc: VehicleScoringData,
                             tv: Optional[VehicleTelemetryData]) -> Optional[DriverInfo]:
        d = DriverInfo()
        d.id = sc.slot_id
        d.name = sc.driver_name
        d.team = sc.pit_group
        d.car_class = sc.vehicle_class
        d.category = self._category(sc.vehicle_class, tv.vehicle_class if tv else None)
        d.position = sc.position
        d.last_lap_time = sc.last_lap_time
        d.best_lap_time = sc.best_lap_time
        d.speed = sc.speed if sc.speed > 0 else (tv.speed if tv else 0.0)
        d.gap_leader = sc.time_behind_leader
        d.gap_next = sc.time_behind_next
        d.laps_completed = sc.laps_completed
        d.status = self._status(sc)
        d.is_pitting = sc.in_pits or sc.pit_state in _PIT_STATE_PITTING
        d.sector = sc.sector
        d.lap_distance = sc.lap_distance
        d.pit_stops = sc.num_pitstops
        d.penalty_count = sc.num_penalties
        d.fuel_percent = sc.fuel_fraction
        d.time_into_lap = sc.time_into_lap
        d.estimated_lap_time = sc.estimated_lap_time
        d.flag = sc.flag
        d.count_lap_flag = sc.count_lap_flag
        d.world_pos = Vector3(sc.pos_x, sc.pos_y, sc.pos_z)
        d.control_type = sc.control
        d.pit_state = sc.pit_state
        d.is_favorite = sc.is_player
        d.under_yellow = sc.under_yellow
        d.in_garage_stall = sc.in_garage_stall
        d.is_pace_car = sc.is_pace_car

        if tv is not None:
            d.fuel_liters = tv.fuel
            d.fuel_capacity = tv.fuel_capacity
            d.scheduled_stops = tv.scheduled_stops
            d.track_limits_steps = tv.track_limits_steps
            d.lap_invalidated = tv.lap_invalidated
            d.front_tire_compound = tv.front_tire_compound
            d.rear_tire_compound = tv.rear_tire_compound
            d.battery_percent = tv.battery * 100.0
            d.battery_soc = tv.battery
            d.last_impact_magnitude = tv.last_impact_magnitude
            d.last_impact_et = tv.last_impact_time
            d.has_impact = tv.last_impact_time > 0
            d.rpm = tv.rpm
            d.gear = tv.gear
            d.brake_input = tv.brake
            d.throttle_input = tv.throttle
            d.steer_input = tv.steering
            d.lap_delta = tv.delta_best
            d.speed = tv.speed

            # Local vehicle coordinates (rFactor convention, see
            # docs/InternalsPlugin.hpp): +x = left (lateral), +y = up (vertical),
            # +z = back (longitudinal). Rotations: +x = pitch, +y = yaw, +z = roll.
            d.local_vel = Vector3(tv.local_vel_x, tv.local_vel_y, tv.local_vel_z)
            d.local_accel = Vector3(tv.gx, tv.gy, tv.gz)
            d.local_rot = Vector3(tv.local_rot_x, tv.local_rot_y, tv.local_rot_z)
            d.local_rot_accel = Vector3(tv.local_rot_accel_x, tv.local_rot_accel_y, tv.local_rot_accel_z)
            d.yaw_rate = tv.local_rot_y
            d.g_force_long = tv.gz / 9.81
            d.g_force_lat = tv.gx / 9.81

            # Heading (yaw) from the orientation matrix rows: forward = local -z,
            # whose world components are the negated row 2 of mOri.
            if tv.ori_zz != 0.0 or tv.ori_xz != 0.0:
                d.yaw = math.atan2(-tv.ori_xz, -tv.ori_zz)
            d.pitch = math.asin(max(-1.0, min(1.0, -tv.ori_yz)))
            d.roll = math.atan2(tv.ori_xy, tv.ori_yy)

            # Wheel surfaces & state
            for i in range(4):
                surf = _SURFACE_LOOKUP.get(tv.wheel_surface[i], SurfaceType.UNKNOWN)
                d.wheel_surface[i] = surf
                d.wheel_flat[i] = tv.wheel_flat[i]
                d.wheel_detached[i] = tv.wheel_detached[i]
                d.wheel_rotation[i] = tv.wheel_rotation[i]
                d.wheel_brake_pressure[i] = tv.wheel_brake_pressure[i]
                radius = tv.wheel_static_radius[i] or 0.32
                wheel_speed = tv.wheel_rotation[i] * radius * 3.6
                if i == 0:
                    d.wheel_speed_fl = wheel_speed
                elif i == 1:
                    d.wheel_speed_fr = wheel_speed
                elif i == 2:
                    d.wheel_speed_rl = wheel_speed
                else:
                    d.wheel_speed_rr = wheel_speed

            d.dent_severity = list(tv.dent_severity)
            d.has_detached_parts = tv.has_detached_parts
            d.last_impact_magnitude_official = tv.last_impact_magnitude
            d.last_impact_pos = tv.last_impact_pos
            # mDentSeverity is 0=none, 1=some, 2=more (not a 0-255 level), so
            # normalise to a 0..1 damage ratio.
            d.damage_max_impact = (max(tv.dent_severity) / 2.0) if tv.dent_severity else 0.0
            d.damage_accumulated_impact = (sum(tv.dent_severity) / (2.0 * 8.0)) if tv.dent_severity else 0.0
            d.speed_limiter_active = tv.speed_limiter_active
            d.is_control_underway = tv.speed > 5.0 and not d.is_pitting

        return d

    @staticmethod
    def _weather_name(info: ScoringInfo) -> str:
        if info.raining >= 1.0:
            return "Heavy Rain"
        if info.raining >= 0.5:
            return "Rain"
        if info.raining > 0.05:
            return "Light Rain"
        if info.dark_cloud >= 0.6:
            return "Overcast"
        if info.dark_cloud >= 0.3:
            return "Cloudy"
        return "Clear"

    @staticmethod
    def _race_phase(info: ScoringInfo) -> RacePhase:
        if info.game_phase in (0, 1, 2, 3):
            return RacePhase.COUNTDOWN
        if info.game_phase == 4:
            return RacePhase.START
        if info.game_phase in (7, 8):
            return RacePhase.FINISH
        if info.session_time_remaining > 0 and info.end_et > 0:
            remaining = info.end_et - info.current_et
            # Only closing lap while the timed session still has time left
            # (a negative remaining means overtime was already reached).
            if 0.0 <= remaining < 60.0:
                return RacePhase.CLOSING_LAPS
        return RacePhase.MID_RACE

    @staticmethod
    def _status(sc: VehicleScoringData) -> DriverStatus:
        status = _FINISH_TO_STATUS.get(sc.finish_status, DriverStatus.RUNNING)
        if status in (DriverStatus.RUNNING,) and (sc.in_pits or sc.pit_state in _PIT_STATE_PITTING):
            return DriverStatus.PIT
        return status

    @staticmethod
    def _category(car_class: str, class_index: Optional[int]) -> Category:
        if class_index is not None:
            cat = _CLASS_TO_CATEGORY.get(class_index)
            if cat is not None:
                return cat
        upper = (car_class or "").strip().upper()
        if upper in ("IC", "INNOVATIVE", "INNOVATIVE CAR", "GARAGE 56", "GARAGE56"):
            return Category.IC
        if "HYPERCAR" in upper:
            return Category.HYPERCAR
        if "LMP2" in upper:
            return Category.LMP2
        if "LMP3" in upper:
            return Category.LMP3
        if "GT3" in upper or "LMGT3" in upper:
            return Category.LMGT3
        if "GTE" in upper or "LMGTE" in upper:
            return Category.LMGTE
        return Category.UNKNOWN

    @staticmethod
    def _class_position(d: DriverInfo, drivers: List[DriverInfo]) -> int:
        same_class = [x for x in drivers if x.category == d.category]
        # Position is 1-based; treat 0 (unset) as behind every classified car so
        # a not-yet-placed driver never reports as class leader.
        same_class.sort(key=lambda x: (x.position <= 0, x.position))
        for i, other in enumerate(same_class):
            if other.id == d.id:
                return i + 1
        return 0

    # ------------------------------------------------------------------
    # Impact detection (legacy, used by the telemetry service)
    # ------------------------------------------------------------------
    def check_impacts(self, race_event_time: float = 0.0) -> List[Dict[str, Any]]:
        """Check for impact events based on telemetry data."""
        if race_event_time <= 0 and self._last_scoring_info:
            race_event_time = self._last_scoring_info.current_et or 0.0

        impacts = []
        current_time = time.time()

        if not self._last_telemetry:
            return impacts

        with self._impact_lock:
            for slot_id, telem in self._last_telemetry.items():
                g_total = math.sqrt(telem.gx ** 2 + telem.gy ** 2 + telem.gz ** 2) / 9.81

                # Capture previous-frame baselines, then refresh every frame so a
                # cooldown/impact frame never measures the next drop/g against a
                # stale pre-event baseline.
                last_speed = self._last_speeds.get(slot_id, telem.speed)
                last_g = self._last_g_forces.get(slot_id, g_total)
                speed_drop = last_speed - telem.speed
                self._last_speeds[slot_id] = telem.speed
                self._last_g_forces[slot_id] = g_total

                last_impact = self._last_impact_times.get(slot_id, 0)
                if current_time - last_impact < self._impact_cooldown:
                    continue

                if telem.last_impact_magnitude > 0:
                    last_mag = self._last_impact_magnitudes.get(slot_id, 0)
                    # The game exposes the magnitude of the MOST RECENT impact,
                    # not a running max; report on change so a smaller later hit
                    # (e.g. 5 after 543) is still detected.
                    if telem.last_impact_magnitude != last_mag:
                        impact_mag = telem.last_impact_magnitude
                        impacts.append({
                            'slot_id': slot_id,
                            'type': 'lmu_collision',
                            'magnitude': impact_mag,
                            'g_force': g_total,
                            'race_time': race_event_time,
                            'timestamp': current_time,
                        })
                        self._last_impact_times[slot_id] = current_time
                        self._last_impact_magnitudes[slot_id] = impact_mag
                        logger.info(f"[SharedMemory] Collision: slot {slot_id} magnitude {impact_mag:.1f}")
                        continue

                if speed_drop > self._speed_drop_threshold and last_speed > 50:
                    impacts.append({
                        'slot_id': slot_id,
                        'type': 'speed_drop',
                        'magnitude': min(speed_drop / 100.0, 1.0),
                        'speed_before': last_speed,
                        'speed_after': telem.speed,
                        'race_time': race_event_time,
                        'timestamp': current_time,
                    })
                    self._last_impact_times[slot_id] = current_time
                    logger.info(f"[SharedMemory] Impact: slot {slot_id} speed drop {speed_drop:.1f} km/h")
                    continue

                if g_total > self._g_force_threshold:
                    g_delta = abs(g_total - last_g)

                    if g_delta > 1.5:
                        impacts.append({
                            'slot_id': slot_id,
                            'type': 'g_force_impact',
                            'magnitude': min((g_total - self._g_force_threshold) / 10.0, 1.0),
                            'g_force': g_total,
                            'race_time': race_event_time,
                            'timestamp': current_time,
                        })
                        self._last_impact_times[slot_id] = current_time
                        logger.info(f"[SharedMemory] Impact: slot {slot_id} G-force {g_total:.1f}G")

        return impacts


class MockSharedMemoryReader(LMUSharedMemoryReader):
    """Mock shared memory reader for testing."""

    def __init__(self):
        super().__init__()
        self._connected = True
        self._mock_impact_interval = 8.0  # seconds between synthetic impacts
        self._mock_last_impact_time = 0.0
        self._mock_t_start = time.time()

    def connect(self) -> bool:
        self._connected = True
        return True

    def get_realtime_data(self) -> Optional[Dict[str, Any]]:
        return {
            'slot_id': 1,
            'speed': 250.0,
            'gx': 0.0,
            'gy': 9.81,
            'gz': 0.0,
            'rpm': 7000,
            'throttle': 0.8,
            'brake': 0.0,
            'gear': 5,
            'fuel': 45.0,
            'battery': 0.7,
        }

    def get_game_state(self) -> Optional[GameState]:
        """Build a synthetic GameState with two cars for testing."""
        state = GameState()
        state.game_time = time.time() - self._mock_t_start
        state.game_phase = 5  # green flag
        state.race_phase = RacePhase.MID_RACE
        state.session = "Race1"
        state.track_name = "Mock Track"

        car1 = DriverInfo()
        car1.id = 1
        car1.name = "Player 1"
        car1.category = Category.HYPERCAR
        car1.position = 1
        car1.position_class = 1
        car1.speed = 240.0
        car1.status = DriverStatus.RUNNING
        car1.team = "Mock Racing"
        car1.car_class = "Hypercar"

        car2 = DriverInfo()
        car2.id = 2
        car2.name = "AI 2"
        car2.category = Category.HYPERCAR
        car2.position = 2
        car2.position_class = 2
        car2.speed = 235.0
        car2.status = DriverStatus.RUNNING
        car2.team = "AI Team"
        car2.car_class = "Hypercar"

        state.drivers = [car1, car2]
        return state

    def check_impacts(self, race_event_time: float = 0.0) -> List[Dict[str, Any]]:
        """Generate a synthetic impact periodically for testing."""
        current_time = time.time()
        if current_time - self._mock_last_impact_time >= self._mock_impact_interval:
            self._mock_last_impact_time = current_time
            return [{
                'slot_id': 1,
                'type': 'mock_impact',
                'magnitude': 0.8,
                'timestamp': current_time,
                'race_time': max(race_event_time, 60.0),
            }]
        return []
