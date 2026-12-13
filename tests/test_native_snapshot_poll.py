from unittest.mock import Mock
from sharedmemory.lmu_shared_memory_reader import LMUSharedMemoryReader

def test_native_snapshot_does_not_depend_on_event_delivery():
    reader = LMUSharedMemoryReader()
    reader._connected = True
    reader._map_data = 1
    reader._hold_event = 2
    reader._data_event = 3
    reader._sm_lock = Mock()
    reader._sm_lock.lock.return_value = True
    reader._copy_from_mapped = Mock()
    assert reader.copy_shared_memory_obj(0)
    reader._copy_from_mapped.assert_called_once()
    reader._sm_lock.unlock.assert_called_once()

def test_native_snapshot_rejects_missing_initial_lock():
    reader = LMUSharedMemoryReader()
    reader._connected = True
    reader._map_data = 1
    reader._hold_event = 2
    reader._data_event = 3
    reader._sm_lock = Mock()
    reader._sm_lock.lock.return_value = False
    reader._copy_from_mapped = Mock()
    assert not reader.copy_shared_memory_obj(0)
    reader._copy_from_mapped.assert_not_called()
