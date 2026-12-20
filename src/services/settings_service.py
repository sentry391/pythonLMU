"""Settings Service"""
import copy
import json
import math
import os
import tempfile
from typing import List, Dict, Any
from dataclasses import dataclass
from loguru import logger


@dataclass
class ColumnConfig:
    header: str = ""
    width: float = 0
    display_index: int = -1


class SettingsService:
    """Service for managing application settings"""
    
    DEFAULT_SETTINGS = {
        "lmu_api_url": "http://localhost:6397",
        "lmu_ws_url": "ws://localhost:6398",
        "overlay_server_port": 8081,
        "overlay_server_host": "127.0.0.1",
        "autopilot_interval": 10,
        "autopilot_random_mode_interval": (8, 15),
        "class_filters": {
            "hypercar": True,
            "lmp2": True,
            "lmp3": True,
            "gt3": True,
            "gte": True
        },
        "banner_settings": {
            "title_size": 48,
            "message_size": 32,
            "duration": 10
        },
        "autopilot_mode": "AutoSession",
        "manual_replay_seconds": 10.0,
        "incident_severity_filter": [True, True, True, True],
        "incident_status_filter": 0,
        "standings_category": "All Classes",
        "training_recording_requested": False,
        "adaptive_learning_requested": False,
        "hybrid_review_requested": False,
        "narrator_requested": True,
        "director_driver_requested": False,
        "director_camera_requested": False,
        "autopilot_driver_interval": 10,
        "autopilot_camera_interval": 10,
        "autopilot_camera_cooldown": 8,
        "autopilot_enabled_classes": ["Hypercar", "LMP2", "LMP2_ELMS", "LMP3", "GTE", "GT3"],
        "autopilot_weights": {
            "battle": 1.0, "overtake": 1.0, "position": 1.0, "pace": 1.0,
            "storyline": 1.0, "cluster_bonus": 1.0, "trending": 1.0,
            "proximity": 1.0, "prediction": 1.0, "closing_laps": 1.0,
            "urgency": 1.0, "fuel": 1.0, "consistency": 1.0, "volatility": 1.0,
        },
        "autopilot_preferred_cars": [],
        # Driver autopilot cooldown / friction knobs (previously hardcoded).
        "autopilot_driver_cooldown_seconds": 40,
        "autopilot_driver_cooldown_intensity_threshold": 0.8,
        "autopilot_driver_enable_cooldown": True,
        "autopilot_driver_hard_exclude": True,
        # Camera autopilot knobs (previously hardcoded).
        "autopilot_camera_list": ["CIRCUITO", "Piloto", "SWINGMAN", "PITSTOP"],
        "autopilot_camera_roles": {
            "circuito": "CIRCUITO",
            "piloto": "Piloto",
            "swingman": "SWINGMAN",
            "pitstop": "PITSTOP",
        },
        "autopilot_camera_probabilities": {
            "battle_pilot_close_gap": 0.5,
            "battle_swingman_far_gap": 1.0,
            "battle_swingman_close": 25.0,
            "battle_swingman_far": 15.0,
            "incident_swingman": 70.0,
            "default_swingman": 10.0,
        },
    }
    
    def __init__(self, config_path: str = "config/settings.json"):
        self._config_path = config_path
        self._settings = copy.deepcopy(self.DEFAULT_SETTINGS)
        self._standings_columns: List[ColumnConfig] = []
        self._last_saved_json = None
        
    @classmethod
    def for_application(cls, mock=False, *, legacy_path="config/settings.json", profile_root=None):
        """Use a version-independent Windows profile; DEMO has its own file.

        Import only the explicitly selected installation's legacy settings.
        Never search other installations or overwrite the legacy file.
        """
        if profile_root is None:
            local = os.environ.get("LOCALAPPDATA")
            profile_root = os.path.join(local, "PythonLMU") if local else os.path.join(
                os.path.expanduser("~"), ".config", "PythonLMU")
        target = os.path.join(profile_root, "settings-demo.json" if mock else "settings.json")
        service = cls(target)
        if not mock and not os.path.exists(target) and os.path.isfile(legacy_path):
            legacy = cls(legacy_path)
            if legacy.load():
                service._settings = copy.deepcopy(legacy._settings)
                # A slot is a session-local identifier, not a persistent favourite.
                service._settings["autopilot_preferred_cars"] = []
                service.save()
        else:
            service.load()
        # Never restore a previous session's slot selection.
        service._settings["autopilot_preferred_cars"] = []
        return service

    def visual_preferences(self):
        seconds = self.get("manual_replay_seconds")
        if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or not math.isfinite(seconds):
            seconds = 10.0
        mask = self.get("incident_severity_filter")
        if not isinstance(mask, list) or len(mask) != 4 or any(type(v) is not bool for v in mask):
            mask = [True] * 4
        status = self.get("incident_status_filter")
        if type(status) is not int or status not in (0, 1, 2):
            status = 0
        category = self.get("standings_category")
        if category not in ("All Classes", "Hypercar", "LMP2", "LMP3", "LMGT3", "GTE"):
            category = "All Classes"
        return dict(manual_replay_seconds=max(1.0, min(60.0, float(seconds))),
                    incident_severity_filter=list(mask), incident_status_filter=status,
                    standings_category=category,
                    simple_mode=self.get("simple_mode") is True)

    @staticmethod
    def _merge_settings(defaults, overrides):
        """Preserve nested defaults and unknown user settings."""
        merged = copy.deepcopy(defaults)
        for key, value in overrides.items():
            if isinstance(merged.get(key), dict) and isinstance(value, dict):
                merged[key] = SettingsService._merge_settings(merged[key], value)
            else:
                merged[key] = copy.deepcopy(value)
        return merged

    def load(self):
        """Load settings from file"""
        try:
            if os.path.exists(self._config_path):
                with open(self._config_path, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    if not isinstance(loaded, dict):
                        raise ValueError("Settings root must be a JSON object")
                    self._settings = self._merge_settings(self.DEFAULT_SETTINGS, loaded)
                    self._last_saved_json = json.dumps(loaded, indent=2, ensure_ascii=False, sort_keys=True)
                logger.info(f"[Settings] Loaded from {self._config_path}")
                return True
            else:
                logger.info("[Settings] No config file, using defaults")
        except Exception as e:
            logger.warning(f"[Settings] Load error: {e}")
        return False
    
    def save(self):
        """Save settings to file"""
        temp_path = None
        try:
            payload = json.dumps(self._settings, indent=2, ensure_ascii=False, sort_keys=True)
            target = os.path.abspath(self._config_path)
            if payload == self._last_saved_json and os.path.isfile(target):
                return True
            directory = os.path.dirname(target)
            os.makedirs(directory, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=directory,
                prefix=".settings-", suffix=".tmp", delete=False
            ) as f:
                temp_path = f.name
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, target)
            temp_path = None
            self._last_saved_json = payload
            logger.info(f"[Settings] Saved to {self._config_path}")
            return True
        except Exception as e:
            logger.error(f"[Settings] Save error: {e}")
            return False
        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except OSError:
                    logger.warning(f"[Settings] Could not remove {temp_path}")
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get setting value"""
        return self._settings.get(key, default)
    
    def set(self, key: str, value: Any):
        """Set setting value"""
        self._settings[key] = value
    
    @property
    def lmu_api_url(self) -> str:
        return self._settings.get("lmu_api_url", "http://localhost:6397")
    
    @property
    def lmu_ws_url(self) -> str:
        return self._settings.get("lmu_ws_url", "ws://localhost:6398")
    
    @property
    def overlay_server_port(self) -> int:
        return self._settings.get("overlay_server_port", 8081)
    
    def get_standings_columns(self) -> List[ColumnConfig]:
        """Get standings column configurations"""
        return self._standings_columns
    
    def save_standings_columns(self, columns: List[ColumnConfig]):
        """Save standings column configurations"""
        self._standings_columns = columns
        self._settings["standings_columns"] = [
            {"header": c.header, "width": c.width, "displayIndex": c.display_index}
            for c in columns
        ]
        self.save()
    
    def get_class_filters(self) -> Dict[str, bool]:
        """Get class filter settings"""
        return self._settings.get("class_filters", {})
    
    def set_class_filter(self, car_class: str, enabled: bool):
        """Set class filter"""
        self._settings.setdefault("class_filters", {})[car_class.lower()] = enabled