"""One timing rule for the director and the standalone narrator. Seconds, or None."""
import math


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def lap(value):
    return number(value) and value >= 0 and int(value) == value


def race_gap(front, rear, front_lap, rear_lap, next_laps, next_time,
             front_down, rear_down, front_time, rear_time):
    """Callers choose class rivals. A direct gap refers to the overall predecessor."""
    if not (lap(front) and lap(rear) and 0 < front < rear
            and lap(front_lap) and lap(rear_lap) and front_lap == rear_lap):
        return None
    if rear == front + 1 and next_laps is not None:
        if not number(next_laps) or next_laps != 0:
            return None
        if number(next_time) and 0 < next_time < 999:
            return next_time
    # Without a common reference a gap across other classes is ambiguous.
    if not (number(front_down) and number(rear_down) and front_down == rear_down == 0
            and number(front_time) and number(rear_time)
            and (front_time > 0 or (front == 1 and front_time == 0))):
        return None
    gap = rear_time - front_time
    return gap if 0 < gap < 999 else None


def car_gap(ahead, behind):
    """Adapt the director's RaceCar protocol, including legacy zero-lap frames."""
    a, b = ahead.safe_get, behind.safe_get
    if a('under_yellow', False) or b('under_yellow', False):
        return None
    return race_gap(a('position'), b('position'), a('laps_completed', 0), b('laps_completed', 0),
                    b('laps_behind_next'), b('time_behind_next'),
                    a('laps_behind_leader', 0), b('laps_behind_leader', 0),
                    a('time_behind_leader'), b('time_behind_leader'))
