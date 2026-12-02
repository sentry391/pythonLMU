"""Sporting position score shared by scalar and vectorized directors."""
from models.class_mapper import ClassMapper


def position_metrics(cars):
    """Return slot -> (rank, field size, gap to category leader)."""
    groups = {}
    for car in cars:
        category = ClassMapper.normalize(car.safe_get("car_class_raw", ""))
        if category in ("Unknown", "PaceCar"):
            continue
        if car.safe_get("position", 0) <= 0:
            continue
        groups.setdefault(category, []).append(car)

    result = {}
    for group in groups.values():
        ordered = sorted(group, key=lambda car: car.safe_get("position", 999))
        leader = ordered[0]
        leader_gap = leader.safe_get("time_behind_leader", 0.0) or 0.0
        for rank, car in enumerate(ordered, 1):
            # Use explicit class rank when available, since the candidate list
            # can exclude cars in pits or on cooldown.
            explicit_rank = car.safe_get("position_in_class", 0) or 0
            rank = explicit_rank if explicit_rank > 0 else rank
            gap = max(0.0, (car.safe_get("time_behind_leader", 0.0) or 0.0) - leader_gap)
            result[car.safe_get("slot_id", 0)] = (rank, len(ordered), gap)
    return result


def sporting_position_score(rank, field_size, gap, phase=None):
    score = max(0.0, min(1.0, 1.0 - (rank - 1) / max(field_size - 1, 1)))
    if gap > 45:
        score *= 0.3
    elif gap > 25:
        score *= 0.5
    elif gap > 12:
        score *= 0.75
    if getattr(phase, "value", None) in ("ClosingLaps", "Finish"):
        if rank <= 3:
            score *= 1.3
        elif rank <= 5:
            score *= 1.1
    return score
