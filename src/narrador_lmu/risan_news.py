"""Shared energy estimates. WeatherNews and SessionCommentary own all live headlines."""
from statistics import median


def recent_consumption(samples):
    """Use only consistent consumption across two or three complete laps."""
    if len(samples) >= 2 and max(samples) <= 1.5 * min(samples):
        return median(samples)


def strategy_window(track, minutes):
    """Match the forecast horizon to a short, measured stint without prescribing a stop."""
    if not track or minutes < 2:
        return
    used = recent_consumption(track['samples'])
    times = track['lap_times']
    if not used or len(times) < 2 or max(times) > 1.10 * min(times):
        return
    laps = track['ve'] / used
    lap_time = median(times)
    # Forecast minutes are rounded up. Avoid suggesting that a car stretch its stint.
    if 2.5 <= laps <= 6.5 and 0 <= laps * lap_time - minutes * 60 <= lap_time:
        return round(laps)
