"""Shared application of persisted autopilot settings.

Both entry points (interactive ImGui backend and the headless autonomous
runner) use this so the preferences stored in config/settings.json by the
normal-mode UI are honoured by the autonomous mode too.

Optional `overrides` (e.g. environment variables) take precedence over the
persisted values, keyed by setting name.
"""

from typing import Optional, Dict, Callable

from loguru import logger

from autopilot.autopilot_settings import AutopilotMode


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _apply_driver_cooldown(driver_autopilot, val: Callable[..., object]) -> None:
    settings = getattr(driver_autopilot, "_settings", None)
    if settings is None:
        return

    enabled = val("autopilot_driver_enable_cooldown")
    if enabled is not None:
        settings.enable_cooldown = _as_bool(enabled)
    hard_exclude = val("autopilot_driver_hard_exclude")
    if hard_exclude is not None:
        settings.cooldown_hard_exclude = _as_bool(hard_exclude)
    seconds = val("autopilot_driver_cooldown_seconds")
    if seconds is not None:
        try:
            settings.cooldown_seconds = max(0.0, min(120.0, float(seconds)))
        except (TypeError, ValueError):
            pass
    threshold = val("autopilot_driver_cooldown_intensity_threshold")
    if threshold is not None:
        try:
            settings.cooldown_intensity_threshold = max(0.0, min(1.0, float(threshold)))
        except (TypeError, ValueError):
            pass


def _apply_camera_config(camera_autopilot, val: Callable[..., object]) -> None:
    camera_list = val("autopilot_camera_list")
    if isinstance(camera_list, (list, tuple, set)) and camera_list:
        camera_autopilot.set_available_cameras(camera_list)

    roles = val("autopilot_camera_roles")
    if isinstance(roles, dict):
        camera_autopilot.set_camera_roles(roles)

    probabilities = val("autopilot_camera_probabilities")
    if isinstance(probabilities, dict):
        camera_autopilot.set_probabilities(probabilities)


def apply_autopilot_settings(
    driver_autopilot,
    camera_autopilot,
    settings,
    overrides: Optional[Dict[str, object]] = None,
) -> bool:
    """Apply persisted autopilot settings to both autopilots.

    Args:
        driver_autopilot: DriverAutopilot instance.
        camera_autopilot: CameraAutopilot instance.
        settings: SettingsService (or any object with .get(key, default)).
        overrides: optional dict of setting-name -> value that wins over the
            persisted value (used by the autonomous runner for env vars).

    Returns:
        True if applied without user-visible errors.
    """
    overrides = overrides or {}

    def val(key: str):
        if key in overrides and overrides[key] not in (None, ""):
            return overrides[key]
        return settings.get(key)

    try:
        mode_name = val("autopilot_mode") or "AutoSession"
        mode = {m.value: m for m in AutopilotMode}.get(mode_name)
        if mode is not None:
            driver_autopilot.set_mode(mode)

        interval = val("autopilot_driver_interval")
        if interval:
            try:
                driver_autopilot._interval = max(2.0, min(60.0, float(interval)))
            except (TypeError, ValueError):
                pass

        cam_interval = val("autopilot_camera_interval")
        if cam_interval:
            try:
                camera_autopilot.set_switch_interval(float(cam_interval))
            except (TypeError, ValueError):
                pass
        cam_cooldown = val("autopilot_camera_cooldown")
        if cam_cooldown:
            try:
                camera_autopilot.set_min_switch_cooldown(float(cam_cooldown))
            except (TypeError, ValueError):
                pass

        classes = val("autopilot_enabled_classes")
        if isinstance(classes, (list, set)):
            driver_autopilot.set_enabled_classes(set(classes))

        weights = val("autopilot_weights")
        if isinstance(weights, dict):
            for key, value in weights.items():
                try:
                    driver_autopilot.set_custom_weight(str(key), float(value))
                except (TypeError, ValueError):
                    pass

        pref = val("autopilot_preferred_cars")
        if isinstance(pref, (list, set)):
            for sid in pref:
                try:
                    driver_autopilot.add_preferred_car(int(sid))
                except (TypeError, ValueError):
                    pass

        _apply_driver_cooldown(driver_autopilot, val)
        _apply_camera_config(camera_autopilot, val)
        learning = val("autopilot_learning")
        if learning is not None:
            for pilot in (driver_autopilot, camera_autopilot):
                if _as_bool(learning):
                    pilot.enable_learning()
                else:
                    pilot.disable_learning()
        random_focus = val("autopilot_random_focus")
        if random_focus is not None and driver_autopilot.is_random_mode_enabled() != _as_bool(random_focus):
            driver_autopilot.toggle_random_mode()
        accident = val("autopilot_accident_autofocus")
        if accident is not None:
            driver_autopilot.set_accident_autofocus(_as_bool(accident))
        lstm = val("autopilot_lstm")
        if lstm is not None:
            if _as_bool(lstm):
                if not driver_autopilot.enable_lstm():
                    logger.warning("[AutopilotSettings] Saved LSTM preference unavailable; using conventional scoring")
            else:
                driver_autopilot.disable_lstm()
        return True
    except Exception as e:
        logger.error(f"[AutopilotSettings] Apply error: {e}")
        return False