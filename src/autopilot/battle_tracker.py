"""Battle Tracker - Tracks battles between cars"""
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Set, Union, TYPE_CHECKING
from dataclasses import dataclass, field
from loguru import logger

from models.race_car import RaceCar, RaceCarProtocol, adapt_to_race_car
from models.class_mapper import ClassMapper

if TYPE_CHECKING:
    from models.race_car import RaceCar


@dataclass
class Battle:
    """Represents a battle between two cars"""
    car1_id: int
    car2_id: int
    car1_name: str
    car2_name: str
    car1_class: str
    car2_class: str
    laps_battling: int = 0
    gap_history: List[float] = field(default_factory=list)
    is_intense: bool = False
    is_active: bool = True
    last_update: datetime = field(default_factory=datetime.now)
    
    @property
    def intensity_score(self) -> float:
        """Calculate intensity based on laps and gap"""
        score = 0.0
        
        if self.laps_battling >= 5:
            score += 0.3
        elif self.laps_battling >= 3:
            score += 0.2
        elif self.laps_battling >= 1:
            score += 0.1
        
        if self.gap_history:
            avg_gap = sum(self.gap_history) / len(self.gap_history)
            if avg_gap < 0.5:
                score += 0.4
            elif avg_gap < 1.0:
                score += 0.3
            elif avg_gap < 2.0:
                score += 0.15
        
        if len(self.gap_history) >= 6:
            recent = sum(self.gap_history[-3:]) / 3
            older = sum(self.gap_history[-6:-3]) / 3
            if recent < older - 0.3:
                score += 0.2
        
        return min(score, 1.0)
    
    @property
    def average_gap(self) -> float:
        if not self.gap_history:
            return 0.0
        return sum(self.gap_history) / len(self.gap_history)


class BattleTracker:
    """Tracks battles between cars in the race"""
    
    def __init__(self, battle_threshold_seconds: float = 1.2):
        self._battles: Dict[int, Battle] = {}
        self._car_to_battle: Dict[int, int] = {}
        self._lap_counter: int = 0
        self._battle_threshold = battle_threshold_seconds
        self._previous_positions: Dict[int, int] = {}
        self._pack_sizes: Dict[int, int] = {}
    
    def _ensure_protocol_compliance(self, car) -> 'RaceCar':
        """Ensure car conforms to RaceCarProtocol.
        
        Args:
            car: Input car object
            
        Returns:
            RaceCar or RaceCarAdapter that implements safe_get
        """
        if hasattr(car, 'safe_get'):
            return car
        return adapt_to_race_car(car)
    
    def update_battles(self, cars: List[RaceCar], car_metrics: Dict = None):
        """Update battles based on current car positions"""
        if not cars:
            self._battles.clear()
            self._car_to_battle.clear()
            self._previous_positions.clear()
            self._pack_sizes.clear()
            return
        
        # Filter to only cars on track - ignore cars in pits/garage
        cars = [c for c in cars if getattr(c, 'is_on_track', True)]
        
        if not cars:
            self._battles.clear()
            self._car_to_battle.clear()
            self._previous_positions.clear()
            self._pack_sizes.clear()
            return
        
        adapted_cars = [self._ensure_protocol_compliance(c) for c in cars]
        
        current_positions = {c.slot_id: c.position for c in adapted_cars}
        
        for car in adapted_cars:
            if car.slot_id not in self._previous_positions:
                self._previous_positions[car.slot_id] = car.position
        
        self._update_existing_battles(adapted_cars)
        self._remove_inactive_battles(adapted_cars)
        self._detect_new_battles(adapted_cars)
        self._update_pack_sizes(adapted_cars)
        
        self._previous_positions = current_positions
    
    def _detect_new_battles(self, cars: List[RaceCar]):
        """Detect new battles between adjacent cars"""
        groups = defaultdict(list)
        for car in cars:
            category = ClassMapper.normalize(car.car_class_raw or "")
            if category not in ("Unknown", "PaceCar") and car.position > 0:
                groups[category].append(car)

        # Match the closest sporting rivals first, even if a different
        # category sits between them in the overall classification.
        pairs = []
        for category, group in groups.items():
            ordered = sorted(group, key=lambda car: car.position)
            for ahead, behind in zip(ordered, ordered[1:]):
                gap = self._get_gap(ahead, behind)
                if 0 < gap < self._battle_threshold:
                    pairs.append((gap, ahead.slot_id, behind.slot_id, category, ahead, behind))
        for gap, _, _, category, car_a, car_b in sorted(pairs, key=lambda pair: pair[:3]):
            if car_a.slot_id in self._car_to_battle or car_b.slot_id in self._car_to_battle:
                continue
            battle = Battle(
                car1_id=car_a.slot_id,
                car2_id=car_b.slot_id,
                car1_name=car_a.driver_name,
                car2_name=car_b.driver_name,
                car1_class=category,
                car2_class=category,
                gap_history=[gap],
                is_intense=gap < 0.5,
            )
            self._battles[car_a.slot_id] = battle
            self._car_to_battle[car_a.slot_id] = car_a.slot_id
            self._car_to_battle[car_b.slot_id] = car_a.slot_id

    def _update_pack_sizes(self, cars: List[RaceCar]):
        """Track contiguous groups of close, same-class rivals."""
        self._pack_sizes.clear()
        groups = defaultdict(list)
        for car in cars:
            category = ClassMapper.normalize(car.car_class_raw or "")
            if category not in ("Unknown", "PaceCar") and car.position > 0:
                groups[category].append(car)
        for group in groups.values():
            ordered = sorted(group, key=lambda car: car.position)
            pack = []
            for car in ordered:
                if pack and not 0 < self._get_gap(pack[-1], car) < self._battle_threshold:
                    for member in pack:
                        self._pack_sizes[member.slot_id] = len(pack)
                    pack = []
                pack.append(car)
            for member in pack:
                self._pack_sizes[member.slot_id] = len(pack)

    def get_pack_size(self, slot_id: int) -> int:
        """Return number of close sporting rivals including the car itself."""
        return self._pack_sizes.get(slot_id, 0)

    def _update_existing_battles(self, cars: List[RaceCar]):
        """Update existing battles with new gap data"""
        cars_dict = {c.slot_id: c for c in cars}
        
        for car_id, battle in list(self._battles.items()):
            car1 = cars_dict.get(battle.car1_id)
            car2 = cars_dict.get(battle.car2_id)
            
            if car1 and car2:
                ahead, behind = sorted((car1, car2), key=lambda c: c.position)
                gap = self._get_gap(ahead, behind)
                if not 0 < gap <= self._battle_threshold * 2:
                    battle.is_active = False
                    continue
                battle.gap_history.append(gap)
                if len(battle.gap_history) > 20:
                    battle.gap_history.pop(0)
                
                battle.is_intense = gap < 0.5
                battle.last_update = datetime.now()
            else:
                battle.is_active = False
    
    def _remove_inactive_battles(self, cars: List[RaceCar]):
        """Remove battles that are no longer active"""
        active_car_ids = {c.slot_id for c in cars}
        
        for car_id in list(self._battles.keys()):
            battle = self._battles[car_id]
            if battle.car1_id not in active_car_ids or battle.car2_id not in active_car_ids:
                battle.is_active = False
            if not battle.is_active:
                self._battles.pop(car_id, None)
                self._car_to_battle.pop(battle.car1_id, None)
                self._car_to_battle.pop(battle.car2_id, None)
    
    def _get_gap(self, car_a: RaceCar, car_b: RaceCar) -> float:
        """Calculate gap between two cars"""
        if (ClassMapper.normalize(car_a.car_class_raw or "") !=
                ClassMapper.normalize(car_b.car_class_raw or "")):
            return 0.0
        if car_a.safe_get('laps_completed', 0) != car_b.safe_get('laps_completed', 0):
            return 0.0
        gap_ahead = car_a.safe_get('time_behind_leader', 0.0)
        gap_behind = car_b.safe_get('time_behind_leader', 0.0)
        
        gap = gap_behind - gap_ahead
        return max(0, gap) if gap < 999 else 0
    
    def increment_lap_counter(self):
        """Increment lap counter for battles"""
        self._lap_counter += 1
        for battle in self._battles.values():
            if battle.is_active and battle.is_intense:
                battle.laps_battling += 1
    
    def get_battle_for_car(self, car_id: int) -> Optional[Battle]:
        """Get active battle involving a specific car"""
        battle_id = self._car_to_battle.get(car_id)
        if battle_id in self._battles:
            battle = self._battles[battle_id]
            if battle.is_active:
                return battle
        return None
    
    def get_all_active_battles(self) -> List[Battle]:
        """Get all active battles"""
        return [b for b in self._battles.values() if b.is_active]
    
    def get_intense_battles(self) -> List[Battle]:
        """Get all intense battles"""
        return [b for b in self._battles.values() if b.is_active and b.is_intense]
    
    def __str__(self) -> str:
        active = len([b for b in self._battles.values() if b.is_active])
        intense = len(self.get_intense_battles())
        return f"BattleTracker: {active} active, {intense} intense"
