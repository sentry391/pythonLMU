"""Service initializer - Centralizes service creation for main.py"""
import os
from loguru import logger

from services.lmu_client import LmuClient
from services.mock_lmu_client import MockLmuClient
from services.race_data_service import RaceDataService
from services.telemetry_data_service import TelemetryDataService
from services.pinned_car_service import PinnedCarService
from services.driver_history_tracker import DriverHistoryTracker
from services.hybrid_data_service import HybridDataService
from services.overlay_server_service import OverlayServerService
from services.settings_service import SettingsService
from replays.replay_events_store import ReplayEventsStore
from sharedmemory.lmu_shared_memory_reader import LMUSharedMemoryReader, MockSharedMemoryReader


class ServiceInitializer:
    """Centralizes initialization of all services"""
    
    @staticmethod
    def create_services(use_mock: bool = False):
        """
        Create all services needed by the application.

        Args:
            use_mock: If True, use demo data (no LMU needed).

        Returns:
            dict: Dictionary with all created services
            
        Raises:
            RuntimeError: If a critical service fails to initialize
        """
        try:
            # LMU Client
            api_url = os.getenv("LMU_API_URL", "http://localhost:6397")
            client = MockLmuClient() if use_mock else LmuClient(base_url=api_url)
            
            # Core services
            race_data = RaceDataService(client)
            
            # Single shared shared-memory reader for all consumers.
            # Sharing avoids duplicate impact detection (each reader keeps its own cooldown state).
            shared_mem_reader = MockSharedMemoryReader() if use_mock else LMUSharedMemoryReader()
            telemetry = TelemetryDataService(shared_memory_reader=shared_mem_reader, use_mock=use_mock)
            pinned_car = PinnedCarService()
            history_tracker = DriverHistoryTracker()
            
            # Hybrid service
            hybrid_data = HybridDataService(race_data, shared_memory_reader=shared_mem_reader)
            
            # Create SettingsService instance
            settings = SettingsService.for_application(mock=use_mock)
            
            # Overlay server (localhost by default; configurable for LAN use)
            replay_events = ReplayEventsStore()
            overlay_server = OverlayServerService(
                port=settings.overlay_server_port,
                events_store=replay_events,
                client=client,
                host=settings.get("overlay_server_host", "127.0.0.1"),
            )
            
            return {
                'client': client,
                'race_data': race_data,
                'telemetry': telemetry,
                'pinned_car': pinned_car,
                'history_tracker': history_tracker,
                'hybrid_data': hybrid_data,
                'replay_events': replay_events,
                'overlay_server': overlay_server,
                'settings': settings
            }
        except Exception as e:
            logger.error(f"[ServiceInitializer] Failed to create services: {e}")
            raise RuntimeError(f"Service initialization failed: {e}")
    
    @staticmethod
    def create_autopilots(client, race_data, pinned_car, driver_history=None, use_ml=True):
        """
        Create autopilot instances.
        
        Args:
            client: LmuClient instance
            race_data: RaceDataService instance
            pinned_car: PinnedCarService instance
            driver_history: Optional DriverHistoryTracker
            use_ml: Whether to enable ML
            
        Returns:
            tuple: (driver_autopilot, camera_autopilot)
        """
        from autopilot.driver_autopilot import DriverAutopilot
        from autopilot.camera_autopilot import CameraAutopilot
        
        use_ml = use_ml and os.getenv("LMU_USE_ML", "true").lower() == "true"
        
        logger.info(f"[ServiceInitializer] Creating DriverAutopilot with ML={use_ml}")
        driver_autopilot = DriverAutopilot(
            client, race_data, pinned_car,
            interval=10, use_enhanced=True, learning_enabled=use_ml
        )
        
        logger.info(f"[ServiceInitializer] Creating CameraAutopilot with ML={use_ml}")
        camera_autopilot = CameraAutopilot(
            client, race_data, driver_autopilot,
            switch_interval=15, learning_enabled=use_ml
        )
        
        return driver_autopilot, camera_autopilot


# Convenience function
def init_services():
    """Quick initialization function."""
    return ServiceInitializer.create_services()