# Broadcasting System Architecture

## Overview

```
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                        LMU BROADCASTING SYSTEM                         │
├─────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐              │
│  │    UI      │───▶│   Main     │◀───▶│  Services  │              │
│  │  (PyQt)    │    │  Controller│    │  (Data)   │              │
│  └─────────────┘    └─────────────┘    └─────────────┘              │
│                           │                     │                    │
│                           ▼                     ▼                    │
│                    ┌─────────────┐    ┌─────────────┐              │
│                    │   Autopilot  │    │   Replay    │              │
│                    │  Drivers    │    │  System    │              │
│                    └─────────────┘    └─────────────┘              │
│                                                                      │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 1. Core Components

### 1.1 Models (`src/models/`)

| File | Purpose | Key Classes |
|------|---------|------------|
| `race_car.py` | Race car data model | `RaceCar`, `CarClass` |
| `session_info.py` | Session information | `SessionInfo` |
| `driver_standing.py` | Driver standings | `DriverStanding` |
| `scoring_data.py` | Scoring data | `ScoringData` |
| `standings_entry.py` | Standings entry | `StandingsEntry` |
| `camera_type.py` | Camera types | `CameraType` |
| `learning_data.py` | ML training data | `LearningData` |
| `hybrid_race_car.py` | Hybrid car model | `HybridRaceCar` |
| `base_mixins.py` | Shared mixins | - |
| `class_mapper.py` | Class mapping | `ClassMapper` |

### 1.2 Core (`src/core/`)

| File | Purpose | Key Classes |
|------|---------|------------|
| `event_bus.py` | Event system | `EventBus`, `EventType`, `Event` |
| `learning_engine.py` | ML learning | `LearningEngine` |
| `feature_extractor.py` | Feature extraction | `FeatureExtractor`, `RaceState` |
| `feedback_evaluator.py` | Feedback evaluation | `FeedbackEvaluator` |
| `metrics_dashboard.py` | Metrics display | `MetricsDashboard` |
| `ab_testing.py` | A/B testing | `ABTester` |
| `constants.py` | Constants | - |
| `__init__.py` | Core exports | - |

### 1.3 Data Flow

```
LMU Server/WebSocket
        │
        ▼
┌───────────────────┐
│  LMU Client       │◀──┌──────────────────┐
│  (lmu_client.py) │   │ Shared Memory    │
└───────────────────┘   │ (Optional)      │
        │              └──────────────────┘
        ▼
┌───────────────────┐
│  Race Data        │
│  Service         │
└───────────────────┘
        │
        ▼
┌───────────────────┐     ┌───────────────────┐
│  Driver Autopilot │────▶│ Camera Autopilot  │
└───────────────────┘     └───────────────────┘
        │                        │
        ▼                        ▼
┌───────────────────┐     ┌───────────────────┐
│  Replay Handler  │     │  UI / Overlays    │
└───────────────────┘     └───────────────────┘
```

---

## 2. Services (`src/services/`)

| File | Purpose | Public API |
|------|---------|------------|
| `lmu_client.py` | LMU server connection | `focus_driver()`, `is_replay_active()`, `get_session_info()` |
| `lmu_websocket_client.py` | WebSocket client | `connect()`, `disconnect()`, `send()` |
| `race_data_service.py` | Race data management | `get_cars()`, `get_car_by_slot()`, `update()` |
| `pinned_car_service.py` | Pinned car tracking | `pin_car()`, `unpin_car()`, `is_pinned` |
| `telemetry_data_service.py` | Telemetry data | `get_telemetry()`, `subscribe()` |
| `hybrid_data_service.py` | Hybrid data | `get_hybrid_data()` |
| `service_initializer.py` | Service factory | `initialize_services()` |
| `settings_service.py` | Settings management | `get_settings()`, `update()` |
| `driver_history_tracker.py` | Driver history | `get_history()`, `record()` |
| `auto_replay_controller.py` | Replay control | `start_replay()`, `stop_replay()` |
| `overlay_server_service.py` | Overlay server | `broadcast()`, `send_frame()` |
| `sharedmemory/lmu_shared_memory_reader.py` | Shared memory | `get_all_vehicle_telemetry()`, `check_impacts()` |

### Service Initialization Order

```python
# 1. Base services first
lmu_client = LmuClient()
race_data = RaceDataService(lmu_client)
pinned_car = PinnedCarService()

# 2. Optional services
shared_memory = SharedMemoryReader()  # Optional

# 3. Autopilots
driver_autopilot = DriverAutopilot(lmu_client, race_data, pinned_car)
camera_autopilot = CameraAutopilot(driver_autopilot)

# 4. Replay system
replay_handler = ReplayHandler(race_data, driver_autopilot)
incident_handler = IncidentHandler()
```

---

## 3. Autopilot System (`src/autopilot/`)

### 3.1 Driver Autopilot

```
┌─────────────────────────────────────────────────────────────┐
│                DRIVER AUTOPILOT                           │
├─────────────────────────────────────────────────────────────┤
│  Input:                                                  │
│  - Race data (positions, lap times, gaps)                │
│  - Session info (phase, laps, FCY)                       │
│  - User pinned car                                       │
│                                                         │
│  Processing:                                            │
│  1. Filter cars (remove no driver)                       │
│  2. Phase calculation (race phase weights)             │
│  3. Battle tracking (intensity scores)                  │
│  4. Overtake predictions                                │
│  5. Class compensation                                  │
│  6. Scoring (vectorized or heuristic)                  │
│  7. ML/LSTM (optional)                                  │
│                                                         │
│  Output:                                                │
│  - Focus: slot_id to broadcast                           │
│  - Events: FOCUS_CHANGED, DRIVER_AUTOPILOT_STARTED        │
└─────────────────────────────────────────────────────────────┘
```

| File | Purpose |
|------|---------|
| `driver_autopilot.py` | Main driver selection logic |
| `driver_autopilot_core.py` | Base class for driver autopilots |
| `vectorized_scorer.py` | NumPy-based scoring |
| `race_phase_calculator.py` | Race phase detection |
| `battle_tracker.py` | Battle intensity tracking |
| `overtake_predictor.py` | Overtake predictions |
| `class_focus_tracker.py` | Class compensation |
| `autopilot_settings.py` | Autopilot configuration |
| `race_data_buffer.py` | Local data buffer |

### 3.2 ML/LSTM Components

| File | Purpose |
|------|---------|
| `lstm_predictor.py` | LSTM prediction model |
| `lstm_integrator.py` | LSTM integration |
| `lstm_data_collector.py` | Training data collection |
| `hybrid_decision.py` | Hybrid decision system |
| `adaptive_weights.py` | Adaptive weights |
| `markov_spectator.py` | Markov spectator model |

### 3.3 Scoring Algorithm

```python
def calculate_score(car):
    score = 50.0
    
    # Position weight
    score += position_score * weights.position * 10
    
    # Proximity weight
    score += proximity_score * weights.proximity * 10
    
    # Battle weight
    score += battle_intensity * weights.battle * 20
    
    # Overtake prediction
    if overtake_imminent:
        score += 20 * likelihood
    
    # Class compensation
    score += class_adjustment * 10
    
    # Focus time adjustment
    if focus_time < 5:
        score *= 0.6  # Penalize rapid switches
    elif focus_time > 40:
        score *= 1.2  # Boost after cooldown
    
    # Pitting penalty
    if car.pitting:
        score -= 30
    
    # Stopped car penalty
    if car.speed <= 0:
        score -= 200
    
    return clamp(score, 0, 100)
```

---

## 4. Replay System (`src/replays/`)

```
┌─────────────────────────────────────────────────────────────┐
│                  REPLAY SYSTEM                            │
├─────────────────────────────────────────────────────────────┤
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐  │
│  │ ReplayManager│──▶│ LmuReplay    │──▶│ Game (REST) │  │
│  │ (incidents/) │   │ Controller   │   │             │  │
│  └──────────────┘   └──────────────┘   └──────────────┘  │
│        │                                        │           │
│        ▼                                        ▼           │
│  ┌──────────────┐                      ┌──────────────┐  │
│  │ Incident     │                      │ Incident     │  │
│  │ Queue (FIFO) │                      │ Engine       │  │
│  └──────────────┘                      └──────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

| File | Purpose |
|------|---------|
| `incidents/replay_manager.py` | Replay state machine (priority queue) |
| `incidents/incident_detector.py` | Incident detection engine |
| `services/lmu_replay_controller.py` | REST adapter to the game replay |
| `replays/auto_replay_manager.py` | Headless autoreplay queue |

### 4.1 Replay Types

1. **Instant Replay** - Quick replays of recent action
2. **Test Replay** - Pre-built replay sequences
3. **Incident Replay** - Auto-triggered on incidents

---

## 5. Event System

### 5.1 Event Types

```python
class EventType(Enum):
    # Driver Autopilot
    DRIVER_AUTOPILOT_STARTED = "driver_autopilot_started"
    DRIVER_AUTOPILOT_STOPPED = "driver_autopilot_stopped"
    FOCUS_CHANGED = "focus_changed"
    
    # Camera
    CAMERA_AUTOPILOT_STARTED = "camera_autopilot_started"
    CAMERA_AUTOPILOT_STOPPED = "camera_autopilot_stopped"
    CAMERA_CHANGED = "camera_changed"
    
    # Replay
    REPLAY_STARTED = "replay_started"
    REPLAY_STOPPED = "replay_stopped"
    REPLAY_QUEUE_ADDED = "replay_queue_added"
    
    # Incidents
    INCIDENT_DETECTED = "incident_detected"
    ACCIDENT_DETECTED = "accident_detected"
    
    # Game
    SESSION_STARTED = "session_started"
    SESSION_STOPPED = "session_stopped"
    RACE_START = "race_start"
    RACE_END = "race_end"
    FCY_STARTED = "fcy_started"
    FCY_ENDED = "fcy_ended"
```

### 5.2 Event Flow

```
Autopilot detects event
        │
        ▼
┌───────────────────┐
│   EventBus       │
│   .publish()    │
└───────────────────┘
        │
    ┌───┴───┐
    │       │
    ▼       ▼
UI Layer   Services
          (Handlers)
```

---

## 6. Configuration

### 6.1 Autopilot Modes

```python
class AutopilotMode(Enum):
    BALANCED = "balanced"        # Default
    AGGRESSIVE = "aggressive"    # Faster switches
    CONSERVATIVE = "conservative"  # Fewer switches
    FOCUS_ON_LEADER = "focus_on_leader"
    FOCUS_ON_BATTLE = "focus_on_battle"
```

### 6.2 Settings

```python
autopilot_settings = {
    "interval": 10,              # Seconds between decisions
    "cooldown_seconds": 40,       # Minimum focus time
    "intensity_threshold": 0.8,   # Battle intensity for replay
    "hard_exclude": True,           # Hard exclude recently focused
    "random_mode": False,           # Random selection
    "learning_enabled": True,       # ML enabled
    "ml_confidence_threshold": 0.2  # ML confidence threshold
}
```

---

## 7. Shared Memory (Optional)

```
┌─────────────────────────────────────────┐
│        SHARED MEMORY READER            │
├─────────────────────────────────────────┤
│  Reads from:                          │
│  - Vehicle Telemetry (speed, g-forces) │
│  - Vehicle Scoring (positions, times) │
│  - Impacts (collision detection)      │
└─────────────────────────────────────────┘
                  │
                  ▼
        Enriches car data with
        telemetry attributes
                  │
                  ▼
        Incident detection enhanced
```

---

## 8. File Structure Summary

```
src/
├── main.py                    # Main entry point
├── main_autonomous.py         # Autonomous mode entry
├── autopilot/
│   ├── driver_autopilot.py    # Main driver selection
│   ├── driver_autopilot_core.py
│   ├── camera_autopilot.py  # Camera control
│   ├── vectorized_scorer.py # NumPy scoring
│   ├── race_phase_calculator.py
│   ├── battle_tracker.py
│   ├── overtake_predictor.py
│   ├── class_focus_tracker.py
│   ├── lstm_predictor.py    # ML prediction
│   ├── lstm_integrator.py
│   ├── lstm_data_collector.py
│   └── autopilot_settings.py
├── core/
│   ├── event_bus.py         # Event system
│   ├── learning_engine.py # ML engine
│   ├── feature_extractor.py
│   ├── feedback_evaluator.py
│   └── metrics_dashboard.py
├── models/
│   ├── race_car.py
│   ├── session_info.py
│   └── ... (other models) (`Incident`/`IncidentType` live in `incidents/models.py`)
├── services/
│   ├── lmu_client.py
│   ├── race_data_service.py
│   ├── pinned_car_service.py
│   └── ... (other services)
├── replays/
│   ├── replay_handler.py
│   ├── incident_handler.py
│   └── ... (replay components)
└── sharedmemory/
    └── lmu_shared_memory_reader.py
```

---

## 9. Start-up Sequence

```python
def initialize():
    # 1. Create client
    client = LmuClient()
    
    # 2. Initialize services
    race_data = RaceDataService(client)
    pinned_car = PinnedCarService()
    
    # 3. Create autopilots
    driver_autopilot = DriverAutopilot(
        client, race_data, pinned_car,
        interval=10, learning_enabled=True
    )
    camera_autopilot = CameraAutopilot(driver_autopilot)
    
    # 4. Create replay handlers
    replay_handler = ReplayHandler(race_data, driver_autopilot)
    incident_handler = IncidentHandler()
    
    # 5. Start everything
    driver_autopilot.start()
    camera_autopilot.start()
    
    # 6. Set up event handlers
    event_bus.subscribe(EventType.FOCUS_CHANGED, on_focus_changed)
```

---

## 10. Key Dependencies

```
# External
- PyQt6 / PyQt5     # UI framework
- requests        # HTTP client
- websocket-client # WebSocket
- numpy           # Numerical computing
- torch           # ML/PyTorch
- loguru          # Logging

# Internal (LMU)
- lmu_client.py   # LMU server
- race_car.py    # Data models
- event_bus.py  # Event system
```

---

*Document generated: April 2026*
*System Version: LMU Broadcasting v2.x*