"""Camera Type model"""
from dataclasses import dataclass
from typing import List


@dataclass
class CameraType:
    name: str
    description: str = ""
    priority: int = 0
    
    def __str__(self):
        return self.name
    
    def __eq__(self, other):
        if isinstance(other, str):
            return self.name == other
        if isinstance(other, CameraType):
            return (self.name == other.name
                    and self.description == other.description
                    and self.priority == other.priority)
        return NotImplemented


# Predefined cameras
class Cameras:
    CIRCUIT = CameraType("CIRCUITO", "Circuit View", 1)
    ONBOARD = CameraType("Piloto", "Pilot Camera", 2)
    PIT_STOP = CameraType("PITSTOP", "Pit Stop", 3)
    PARACHOQUES = CameraType("Parachoques", "Bumper Camera", 4)
    PERSECUCION = CameraType("Persecucion", "Chase Camera", 5)
    SWINGMAN = CameraType("SWINGMAN", "Swingman Broadcast", 6)  # Swingman camera
    
    ALL = [
        CIRCUIT, ONBOARD, PARACHOQUES, PERSECUCION, PIT_STOP, SWINGMAN
    ]
    
    @classmethod
    def get_all_names(cls) -> List[str]:
        return [c.name for c in cls.ALL]
    
    @classmethod
    def from_name(cls, name: str) -> CameraType:
        for cam in cls.ALL:
            if cam.name.upper() == name.upper():
                return cam
        return CameraType(name, name, 99)