"""Battle Tracker - Tracks battles between cars"""
from collections import defaultdict
from datetime import datetime
from time import monotonic
from threading import Lock
from typing import Dict, List, Optional
from dataclasses import dataclass, field

from models.race_car import RaceCar, adapt_to_race_car
from narrador_lmu.race_gap import car_gap, lap
from models.class_mapper import ClassMapper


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
    confirmed_lap: Optional[int] = None
    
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
    CROSSING_GRACE_SECONDS = 3.0
    
    def __init__(self, battle_threshold_seconds: float = 1.2):
        self._battles: Dict[int, Battle] = {}
        self._car_to_battle: Dict[int, int] = {}
        self._lock = Lock()
        self._crossings = {}
        self._battle_threshold = battle_threshold_seconds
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
        # Dashboard and director may refresh the same tracker concurrently.
        with self._lock:
            self._update(cars)

    def _update(self, cars):
        """Reconcile existing rivals before assigning the closest free neighbours."""
        groups = defaultdict(list)
        for raw in cars or ():
            if not getattr(raw, 'is_on_track', True):
                continue
            car = self._ensure_protocol_compliance(raw)
            category = ClassMapper.normalize(car.car_class_raw or "")
            if category not in ("Unknown", "PaceCar") and car.position > 0 and car.slot_id >= 0:
                groups[category].append(car)

        # A reversal between the same two drivers preserves their duel. A
        # replacement driver, class change or new class neighbour does not.
        prior = {self._identity(b): b for b in self._battles.values()}
        for battle in prior.values():
            battle.is_active = False
        old_crossings, self._crossings = self._crossings, {}
        self._battles, self._car_to_battle, self._pack_sizes = {}, {}, {}
        now = monotonic()
        pairs = []
        for category, group in groups.items():
            ordered = sorted(group, key=lambda car: car.position)
            pack = [ordered[0]]
            for ahead, behind in zip(ordered, ordered[1:]):
                valid = not (ahead.safe_get('under_yellow', False) or behind.safe_get('under_yellow', False))
                gap = car_gap(ahead, behind) or 0.0
                if not 0 < gap <= self._battle_threshold:
                    self._finish_pack(pack)
                    pack = []
                pack.append(behind)
                if not valid:
                    continue

                key = (category, frozenset(((ahead.slot_id, ahead.driver_name),
                                            (behind.slot_id, behind.driver_name))))
                battle = prior.get(key)
                pending = old_crossings.get(key)
                if pending and now <= pending[0]:
                    battle = pending[1]
                front, rear = ahead.safe_get('laps_completed', 0), behind.safe_get('laps_completed', 0)
                if (battle and lap(front) and lap(rear) and front == rear + 1
                        and rear == battle.confirmed_lap):
                    # Suppress the pair until both cross. Repeated polls must
                    # never extend this grace period or count another lap.
                    self._crossings[key] = pending or (now + self.CROSSING_GRACE_SECONDS, battle)
                    continue
                if not 0 < gap <= self._battle_threshold * 2:
                    continue
                if battle and (front not in (battle.confirmed_lap, battle.confirmed_lap + 1)
                               or (pending and front != battle.confirmed_lap + 1)):
                    battle = None
                if battle:
                    self._record(battle, gap, front)
                elif gap <= self._battle_threshold:
                    pairs.append((gap, ahead.slot_id, behind.slot_id, category, ahead, behind))

            self._finish_pack(pack)
        for gap, _, _, category, ahead, behind in sorted(pairs, key=lambda pair: pair[:3]):
            if ahead.slot_id in self._car_to_battle or behind.slot_id in self._car_to_battle:
                continue
            battle = Battle(ahead.slot_id, behind.slot_id, ahead.driver_name, behind.driver_name,
                            category, category)
            self._record(battle, gap, ahead.safe_get('laps_completed', 0))
        # Never resurrect an old pair if either driver found another rival.
        self._crossings = {k: v for k, v in self._crossings.items()
                           if v[1].car1_id not in self._car_to_battle
                           and v[1].car2_id not in self._car_to_battle}

    @staticmethod
    def _identity(battle):
        return (battle.car1_class, frozenset(((battle.car1_id, battle.car1_name),
                                             (battle.car2_id, battle.car2_name))))

    def _record(self, battle, gap, completed):
        intense = gap < 0.5
        if not intense:
            battle.laps_battling = 0
        elif battle.is_intense and completed != battle.confirmed_lap:
            battle.laps_battling += 1
        battle.confirmed_lap = completed
        battle.is_intense = intense
        battle.is_active = True
        battle.last_update = datetime.now()
        battle.gap_history.append(gap)
        del battle.gap_history[:-20]
        self._battles[battle.car1_id] = battle
        for slot in (battle.car1_id, battle.car2_id):
            self._car_to_battle[slot] = battle.car1_id

    def _finish_pack(self, pack):
        for member in pack:
            self._pack_sizes[member.slot_id] = len(pack)

    def get_pack_size(self, slot_id: int) -> int:
        """Return number of close sporting rivals including the car itself."""
        with self._lock:
            return self._pack_sizes.get(slot_id, 0)

    def _get_gap(self, car_a: RaceCar, car_b: RaceCar) -> float:
        if ClassMapper.normalize(car_a.car_class_raw or "") != ClassMapper.normalize(car_b.car_class_raw or ""):
            return 0.0
        return car_gap(car_a, car_b) or 0.0

    def get_battle_for_car(self, car_id: int) -> Optional[Battle]:
        """Get active battle involving a specific car"""
        with self._lock:
            battle = self._battles.get(self._car_to_battle.get(car_id))
            return battle if battle and battle.is_active else None

    def get_all_active_battles(self) -> List[Battle]:
        """Get all active battles"""
        with self._lock:
            return [b for b in self._battles.values() if b.is_active]

    def get_intense_battles(self) -> List[Battle]:
        """Get all intense battles"""
        return [b for b in self.get_all_active_battles() if b.is_intense]

    def __str__(self) -> str:
        battles = self.get_all_active_battles()
        intense = sum(b.is_intense for b in battles)
        return f"BattleTracker: {len(battles)} active, {intense} intense"
