from incidents.models import Category
from models.class_mapper import ClassMapper
from sharedmemory.lmu_shared_memory_reader import LMUSharedMemoryReader

def test_innovative_sdk_class():
    assert LMUSharedMemoryReader._category("", 0x07) == Category.IC
    assert LMUSharedMemoryReader._category("GT3", 0x06) == Category.LMGT3
    assert int(Category.UNKNOWN) == 5

def test_innovative_aliases():
    for alias in ("IC", "Innovative", "Innovative Car", "Garage 56", "Garage56"):
        assert ClassMapper.normalize(alias) == "IC"
        assert LMUSharedMemoryReader._category(alias, None) == Category.IC
