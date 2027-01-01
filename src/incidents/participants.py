"""Frozen identities for classified incidents. Never use a driver's slot as a race number."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Car:
    slot: int
    name: str
    vehicle: str = ""
    number: str = ""

    def payload(self):
        return dict(slotId=self.slot, driverName=self.name, vehicleName=self.vehicle,
                    carNumber=self.number)


def standing_car(row):
    number = str(getattr(row, "display_car_number", "") or "").strip().lstrip("#")
    if not number.isdigit():
        number = str(getattr(row, "car_number", "") or "").strip().lstrip("#")
    return Car(row.slot_id, row.driver_name.strip(), str(getattr(row, "vehicle_name", "") or "").strip(),
               number if re.fullmatch(r"[0-9]{1,3}", number) else "")


def native_pair(contact, slot, group):
    # contact_group has already resolved BOTH names uniquely in the same frame.
    other = getattr(contact, "contact_with", "")
    if (not group or len(group) != 3 or group[0] != "pair" or slot not in group[1:]
            or group[1] == group[2] or not isinstance(other, str) or not other.strip()):
        return ()
    partner = group[1] if group[2] == slot else group[2]
    recorded = getattr(contact, "participants", ())
    if (isinstance(recorded, tuple) and len(recorded) == 2
            and contains(recorded, slot, contact.player) and contains(recorded, partner, other)):
        return recorded
    return (Car(slot, contact.player.strip()), Car(partner, other.strip()))


def contains(cars, slot, name):
    return any(c.slot == slot and c.name.casefold() == name.strip().casefold() for c in cars)


def combine(*groups):
    by_slot = {}
    for group in groups:
        for car in group:
            old = by_slot.get(car.slot)
            if old is None or (old.name.casefold() == car.name.casefold()
                               and not (old.vehicle or old.number)):
                by_slot[car.slot] = car
    return tuple(by_slot.values())


def same_collision(a, b):
    """Call only within one generation. A slot alone cannot identify a later occupant."""
    if a.driver_id == b.driver_id or abs(a.game_time - b.game_time) > 2.0:
        return False
    return (contains(a.participants, b.driver_id, b.driver_name)
            or contains(b.participants, a.driver_id, a.driver_name))


def bind_pair(event, pair, at):
    """Enrich only the matching side of an already classified accident."""
    if (len(pair) != 2 or not abs(event.game_time - at) <= 1.0
            or not contains(pair, event.driver_id, event.driver_name)):
        return False
    ordered = sorted(pair, key=lambda car: car.slot != event.driver_id)
    event.participants = combine(event.participants, ordered)
    _sync_slots(event)
    return True


def combine_events(kept, other):
    kept.participants = combine(kept.participants, other.participants)
    _sync_slots(kept, other.involved_drivers)


def _sync_slots(event, extra=()):
    slots = {car.slot for car in event.participants} | set(event.involved_drivers) | set(extra)
    event.involved_drivers = type(event.involved_drivers)(sorted(slots - {event.driver_id}))
