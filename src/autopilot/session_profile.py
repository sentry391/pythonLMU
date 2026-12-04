"""Deterministic editorial profiles; no camera commands or ML dependency."""
from math import isfinite

from autopilot.autopilot_settings import AutopilotMode, AutopilotSettings
from models.session_mode import SessionMode, classify_session


def resolve_profile(session, phase=None, intense=False):
    """Return (effective preset, readable editorial phase).

    Unknown or incomplete data falls back to Balanced. Race phase and timing
    are only used for confirmed race sessions, not practice or qualifying.
    """
    mode = classify_session(session)
    if mode == SessionMode.PRACTICE:
        return AutopilotMode.WHOLE_GRID, "Entrenamientos: toda la parrilla"
    if mode == SessionMode.QUALIFYING:
        return AutopilotMode.BALANCED, "Clasificación: vueltas rápidas"
    if mode != SessionMode.RACE:
        return AutopilotMode.BALANCED, "Esperando datos de sesión"
    game_phase = getattr(session, "game_phase", None)
    if game_phase in (1, 2, 3, 4):
        return AutopilotMode.WHOLE_GRID, "Carrera: formación"
    phase_name = getattr(phase, "value", phase)
    if game_phase == 8 or phase_name == "PostRace":
        return AutopilotMode.BALANCED, "Carrera: final"
    if game_phase != 5:
        return AutopilotMode.BALANCED, "Carrera: fase no verde"
    now = getattr(session, "current_event_time", 0)
    end = getattr(session, "end_event_time", 0)
    valid_clock = (isinstance(now, (int, float)) and isinstance(end, (int, float))
                   and isfinite(now) and isfinite(end) and 0 <= now < end)
    if phase_name in ("ClosingLaps", "Finish") or (valid_clock and end - now <= 120):
        return AutopilotMode.BALANCED, "Carrera: últimas vueltas"
    if phase_name == "Start" or intense:
        return AutopilotMode.MAX_ACTION, ("Carrera: salida" if phase_name == "Start"
                                         else "Carrera: lucha intensa")
    return AutopilotMode.BALANCED, "Carrera: desarrollo"


def profile_weights(mode, custom, session, phase=None, intense=False):
    """Keep editable custom weights separate from fixed presets."""
    if mode == AutopilotMode.CUSTOM:
        return custom.get_weights()
    label = ""
    if mode == AutopilotMode.AUTO_SESSION:
        mode, label = resolve_profile(session, phase, intense)
    weights = AutopilotSettings.get_preset(mode).get_weights()
    if label in ("Carrera: últimas vueltas", "Carrera: final"):
        weights["position"] = 1.6
        weights["battle"] = 1.4
    return weights
