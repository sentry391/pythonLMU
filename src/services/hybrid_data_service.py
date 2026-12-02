"""Hybrid Data Service - Combines REST API (5Hz) + Shared Memory (50-100Hz)"""
import threading
import time
from typing import Dict, List, Callable, Optional
from loguru import logger

from models.race_car import RaceCar
from models.hybrid_race_car import HybridRaceCar, LMU_PenaltyTypes
from services.race_data_service import RaceDataService
from sharedmemory.lmu_shared_memory_reader import LMUSharedMemoryReader


class HybridDataService:
    """Hybrid service combining REST API + Shared Memory for maximum performance"""
    
    def __init__(self, race_data_service: RaceDataService, shared_memory_reader: Optional[LMUSharedMemoryReader] = None):
        self._race_data_service = race_data_service
        self._shared_memory_reader = shared_memory_reader or LMUSharedMemoryReader()
        
        # Hybrid data
        self._hybrid_cars: Dict[int, HybridRaceCar] = {}
        
        # Callbacks
        self._on_cars_updated: List[Callable[[List[HybridRaceCar]], None]] = []
        self._on_penalty_changed: List[Callable[[HybridRaceCar], None]] = []
        self._on_cuts_changed: List[Callable[[HybridRaceCar], None]] = []
        self._on_fuel_low: List[Callable[[HybridRaceCar], None]] = []
        self._on_accident_detected: List[Callable[[HybridRaceCar], None]] = []
        
        # State
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._data_lock = threading.Lock()
        
        # Performance counters
        self._api_update_count = 0
        self._sm_update_count = 0
        self._last_api_update = None
        self._last_sm_update = None
        
        # History for change detection
        self._last_penalties: Dict[int, LMU_PenaltyTypes] = {}
        self._last_cuts: Dict[int, float] = {}
        self._last_fuel: Dict[int, float] = {}
        self._last_speed: Dict[int, float] = {}
    
    @property
    def is_running(self) -> bool:
        return self._running
    
    @property
    def is_shared_memory_connected(self) -> bool:
        return self._shared_memory_reader.is_connected
    
    @property
    def cars(self) -> Dict[int, HybridRaceCar]:
        return self._hybrid_cars
    
    # Event handlers
    def on_cars_updated(self, callback: Callable[[List[HybridRaceCar]], None]):
        self._on_cars_updated.append(callback)
    
    def on_penalty_changed(self, callback: Callable[[HybridRaceCar], None]):
        self._on_penalty_changed.append(callback)
    
    def on_cuts_changed(self, callback: Callable[[HybridRaceCar], None]):
        self._on_cuts_changed.append(callback)
    
    def on_fuel_low(self, callback: Callable[[HybridRaceCar], None]):
        self._on_fuel_low.append(callback)
    
    def on_accident_detected(self, callback: Callable[[HybridRaceCar], None]):
        self._on_accident_detected.append(callback)
    
    def start(self):
        """Start the hybrid service"""
        if self._running:
            return
        
        self._running = True
        self._thread = threading.Thread(target=self._update_loop, daemon=True)
        self._thread.start()
        
        logger.info("[HybridDataService] ✅ Hybrid service started")
        logger.info("[HybridDataService] API REST: 5Hz | Shared Memory: 50-100Hz")
    
    def stop(self):
        """Stop the hybrid service"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None
        self._shared_memory_reader.disconnect()
        logger.info("[HybridDataService] Service stopped")
    
    def _update_loop(self):
        """Main update loop"""
        sm_connected = self._shared_memory_reader.connect()
        
        if not sm_connected:
            logger.warning("[HybridDataService] ALERT Shared Memory not available. Using REST API only.")
        else:
            logger.info("[HybridDataService] ✅ Shared Memory connected - Ultra-fast data active")
        
        while self._running:
            try:
                # API update (5Hz)
                self._update_from_api()
                
                # Shared Memory update if connected (50-100Hz)
                if sm_connected:
                    self._update_from_shared_memory()
                
                time.sleep(0.1)  # 10 Hz main loop
                
            except Exception as e:
                logger.error(f"[HybridDataService] Update error: {e}")
                time.sleep(1)
    
    def _update_from_api(self):
        """Update from REST API"""
        api_cars = self._race_data_service.get_latest_race_data()
        
        if not api_cars:
            return
        
        with self._data_lock:
            for api_car in api_cars:
                if api_car.slot_id <= 0:
                    continue
                
                if api_car.slot_id not in self._hybrid_cars:
                    self._hybrid_cars[api_car.slot_id] = HybridRaceCar(slot_id=api_car.slot_id)
                
                hybrid_car = self._hybrid_cars[api_car.slot_id]
                hybrid_car.update_from_api(api_car)
            
            # Remove cars that no longer exist
            active_ids = {c.slot_id for c in api_cars}
            removed_ids = [sid for sid in self._hybrid_cars if sid not in active_ids]
            for sid in removed_ids:
                del self._hybrid_cars[sid]
        
        # Detect sudden stops (possible accidents)
        self._detect_accidents()
        
        # Notify update
        self._api_update_count += 1
        self._last_api_update = time.time()
        
        for callback in self._on_cars_updated:
            try:
                callback(list(self._hybrid_cars.values()))
            except Exception as e:
                logger.error(f"[HybridDataService] Callback error: {e}")
    
    def _update_from_shared_memory(self):
        """Update from Shared Memory"""
        sm_data = self._shared_memory_reader.get_realtime_data()
        if not sm_data:
            return
        
        with self._data_lock:
            for hybrid_car in self._hybrid_cars.values():
                old_penalty = hybrid_car.current_penalty
                old_cuts = hybrid_car.cuts
                old_fuel = hybrid_car.fuel_liters
                
                hybrid_car.update_from_shared_memory(sm_data)
                
                # Detect changes and notify
                if old_penalty != hybrid_car.current_penalty and hybrid_car.current_penalty != LMU_PenaltyTypes.NO_PENALTY:
                    for callback in self._on_penalty_changed:
                        callback(hybrid_car)
                    logger.info(f"[HybridDataService] 🚨 PENALTY: {hybrid_car.driver_name} - {hybrid_car.get_penalty_description()}")
                
                if old_cuts != hybrid_car.cuts and hybrid_car.cuts > old_cuts:
                    for callback in self._on_cuts_changed:
                        callback(hybrid_car)
                    logger.info(f"[HybridDataService] ALERT CUT: {hybrid_car.driver_name} - {hybrid_car.cuts} cuts")
                
                if old_fuel > 0 and hybrid_car.fuel_percent < 10 and old_fuel > hybrid_car.fuel_liters:
                    for callback in self._on_fuel_low:
                        callback(hybrid_car)
                    logger.info(f"[HybridDataService] ⛽ LOW FUEL: {hybrid_car.driver_name} - {hybrid_car.fuel_percent:.1f}%")
        
        self._sm_update_count += 1
        self._last_sm_update = time.time()
    
    def _detect_accidents(self):
        """Detect sudden stops that may indicate accidents"""
        for car in self._hybrid_cars.values():
            # Skip cars in pits or off track
            if car.is_in_pit or not car.is_on_track:
                self._last_speed[car.slot_id] = 0
                continue
            
            # Check for accident status
            finish_status = car.finish_status.lower() if car.finish_status else ""
            
            is_real_accident = "accident" in finish_status
            
            if is_real_accident and not car.is_still_racing:
                for callback in self._on_accident_detected:
                    callback(car)
                logger.info(f"[HybridDataService] 🚨 ACCIDENT: {car.driver_name} (#{car.slot_id}) - Status: {car.finish_status}")
            
            # Update speed history
            if car.slot_id not in self._last_speed:
                self._last_speed[car.slot_id] = 0
    
    def get_performance_stats(self) -> str:
        """Get performance statistics"""
        api_hz = 1000.0 / (time.time() - self._last_api_update) if self._last_api_update else 0
        sm_hz = 1000.0 / (time.time() - self._last_sm_update) if self._last_sm_update else 0
        return f"API: {api_hz:.1f}Hz | SM: {sm_hz:.1f}Hz | Cars: {len(self._hybrid_cars)}"