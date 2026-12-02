"""Services package with lazy exports to isolate optional runtime dependencies."""
from importlib import import_module

_EXPORTS = {
    "LmuClient": "lmu_client",
    "LmuWebSocketClient": "lmu_websocket_client",
    "RaceDataService": "race_data_service",
    "TelemetryDataService": "telemetry_data_service",
    "SettingsService": "settings_service",
    "PinnedCarService": "pinned_car_service",
    "DriverHistoryTracker": "driver_history_tracker",
    "HybridDataService": "hybrid_data_service",
    "OverlayServerService": "overlay_server_service",
}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f".{_EXPORTS[name]}", __name__), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
