"""Driver History Tracker Service"""
from typing import Dict, List
from loguru import logger

from models.driver_standing import DriverStanding


class DriverHistoryTracker:
    """Service for tracking driver historical data"""
    
    def __init__(self):
        self._driver_histories: Dict[int, 'DriverHistory'] = {}
    
    def update_standings(self, standings: List[DriverStanding]):
        """Update standings with historical data"""
        for driver in standings:
            if driver.slot_id not in self._driver_histories:
                self._driver_histories[driver.slot_id] = DriverHistory(
                    slot_id=driver.slot_id,
                    start_position=driver.position,
                    last_pit_lap=0
                )
            
            history = self._driver_histories[driver.slot_id]
            
            # Update position change
            driver.position_change = history.start_position - driver.position
            
            # Detect pit entry
            currently_in_pits = driver.pitting
            
            if currently_in_pits and not history.was_in_pits:
                # Just entered pits
                history.last_pit_lap = driver.laps_completed
            
            history.was_in_pits = currently_in_pits
            
            # Calculate stint (laps since last pit)
            driver.stint_laps = driver.laps_completed - history.last_pit_lap
    
    def reset(self):
        """Reset all history"""
        self._driver_histories.clear()
        logger.info("[DriverHistoryTracker] Reset")


class DriverHistory:
    """Internal class for driver history data"""
    
    def __init__(self, slot_id: int, start_position: int, last_pit_lap: int):
        self.slot_id = slot_id
        self.start_position = start_position
        self.last_pit_lap = last_pit_lap
        self.was_in_pits = False