"""Read the applicable race resource without treating missing fuel as empty."""
import math


def resource_kind(car):
    category = str(car.get('cls') or car.get('carClass') or '').strip().upper()
    base = category.replace(' ', '_').split('_')[0]
    if base in ('LMP2', 'LMP3', 'GTE', 'LMGTE', 'IC', 'INNOVATIVE'):
        return 'fuel'
    if base in ('HYPERCAR', 'LMH', 'LMDH', 'GT3', 'LMGT3'):
        return 've'
    return None


def resource_fraction(car, kind):
    if resource_kind(car) != kind:
        return None
    value = car.get('fuelFraction' if kind == 'fuel' else 'veFraction')
    if type(value) not in (int, float) or not 0 <= value <= 1 or not math.isfinite(value):
        return None
    # Remote cars can report zero fuel even when still driving. Do not
    # announce an empty tank without an independently verified measurement.
    if kind == 'fuel' and value == 0:
        return None
    return value


def resource_text(car, kind):
    value = resource_fraction(car, kind)
    return f'{value*100:.0f}%' if value is not None else '—'
