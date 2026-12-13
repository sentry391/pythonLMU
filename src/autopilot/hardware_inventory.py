"""Windows graphics inventory in DXGI EnumAdapters order (DirectML device_id).

No external tools, driver installation, device serials, or network access.
Enumeration is inventory only, not proof of DirectML compatibility.
"""
import ctypes
import os
import platform
import uuid

VENDORS = {0x1002: "AMD", 0x1022: "AMD", 0x10DE: "NVIDIA",
           0x8086: "Intel", 0x1414: "Microsoft"}
MAX_ADAPTERS = 16


def describe(index, name, vendor, device, dedicated, shared):
    return {"device_id": index, "name": name.strip()[:128],
            "vendor": VENDORS.get(vendor, "Other"), "vendor_id": f"{vendor:04x}",
            "pci_device_id": f"{device:04x}",
            "dedicated_video_memory_bytes": int(dedicated),
            "shared_system_memory_bytes": int(shared),
            "software_adapter": vendor == 0x1414 and device == 0x008C}


def candidate_indices(inventory, explicit=None):
    """Keep actual indices, including gaps; explicit choices take precedence."""
    if explicit:
        return list(dict.fromkeys(explicit))
    if inventory.get("status") == "ok":
        return [a["device_id"] for a in inventory["adapters"] if not a["software_adapter"]]
    return [0, 1, 2, 3]


def _dxgi():
    # IDXGIFactory::EnumAdapters, rather than a WMI list or a guessed vendor
    # ordering, matches the DirectML provider's documented device_id mapping.
    from ctypes import wintypes as w

    class LUID(ctypes.Structure):
        _fields_ = [("LowPart", w.DWORD), ("HighPart", w.LONG)]

    class DESC(ctypes.Structure):
        _fields_ = [("Description", w.WCHAR * 128), ("VendorId", w.UINT),
                    ("DeviceId", w.UINT), ("SubSysId", w.UINT), ("Revision", w.UINT),
                    ("DedicatedVideoMemory", ctypes.c_size_t),
                    ("DedicatedSystemMemory", ctypes.c_size_t),
                    ("SharedSystemMemory", ctypes.c_size_t), ("AdapterLuid", LUID)]

    def method(ptr, index, result, *args):
        table = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *args)(table[index])

    def release(ptr):
        if ptr:
            method(ptr, 2, w.ULONG)(ptr)

    def check(hr):
        if hr < 0:
            raise OSError(f"DXGI HRESULT 0x{hr & 0xffffffff:08x}")

    dll = ctypes.WinDLL("dxgi.dll", winmode=0x800)  # System32 only
    create = dll.CreateDXGIFactory
    create.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    create.restype = ctypes.c_int32
    iid = (ctypes.c_ubyte * 16).from_buffer_copy(
        uuid.UUID("7b7166ec-21c7-44ae-b21a-c9ae321ae369").bytes_le)
    factory = ctypes.c_void_p()
    check(create(ctypes.byref(iid), ctypes.byref(factory)))
    adapters = []
    try:
        enum = method(factory, 7, ctypes.c_int32, w.UINT, ctypes.POINTER(ctypes.c_void_p))
        for index in range(MAX_ADAPTERS):
            adapter = ctypes.c_void_p()
            hr = enum(factory, index, ctypes.byref(adapter))
            if hr & 0xffffffff == 0x887A0002:  # DXGI_ERROR_NOT_FOUND
                return adapters, False
            check(hr)
            try:
                desc = DESC()
                check(method(adapter, 8, ctypes.c_int32, ctypes.POINTER(DESC))(
                    adapter, ctypes.byref(desc)))
                adapters.append(describe(index, desc.Description, desc.VendorId,
                                         desc.DeviceId, desc.DedicatedVideoMemory,
                                         desc.SharedSystemMemory))
            finally:
                release(adapter)
        return adapters, True
    finally:
        release(factory)


def graphics_inventory():
    if os.name != "nt":
        return {"status": "unsupported_os", "adapters": []}
    try:
        adapters, truncated = _dxgi()
        return {"status": "ok", "source": "DXGI EnumAdapters", "adapters": adapters,
                "truncated": truncated}
    except Exception as exc:
        # Keep errors bounded and avoid file paths, registry data and serials.
        return {"status": "unavailable", "error_type": type(exc).__name__, "adapters": []}


def cpu_name():
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                    r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                if isinstance(value, str):
                    return value.strip()[:128]
        except OSError:
            pass
    return platform.processor()[:128] or None
