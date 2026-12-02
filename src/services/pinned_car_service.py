"""Pinned Car Service"""
from typing import Callable, Optional, Tuple
from loguru import logger


class PinnedCarService:
    """Service for managing pinned car (always focus on specific car)"""
    
    def __init__(self):
        self._pinned_car_id: Optional[int] = None
        self._pinned_driver_name: str = ""
        self._pinned_dorsal: str = ""
        
        # Events
        self._car_pinned_callbacks: list = []
        self._car_unpinned_callbacks: list = []
    
    @property
    def pinned_car_id(self) -> Optional[int]:
        return self._pinned_car_id
    
    @property
    def pinned_driver_name(self) -> str:
        return self._pinned_driver_name
    
    @property
    def pinned_dorsal(self) -> str:
        return self._pinned_dorsal
    
    @property
    def is_pinned(self) -> bool:
        return self._pinned_car_id is not None
    
    def on_car_pinned(self, callback: Callable[[int, str, str], None]):
        """Register callback for car pinned event"""
        self._car_pinned_callbacks.append(callback)
    
    def on_car_unpinned(self, callback: Callable[[], None]):
        """Register callback for car unpinned event"""
        self._car_unpinned_callbacks.append(callback)
    
    def pin(self, slot_id: int, driver_name: str, dorsal: str) -> bool:
        """Pin a car (always focus on it)"""
        if slot_id == self._pinned_car_id:
            return False  # Already pinned
        
        self._pinned_car_id = slot_id
        self._pinned_driver_name = driver_name
        self._pinned_dorsal = dorsal
        
        logger.info(f"[PinnedCar] Pinned: #{slot_id} ({dorsal}) - {driver_name}")
        
        for callback in self._car_pinned_callbacks:
            try:
                callback(slot_id, driver_name, dorsal)
            except Exception as e:
                logger.error(f"[PinnedCar] Callback error: {e}")
        
        return True
    
    def unpin(self):
        """Unpin the current car"""
        if self._pinned_car_id is None:
            return False
        
        old_id = self._pinned_car_id
        self._pinned_car_id = None
        self._pinned_driver_name = ""
        self._pinned_dorsal = ""
        
        logger.info(f"[PinnedCar] Unpinned: #{old_id}")
        
        for callback in self._car_unpinned_callbacks:
            try:
                callback()
            except Exception as e:
                logger.error(f"[PinnedCar] Callback error: {e}")
        
        return True
    
    def toggle_pin(self, slot_id: int, driver_name: str, dorsal: str) -> bool:
        """Toggle pin state"""
        if self._pinned_car_id == slot_id:
            self.unpin()
            return False
        else:
            self.pin(slot_id, driver_name, dorsal)
            return True
    
    def get_pinned_info(self) -> Optional[Tuple[int, str, str]]:
        """Get pinned car info"""
        if self._pinned_car_id is not None:
            return (self._pinned_car_id, self._pinned_driver_name, self._pinned_dorsal)
        return None