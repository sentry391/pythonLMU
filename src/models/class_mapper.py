"""
Class Mapper for LMU Broadcasting

Centralized car class normalization, ordering, and mapping.
Eliminates duplication between RaceCar, DriverStanding, and other modules.
"""

from enum import IntEnum
from typing import Optional


class CarClassOrder(IntEnum):
    """Standard class order for LMU broadcasting (lower = faster class)."""
    PACE_CAR = 0
    HYPERCAR = 1
    LMP2_ELMS = 2
    LMP2 = 2
    LMP3 = 3
    GT3 = 4
    GTE = 5
    IC = 6
    UNKNOWN = 99


# WEC/IMSA class colors (hex RGB)
CLASS_COLORS = {
    "Hypercar": "#1a1a1a",    # Negro/Dark Gray
    "LMP2": "#00a651",        # Verde (WEC green)
    "LMP2_ELMS": "#00a651",    # Verde
    "LMP3": "#ff6600",        # Naranja (WEC orange)
    "GT3": "#ffcc00",        # Amarillo/Gold
    "GTE": "#0066cc",        # Azul (IMSA blue)
    "PaceCar": "#ffffff",     # Blanco
    "IC": "#a8b0ba",
    "UNKNOWN": "#888888",      # Gris
}


class ClassMapper:
    """
    Centralized car class mapping and normalization.
    
    Thread-safe singleton for consistent class handling across the codebase.
    """
    
    # All known class name variants mapped to canonical names
    _CLASS_ALIASES = {
        # Hypercar
        "hypercar": "Hypercar",
        "hyper": "Hypercar",
        "lmh": "Hypercar",
        "lmdh": "Hypercar",
        
        # LMP2
        "lmp2": "LMP2",
        "lmp2_elms": "LMP2_ELMS",
        "lmp2elms": "LMP2_ELMS",
        "lmp2 elms": "LMP2_ELMS",
        "oreca": "LMP2",
        "oreca07": "LMP2",
        "oreca 07": "LMP2",
        
        # LMP3
        "lmp3": "LMP3",
        "ligier": "LMP3",
        "duqueine": "LMP3",
        
        # GT3
        "gt3": "GT3",
        "gt3 evo": "GT3",
        "gt3evo": "GT3",
        "gt3 evo2": "GT3",
        "gt3 evo ii": "GT3",
        
        # GTE
        "gte": "GTE",
        "gte am": "GTE",
        "gtem": "GTE",
        "gt evo": "GTE",
        
        # Innovative Car (Garage 56)
        "ic": "IC",
        "innovative car": "IC",
        "innovative": "IC",
        "garage 56": "IC",
        "garage56": "IC",
        
        # Pace Car
        "pacecar": "PaceCar",
        "pace car": "PaceCar",
        "safety car": "PaceCar",
        "safetycar": "PaceCar",
    }
    
    # Fuel capacity by class (liters)
    _FUEL_CAPACITY = {
        "Hypercar": 105.0,    # Hybrid, less fuel needed
        "LMP2_ELMS": 110.0,
        "LMP2": 110.0,
        "LMP3": 90.0,
        "GT3": 120.0,
        "GTE": 105.0,
        "PaceCar": 0.0,
        "Unknown": 120.0,     # Default fallback
    }
    
    @classmethod
    def normalize(cls, raw_class: str) -> str:
        """
        Normalize a raw class string to canonical form.
        
        Args:
            raw_class: Raw class string from API or shared memory
        
        Returns:
            Canonical class name
        """
        if not raw_class:
            return "Unknown"
        
        # Direct lookup
        if raw_class in cls._CLASS_ALIASES:
            return cls._CLASS_ALIASES[raw_class]
        
        # Case-insensitive lookup
        lower = raw_class.strip().lower()
        if lower in cls._CLASS_ALIASES:
            return cls._CLASS_ALIASES[lower]
        
        # Check if any alias is contained in the raw string
        for alias, canonical in cls._CLASS_ALIASES.items():
            if alias != "ic" and lower and (alias in lower or lower in alias):
                return canonical
        
        return "Unknown"
    
    @classmethod
    def get_order(cls, class_name: str) -> int:
        """
        Get ordering value for a class (lower = faster).
        
        Args:
            class_name: Canonical class name
        
        Returns:
            Integer order value
        """
        normalized = cls.normalize(class_name)
        upper = normalized.upper()
        # Handle PaceCar -> PACE_CAR enum mapping
        enum_key = "PACE_CAR" if upper == "PACECAR" else upper
        return CarClassOrder[enum_key].value if enum_key in CarClassOrder.__members__ else CarClassOrder.UNKNOWN.value
    
    @classmethod
    def get_fuel_capacity(cls, class_name: str) -> float:
        """
        Get fuel capacity for a class.
        
        Args:
            class_name: Canonical class name
        
        Returns:
            Fuel capacity in liters
        """
        normalized = cls.normalize(class_name)
        return cls._FUEL_CAPACITY.get(normalized, cls._FUEL_CAPACITY["Unknown"])
    
    @classmethod
    def is_hypercar(cls, class_name: str) -> bool:
        """Check if class is Hypercar (has hybrid system)."""
        return cls.normalize(class_name) == "Hypercar"
    
    @classmethod
    def is_prototype(cls, class_name: str) -> bool:
        """Check if class is a prototype (LMP)."""
        normalized = cls.normalize(class_name)
        return normalized in ("LMP2", "LMP2_ELMS", "LMP3")
    
    @classmethod
    def is_gt(cls, class_name: str) -> bool:
        """Check if class is a GT car."""
        normalized = cls.normalize(class_name)
        return normalized in ("GT3", "GTE")
    
    @classmethod
    def get_display_name(cls, class_name: str) -> str:
        """Get human-readable display name."""
        display_map = {
            "Hypercar": "Hypercar",
            "LMP2_ELMS": "LMP2 (ELMS)",
            "LMP2": "LMP2",
            "LMP3": "LMP3",
            "GT3": "GT3",
            "GTE": "GTE",
            "PaceCar": "Safety Car",
            "IC": "IC",
            "Unknown": "Unknown",
        }
        return display_map.get(cls.normalize(class_name), "Unknown")
    
    @classmethod
    def get_all_canonical(cls) -> list:
        """Get list of all canonical class names."""
        return ["Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GT3", "GTE", "IC", "PaceCar"]
    
    @classmethod
    def get_sorted_classes(cls) -> list:
        """Get classes sorted by speed order."""
        return ["Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GT3", "GTE", "IC", "PaceCar"]
    
    @classmethod
    def get_color(cls, class_name: str) -> str:
        """Get color hex code for a class.
        
        Args:
            class_name: Canonical class name
            
        Returns:
            Hex color string (e.g., "#00a651")
        """
        normalized = cls.normalize(class_name)
        return CLASS_COLORS.get(normalized, CLASS_COLORS["UNKNOWN"])
