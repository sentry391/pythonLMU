import asyncio
from unittest.mock import Mock, AsyncMock, patch

from incidents.models import Category, DriverInfo, GameState
from incidents.incident_detector import IncidentDetector
from services.telemetry_data_service import TelemetryDataService
from sharedmemory.lmu_shared_memory_reader import LMUSharedMemoryReader


def test_class_positions_match_reference_including_ties_and_unclassified():
    rows = [
        DriverInfo(id=1, category=Category.HYPERCAR, position=5),
        DriverInfo(id=2, category=Category.LMGT3, position=0),
        DriverInfo(id=3, category=Category.HYPERCAR, position=1),
        DriverInfo(id=4, category=Category.LMGT3, position=2),
        DriverInfo(id=5, category=Category.HYPERCAR, position=5),
        DriverInfo(id=6, category=Category.UNKNOWN, position=0),
        DriverInfo(id=7, category=Category.HYPERCAR, position=0),
    ]
    expected = [LMUSharedMemoryReader._class_position(d, rows) for d in rows]
    original_ids = [d.id for d in rows]
    LMUSharedMemoryReader._assign_class_positions(rows)
    assert [d.position_class for d in rows] == expected
    assert [d.id for d in rows] == original_ids


def test_telemetry_loop_reads_full_state_once_and_skips_unused_player_read():
    service = TelemetryDataService(use_mock=True)
    service._reader = Mock()
    state = GameState(game_phase=5, game_time=100)
    service._reader.get_game_state.return_value = state
    service._running = True

    def stop_after_frame(frame):
        assert frame is state
        service._running = False

    service._analyze_live_state = Mock(side_effect=stop_after_frame)
    with patch("services.telemetry_data_service.asyncio.sleep", new_callable=AsyncMock) as sleep:
        asyncio.run(service._update_loop())
    service._reader.get_game_state.assert_called_once_with()
    service._reader.get_realtime_data.assert_not_called()
    service._analyze_live_state.assert_called_once_with(state)
    sleep.assert_awaited_once()
    assert .005 <= sleep.await_args.args[0] <= .1
    service.get_current_telemetry()
    service._reader.get_realtime_data.assert_called_once_with()


def test_detector_only_allocates_history_for_new_driver():
    detector = IncidentDetector()
    state = GameState(game_phase=5, game_time=100,
                      drivers=[DriverInfo(id=7, name="Driver", speed=100)])
    detector.analyze(state)
    history = detector._history[7]
    state.game_time = 100.1
    with patch("incidents.incident_detector.CarHistory", side_effect=AssertionError("redundant allocation")):
        detector.analyze(state)
    assert detector._history[7] is history
