from types import SimpleNamespace
from models.driver_standing import DriverStanding
from models.session_info import SessionInfo
from services.narrator_bridge import make_narrator_provider


class Race:
    def __init__(self):
        self.gen = 2
        self.frame = (2, 0.4, SessionInfo(session="RACE1", track_name="Le Mans",
                       current_event_time=42, game_phase=5),
                      [DriverStanding(slot_id=1, driver_name="A", car_class="GT3",
                                      position=1, ve_fraction=0, ve_available=True),
                       DriverStanding(slot_id=2, driver_name="B", car_class="GT3",
                                      position=2, ve_fraction=0, ve_available=False)])
    def get_narrator_snapshot(self):
        return self.frame
    def control_generation(self):
        return self.gen


def test_bridge_preserves_known_zero_and_omits_unknown():
    source = Race()
    provider = make_narrator_provider(source, lambda: True)
    payload = provider()
    assert payload["schema"] == "narrador.lmu.v1"
    assert payload["status"] == "live"
    assert payload["standings"][0]["veFraction"] == 0
    assert "veFraction" not in payload["standings"][1]
    assert payload["instance"] == provider()["instance"]
    assert payload["age_s"] == 0.4


def test_bridge_blocks_non_live_and_unready():
    source = Race()
    assert make_narrator_provider(source, lambda: False)()["status"] == "not_live"
    source.frame = None
    assert make_narrator_provider(source, lambda: True)()["status"] == "waiting"


def test_bridge_publishes_replay_without_live_standings():
    source = Race()
    event = {"kind": "incident", "driver_name": "A", "event_time": 23, "age_s": .3}
    provider = make_narrator_provider(source, lambda: False, lambda: event)
    result = provider()
    assert result["status"] == "replay"
    assert result["replay"] == event
    assert "standings" not in result
    assert make_narrator_provider(source, lambda: True, lambda: event)()["status"] == "live"


def test_bridge_rejects_generation_change_and_replay_transition():
    source = Race()
    source.gen += 1
    assert make_narrator_provider(source, lambda: True)()["status"] == "not_live"
    source.gen = 2
    checks = iter([True, False])
    assert make_narrator_provider(source, lambda: next(checks))()["status"] == "not_live"
