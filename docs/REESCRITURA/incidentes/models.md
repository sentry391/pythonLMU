# Models (`incidents/models.py`)

## Propósito
Tipos de datos del motor de incidentes: enums (Category, DriverStatus,
IncidentType, SurfaceType, Severity, CameraType, AutopilotMode, RacePhase,
ReplayState), dataclasses equivalentes a los structs C++ (`Vector3` con normas,
`WheelTelemetry`, `DriverInfo` completo de shared memory, `TelemetrySnapshot`,
`Incident`, `ReplayConfig`, `GameState`) y helpers (`length`, `length_sq`,
`accident_shown`). Es un *port* de `data/types.h`.

## Rol en el sistema
- Lo consumen TODOS los módulos de `incidents` (detectors, classifier, score
  engine, multi-car, car_history, replay_manager, incident_detector).
- Se ejecuta de forma pasiva; no tiene lógica de ejecución salvo los helpers.
- Depende de: stdlib (`math`, `dataclasses`, `enum`, `typing`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `Category` | Categoría de coche (HYPERCAR=0 … LMGTE=4, UNKNOWN=5). |
| `DriverStatus` | Estado del piloto (RUNNING=0, PIT=1, DNF=2, DSQ=3, UNKNOWN=4). |
| `IncidentType` | Tipos de incidente (ACCIDENT=0 … STOPPED=16, UNKNOWN=17). |
| `SurfaceType` | Superficie de la rueda (DRY=0 … SPECIAL=6, UNKNOWN=255). |
| `Severity` | Gravedad (LIGHT=0, MODERATE=1, SEVERE=2, CRITICAL=3). |
| `CameraType` | Cámaras (TV1=0 … PITSTOP=8, UNKNOWN=9). |
| `AutopilotMode` | Modos de autopiloto (BALANCED=0 … CUSTOM=4). |
| `RacePhase` | Fase de carrera (COUNTDOWN=0 … FINISH=4, UNKNOWN=5). |
| `Vector3` | Vector 3D con `__sub__`. |
| `WheelTelemetry` | Presión, temperatura (3), desgaste de una rueda. |
| `DriverInfo` | Todos los datos de un piloto/coche por frame (REST + shared memory + telemetría nativa). |
| `TelemetrySnapshot` | Captura de inputs y velocidades de rueda. |
| `Incident` | Incidente consolidado (id, type, severity, driver, time, score, replay_priority, world_pos, modifiers, ...). |
| `ReplayState` | Estados del ReplayManager (IDLE=0 … COOLDOWN=7). |
| `ReplayConfig` | Configuración del replay automático. |
| `GameState` | Estado completo por frame (drivers, incidentes nuevos, tiempo, fase, flags). |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `Vector3.__sub__(other)` | Resta vector (componente a componente). | `other: Vector3` | `Vector3` |
| `length_sq(v)` | Norma al cuadrado. | `v: Vector3` | `float` |
| `length(v)` | Norma euclídea. | `v: Vector3` | `float` |
| `accident_shown(cfg, severity)` | ¿Debe mostrarse/reproducirse un accidente según su severidad? | `cfg: ReplayConfig, severity: Severity` | `bool` |

## Funciones esenciales (explicación detallada)

### `accident_shown(cfg, severity)`
- **Qué hace**: decide si un accidente de una severidad está habilitado por
  configuración.
- **Algoritmo**: LIGHT → `cfg.show_accident_light`; MODERATE →
  `cfg.show_accident_medium`; SEVERE → `cfg.show_accident_strong`; CRITICAL →
  `cfg.show_accident_very_strong`; otro → `True`.
- **Por qué es imprescindible**: permite al operador ocultar/reproducir solo
  ciertas severidades sin tocar código.
- **Efectos secundarios**: ninguno.

### Dataclasses clave
- **`Incident`**: campos `id`, `type` (primario), `severity`, `driver_id`,
  `game_time`, `description`, `location`, `magnitude`, `active`,
  `involved_drivers` (lista), `telemetry_snapshot`, `impact_vector`, `score`,
  `replay_priority`, `world_pos`, `modifiers` (lista de `IncidentType`,
  secundarios que acompañan al primario).
- **`ReplayConfig`**: `enabled=True`, `auto_replay_enabled=True`,
  `show_accident_light/medium/strong/very_strong=True`, `cooldown_seconds=12.0`,
  `delay_seconds=1.0`, `duration_seconds=10.0`, `offset_seconds=5.0`,
  `max_queue_size=5`, `max_replay_depth=3600.0`.
- **`GameState`**: `drivers` (lista `DriverInfo`), `new_incidents`,
  `game_time`, `session_time_remaining`, `session_laps`, `game_phase`,
  `track_name`, `session`, `weather`, flags de banderas (yellow / FCY /
  safety car / lluvia), temperaturas, `race_phase`, y `slot_resets` → ids de
  drivers cuyo slot cambió de ocupante (los consumidores DEBEN limpiar su estado
  para esos ids).
- **`DriverInfo`**: incluye datos de REST (posición, tiempos, gaps, laps,
  pitting, `is_pitting`, `pit_stops`), datos extendidos de shared memory
  (`fuel_liters`, `battery_percent`, `penalty_*`, `cuts*`, campos de impacto
  `last_impact_magnitude/et`, `has_impact`, `damage_*_impact`, `rpm`, `gear`),
  telemetría nativa (brake/throttle/steer inputs, `yaw_rate`, g-forces,
  `wheel_speed_*`, `is_control_underway`), datos oficiales LMU `TelemInfoV01`
  (listas de 4: `wheel_surface`, `wheel_flat`, `wheel_detached`,
  `wheel_rotation`, `wheel_brake_pressure`, `wheel_long_patch_vel`,
  `wheel_lat_patch_vel`, `wheels`), y campos de colisión (8 `dent_severity`,
  `has_detached_parts`, `last_impact_pos`, `world_pos`, `local_vel`/
  `local_accel`/`local_rot`/`local_rot_accel`, `yaw`/`pitch`/`roll`,
  `under_yellow`, `speed_limiter_active`, `in_garage_stall`, `pit_state`,
  `control_type`, `is_pace_car`).

## Constantes / config relevante
- Valores numéricos de los enums vistos arriba.
- `ReplayConfig` default (ver arriba).
- `GameState.slot_resets`: vacío por defecto (lista).

## Notas para la reescritura
- Solo stdlib; los enums son `IntEnum` (comparables/ordenables numéricamente),
  las "clases" son `@dataclass` con `default_factory` para las listas (evita
  campo mutable compartido).
- `Vector3` implementa `__sub__` pero NO la suma ni la multiplicación; las normas
  son funciones de módulo.
- En otros lenguajes: los `IntEnum` equivalen a `enum` tipado con valor implícito
  u ordered enums; `DriverInfo` puede partirse en subtipos (REST / SHM / telemetry)
  para no arrastrar 60+ campos en todo el pipeline.
- Los `# Incident Score Engine v2` y `# Primary-event pipeline` comentarios del
  código señalan partes evolucionadas a mantener.

## Advertencias / puntos de riesgo
- Listas con `default_factory` son obligatorias: un `List[int] = []` como default
  compartiría la misma lista entre instancias.
- `IncidentType` tiene tipos definidos (DNF=1, DSQ=2, PENALTY=3, PIT_STOP=4,
  FLAG=5, ...) que el clasificador nunca emite; son residuales del sistema C++.
- `Severity` es numérico, por lo que comparaciones `>=` funcionan (LIGHT <
  MODERATE < SEVERE < CRITICAL).
- `game_phase` es un `int` crudo (0-9 de `ScoringInfoV01::mGamePhase`), mientras
  `race_phase` es el enum `RacePhase` (COUNTDOWN/START/MID_RACE/...): no
  confundirlos (el pipeline usa `game_phase == 5` como bandera verde).

→ Volver al [índice](README.md)