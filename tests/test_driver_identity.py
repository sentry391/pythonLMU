from models.driver_identity import clean_driver_name, decode_driver_name
from incidents.native_contacts import parse_contacts, resolve_player
from types import SimpleNamespace


def test_repair_names_without_changing_valid_unicode():
    for name in ("François Hériau", "José María López", "João", "Ãngela"):
        assert clean_driver_name(name) == name
        assert decode_driver_name(name.encode("utf-8")) == name
        assert decode_driver_name(name.encode("cp1252")) == name
    for name in ("François Hériau", "José María López"):
        broken = name.encode("utf-8").decode("cp1252")
        assert clean_driver_name(broken) == name
        assert clean_driver_name(broken.encode("utf-8").decode("cp1252")) == name


def test_native_contact_identity_stays_exact_and_ambiguous_is_rejected():
    name = "François Hériau"
    broken = name.encode("utf-8").decode("cp1252")
    contact = parse_contacts([dict(player=broken, contactWith="Immovable", et=100)])[0]
    assert contact.player == name
    rows = [SimpleNamespace(slot_id=7, driver_name=broken)]
    assert resolve_player(contact.player, rows) == 7
    rows.append(SimpleNamespace(slot_id=8, driver_name=name))
    assert resolve_player(contact.player, rows) is None
