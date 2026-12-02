"""Class Focus Tracker - Tracks focus time per class and compensates"""
from dataclasses import dataclass
from typing import Dict, Optional, List
from datetime import datetime
from loguru import logger


@dataclass
class ClassFocusData:
    """Data for tracking focus time per class"""
    car_class: str
    focus_time_seconds: float = 0.0
    accumulated_seconds: float = 0.0  # Total completed focus time
    adjustment: float = 0.0
    freeze_accumulation: bool = False


class ClassFocusTracker:
    """Tracks how long each class has been focused on and compensates"""
    
    STANDARD_CLASSES = ["Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GTE", "GT3"]
    
    def __init__(self):
        self._class_focus_times: Dict[str, ClassFocusData] = {}
        self._currently_focused_class: Optional[str] = None
        self._penalty_per_1s = -0.01
        self._compensation_per_800ms = 0.01
        self._max_penalty = -0.15
        self._max_compensation = 0.25
        self._reset_percentage = 0.30
        
        self._initialize_default_classes()
    
    def _initialize_default_classes(self):
        """Initialize default classes"""
        for car_class in self.STANDARD_CLASSES:
            self._class_focus_times[car_class] = ClassFocusData(car_class)
        logger.info(f"[ClassFocusTracker] Initialized with classes: {self.STANDARD_CLASSES}")
    
    def _normalize_class_name(self, car_class: str) -> str:
        """
        Normalize class name to standard format.
        
        Converts any variation to standard class name:
        """
        if not car_class:
            return "Unknown"
        
        class_str = car_class.upper().strip()
        
        mapping = {
            # Hypercar
            "HYPERCAR": "Hypercar",
            "HYPERC": "Hypercar",
            "HYPER": "Hypercar",
            "LMUHYPERCAR": "Hypercar",
            # LMP2 ELMS
            "LMP2_ELMS": "LMP2_ELMS",
            "ELMS": "LMP2_ELMS",
            # LMP2
            "LMP2": "LMP2",
            "LMULMP2": "LMP2",
            # LMP3
            "LMP3": "LMP3",
            "LMULMP3": "LMP3",
            # GTE (PRO)
            "GTE": "GTE",
            "LMUGTE": "GTE",
            "GTE_PRO": "GTE",
            # GT3 (PRO/AM)
            "GT3": "GT3",
            "GT3PRO": "GT3",
            "GT3PROAM": "GT3",
            "LMUGT3": "GT3",
        }
        
        # Buscar coincidencia exacta o parcial
        for key, value in mapping.items():
            if key in class_str:
                return value
        
        # Si no se encontró, devolver el original capitalizado
        result = car_class.capitalize() if car_class else "Unknown"
        return result
    
    def register_class(self, car_class: str):
        """Register a new class"""
        if not car_class:
            return
        
        normalized = self._normalize_class_name(car_class)
        
        # Solo registrar si es una clase estándar
        if normalized in self.STANDARD_CLASSES:
            if normalized not in self._class_focus_times:
                self._class_focus_times[normalized] = ClassFocusData(normalized)
                logger.info(f"[ClassFocusTracker] Registered new class: {normalized}")
        else:
            logger.debug(f"[ClassFocusTracker] Skipping non-standard class: {normalized}")
    
    def register_classes(self, classes: List[str]):
        """Register multiple classes"""
        for car_class in classes:
            self.register_class(car_class)
    
    def on_focus_changed(self, new_class: str, previous_class: Optional[str]):
        """Called when focus changes to a new car"""
        previous = self._currently_focused_class
        if previous in self._class_focus_times:
            data = self._class_focus_times[previous]
            data.accumulated_seconds += data.focus_time_seconds
            data.focus_time_seconds = 0.0
        if not new_class:
            self._currently_focused_class = None
            return
        
        normalized_new = self._normalize_class_name(new_class)
        
        # Solo procesar clases estándar
        if normalized_new not in self.STANDARD_CLASSES:
            logger.debug(f"[ClassFocusTracker] Ignoring non-standard class: {normalized_new}")
            self._currently_focused_class = None
            return
        
        self._currently_focused_class = normalized_new
        logger.info(f"[ClassFocusTracker] Now focusing on class: {normalized_new}")
    
    def freeze_accumulation(self, car_class: str):
        """Freeze accumulation for a class (e.g., during FCY)"""
        if not car_class:
            return
        
        normalized = self._normalize_class_name(car_class)
        if normalized in self._class_focus_times:
            self._class_focus_times[normalized].freeze_accumulation = True
            logger.info(f"[ClassFocusTracker] Frozen accumulation for {normalized}")
    
    def unfreeze_accumulation(self, car_class: str):
        """Unfreeze accumulation for a class"""
        if not car_class:
            return
        
        normalized = self._normalize_class_name(car_class)
        if normalized in self._class_focus_times:
            self._class_focus_times[normalized].freeze_accumulation = False
            logger.info(f"[ClassFocusTracker] Unfrozen accumulation for {normalized}")
    
    def update_compensations(self, classes: List[str], delta_seconds: float):
        """
        Update focus time and calculate compensations.
        
        Args:
            classes: List of all car classes present in the race
            delta_seconds: Time elapsed since last update
        """
        # Asegurar que todas las clases presentes están registradas
        for car_class in classes:
            normalized = self._normalize_class_name(car_class)
            if normalized in self.STANDARD_CLASSES and normalized not in self._class_focus_times:
                self.register_class(normalized)
        
        present = {self._normalize_class_name(name) for name in classes}
        delta_seconds = max(0.0, delta_seconds)
        # Actualizar compensación para cada clase estándar
        for normalized, data in self._class_focus_times.items():
            # Solo aplicar si no está congelado
            if normalized not in present or data.freeze_accumulation:
                continue
            
            # Si está enfocado: penalty (baja)
            if normalized == self._currently_focused_class:
                data.focus_time_seconds += delta_seconds
                data.adjustment += delta_seconds * self._penalty_per_1s
            else:
                # Si NO está enfocado: compensation (sube)
                compensation_intervals = delta_seconds / 0.8
                compensation_gain = compensation_intervals * self._compensation_per_800ms
                data.adjustment += compensation_gain
            
            # Limitar dentro de rangos
            data.adjustment = max(self._max_penalty, min(self._max_compensation, data.adjustment))
    
    def get_adjustment(self, car_class: str) -> float:
        """Get compensation adjustment for a class"""
        if not car_class:
            return 0.0
        
        normalized = self._normalize_class_name(car_class)
        if normalized in self._class_focus_times:
            return self._class_focus_times[normalized].adjustment
        return 0.0
    
    def get_debug_info(self) -> str:
        """Get debug info"""
        lines = ["=" * 50, "ClassFocusTracker Status", "=" * 50]
        
        # Mostrar todas las clases con sus valores
        for name, data in self._class_focus_times.items():
            marker = " 👉 FOCUSED" if name == self._currently_focused_class else ""
            frozen = " [FROZEN]" if data.freeze_accumulation else ""
            lines.append(f"  {name:12}{marker}{frozen}: focus={data.focus_time_seconds:6.1f}s, adj={data.adjustment:+.3f}")
        
        return "\n".join(lines)
    
    def get_all_adjustments(self) -> Dict[str, float]:
        """Get all class adjustments"""
        return {
            name: data.adjustment 
            for name, data in self._class_focus_times.items()
        }
    
    def get_focus_percentages(self) -> Dict[str, float]:
        """Get focus time percentages for each class"""
        total_focus_time = sum(data.focus_time_seconds + data.accumulated_seconds for data in self._class_focus_times.values())
        if total_focus_time == 0:
            return {name: 0.0 for name in self._class_focus_times}
        
        return {
            name: ((data.focus_time_seconds + data.accumulated_seconds) / total_focus_time) * 100
            for name, data in self._class_focus_times.items()
        }
    
    def reset(self):
        """Reset all tracking data"""
        for data in self._class_focus_times.values():
            data.focus_time_seconds = 0.0
            data.accumulated_seconds = 0.0
            data.adjustment = 0.0
            data.freeze_accumulation = False
        self._currently_focused_class = None
        logger.info("[ClassFocusTracker] Reset all tracking data")
    
    def get_summary(self) -> str:
        """Get a human-readable summary"""
        lines = ["📊 Class Focus Summary:"]
        lines.append("-" * 40)
        
        adjustments = self.get_all_adjustments()
        percentages = self.get_focus_percentages()
        
        for class_name in self.STANDARD_CLASSES:
            adj = adjustments.get(class_name, 0.0)
            pct = percentages.get(class_name, 0.0)
            marker = "⭐" if class_name == self._currently_focused_class else "  "
            lines.append(f"{marker} {class_name:12}: {pct:5.1f}% focus | adjustment: {adj:+.3f}")
        
        return "\n".join(lines)