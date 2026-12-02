# Detectors (`incidents/detectors.py`)

## Propósito
Los 9 detectores de incidentes. Cada detector es independiente y responsable de
exactamente un concepto: impact, contact, surface (off-track), sudden stop
(fuente de ACCIDENT), spin, damage, stopped, mechanical y wheel-lock. Siguen la
interfaz C++ `IDetector`: `detect(driver_id, current, history, state) -> Optional[Incident]`.
Son un *port* de las clases detector de C++ de broadcast.

## Rol en el sistema
- Los consume `IncidentDetector` (los registra en orden e invoca `detect()` y
  `reset()`/`reset_driver()`).
- Consumen `CarHistory` (para rastrear velocidad pico, conteo de
  confirmaciones, etc.) y `GameState`/`DriverInfo` de shared memory.
- Se ejecutan bajo demanda, una vez por frame y por coche, dentro de `analyze`.
- Dependen de: `config` (umbrales), `models`, `car_history` (`scan_history_for_earliest`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `IDetector` | Interfaz abstracta: `detect`, propiedad `name`, `reset`, `reset_driver`. |
| `ImpactDetector` | Detecta impactos por magnitud con histéresis por `last_impact_et`. |
| `ContactDetector` | Relaciona impactos de dos coches correlacionados en tiempo y espacio. |
| `ImpactFrame` | Dataclass auxiliar de contacto (driver id, et, magnitud, pos, game_time). |
| `SurfaceDetector` | Detecta salidas de pista por superficie de rueda. |
| `SurfaceState` | Estado del surface detector (off_since, reported, report_time). |
| `SuddenStopDetector` | Detecta ACCIDENT por caída de velocidad desde un pico. |
| `SpinDetector` | Detecta giros/sobreviraje por yaw rate y acumulación de heading. |
| `SpinState` | Estado del spin detector (initialized, last_yaw, armed, heading_accum, last_report_time). |
| `DamageDetector` | Detecta daño estructural / piezas desprendidas. |
| `StoppedDetector` | Detecta coches detenidos en pista. |
| `StoppedState` | Estado (since, reported). |
| `MechanicalDetector` | Detecta fallos mecánicos (pieza desprendida o pérdida permanente de rendimiento). |
| `MechanicalState` | Estado (had_racing_speed, slow_since, last_report_time). |
| `WheelLockDetector` | Detecta bloqueos de rueda (1-4 ruedas) comparando rotación con velocidad. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_is_off_surface(s)` | Helper módulo: true si la superficie es GRASS, DIRT o GRAVEL. | `s: SurfaceType` | `bool` |
| `_dominant_name(s)` | Helper módulo: nombre legible de la superficie dominante. | `s: SurfaceType` | `str` |
| `IDetector.detect(...)` | Método abstracto de detección (interfaz). | `driver_id: int, current: DriverInfo, history: CarHistory, state: GameState` | `Optional[Incident]` |
| `IDetector.name` | Propiedad abstracta con el nombre del detector. | | `str` |
| `IDetector.reset()` | Borra todo el estado por driver (entrada a bandera verde). | | `None` |
| `IDetector.reset_driver(driver_id)` | Borra el estado de un driver (reocupación de slot). | `driver_id: int` | `None` |
| `ImpactDetector.detect(...)` | Emite incidente IMPACT si `has_impact` y magnitud >= umbral; aplica histéresis por ET y severidad por magnitud. | | `Optional[Incident]` |
| `ContactDetector.detect(...)` | Emite incidente IMPACT con `involved_drivers` cuando dos impactos correlacionan en tiempo/espacio. | | `Optional[Incident]` |
| `SurfaceDetector.detect(...)` | Emite OFF_TRACK según nº de ruedas fuera y superficie dominante, con debounce. | | `Optional[Incident]` |
| `SurfaceState.reset()` | Reinicia el estado de superficie. | | `None` |
| `SuddenStopDetector.detect(...)` | Emite ACCIDENT tras pico de velocidad y caída >= umbral confirmada N frames y evidencia. | | `Optional[Incident]` |
| `SpinDetector.detect(...)` | Emite SPIN según umbrales de yaw rate y heading, con histéresis de disparo (`armed`). | | `Optional[Incident]` |
| `DamageDetector.detect(...)` | Emite DAMAGE si daño severo (dent) o piezas desprendidas; debounce. | | `Optional[Incident]` |
| `StoppedDetector.detect(...)` | Emite STOPPED si el coche está parado el tiempo suficiente. | | `Optional[Incident]` |
| `MechanicalDetector.detect(...)` | Emite MECHANICAL si pieza desprendida o lentitud persistente tras ir a velocidad de carrera. | | `Optional[Incident]` |
| `WheelLockDetector.detect(...)` | Emite WHEEL_LOCK si una rueda gira por debajo de la relación de deslizamiento. | | `Optional[Incident]` |

## Funciones esenciales (explicación detallada)

### `ImpactDetector.detect(...)`
- **Qué hace**: emite un incidente de impacto confirmado.
- **Algoritmo/pasos**:
  1. Si `not current.has_impact` o `magnitude < C.IMPACT_MIN_MAGNITUDE (0.15)` → `None`.
  2. Histéresis: si `abs(current.last_impact_et - last_seen_et) < IMPACT_HYSTERESIS_SECONDS (0.25)` → `None`.
  3. Guarda `last_seen_et[driver_id] = current.last_impact_et`.
  4. Severidad por magnitud: `>= IMPACT_SEVERE_MAX (2.0)` → CRITICAL; `>= IMPACT_MODERATE_MAX (1.0)` → SEVERE; `>= IMPACT_LIGHT_MAX (0.3)` → MODERATE; si no, LIGHT.
  5. Construye el incidente: `type=IMPACT`, `magnitude` en G,
     `game_time = last_impact_et` si > 0 sino `state.game_time`, `world_pos = last_impact_pos`, descripción `"[<sev_label>] Impact: {mag:.1f}G"`.
  6. Actualiza `history.last_incident_time`.

### `ContactDetector.detect(...)`
- **Qué hace**: convierte dos impactos cercanos de coches distintos en un único
  incidente de contacto con `involved_drivers`.
- **Algoritmo/pasos**:
  1. Igual filtro previo que `ImpactDetector` (has_impact, magnitud mínima).
  2. Crea un `ImpactFrame` con la info del frame actual.
  3. `is_new` = no existía frame previo, o su ET era 0, o la diferencia de ET con
     el nuevo supera `IMPACT_HYSTERESIS_SECONDS (0.25)`; guarda el frame.
  4. Si no es nuevo → `None`.
  5. Recorre todos los frames de otros drivers; correlaciona si
     `abs(other.et - frame.et) <= IMPACT_CORRELATION_WINDOW (0.5)` y
     `length(frame.pos - other.pos) <= GROUPING_DISTANCE_METERS (30)`.
  6. Emite IMPACT con `severity = SEVERE si mag > IMPACT_MODERATE_MAX (1.0) sino MODERATE`,
     `involved_drivers=[other.driver_id]`, descripción `"Car contact with #{other.driver_id}: {mag:.1f}G"`.
  7. Actualiza `history.last_incident_time`.

### `SurfaceDetector.detect(...)`
- **Qué hace**: detecta salidas de pista por superficie de cada rueda.
- **Algoritmo/pasos**:
  1. Si está en pits (is_pitting/status PIT/in_garage_stall/pit_state > 0) → `None`.
  2. Cuenta ruedas fuera (`_is_off_surface`) y por tipo (grass/dirt/gravel).
  3. Si `off == 0` → `st.reset()` y `None`.
  4. Calcula `dominant`: GRAVEL si `count_gravel > count_dirt and count_gravel > count_grass`; DIRT si `count_dirt > count_grass`; si no GRASS.
  5. Debounce inicial: si `off_since == 0` fija `off_since = game_time`; si
     `(game_time - off_since) < SURFACE_DEBOUNCE_MS/1000 (400 ms)` → `None`.
  6. Debounce de re-reporte: si `reported` y `(game_time - report_time) < SURFACE_DEBOUNCE_SECONDS (1.5)` → `None`.
  7. Marca `reported=True`, `report_time=game_time`, `off_since=0`.
  8. Categorías por nº de ruedas:
     - `off >= SURFACE_EXCURSION_WHEELS (3) + 1` (=4): "Gravel excursion" (mag 0.8) si gravel dominante; si no "Full off-track" (mag `SURFACE_FULL_SEVERITY 0.9`).
     - `off >= 3`: "Off track" (mag `SURFACE_EXCURSION_SEVERITY 0.7`).
     - si no: "Partial off-track" (mag `SURFACE_PARTIAL_SEVERITY 0.5`).
  9. Emite OFF_TRACK con `game_time = state.game_time`, `world_pos = current.world_pos`.
  10. Actualiza `history.last_incident_time`.

### `SuddenStopDetector.detect(...)` (fuente de ACCIDENT)
- **Qué hace**: emite ACCIDENT por frenada brusca desde velocidad pico.
- **Algoritmo/pasos**:
  1. Filtros previos: `game_time - last_incident_time < min_interval (5.0)` → `None`;
     en pits → `None`; si ha completado una vuelta nueva (`last_laps > 0` y
     `current.laps_completed > last_laps`) → `None`; si cruzó meta
     (`last_track_pos > 100` y `lap_distance + 100 < last_track_pos`) → `None`;
     si FCY/safety car (ó flujo estado anterior) → `None`.
  2. Rastrea `_stopped_since[driver_id]`: si `speed < 5.0` y no estaba parado lo
     registra; si no, lo resetea a 0.
  3. Seguimiento de pico: si `game_time - peak_speed_time > SUDDEN_STOP_PEAK_TIMEOUT (8)` → pico a 0.
     Si `speed > peak_speed` y `speed > SUDDEN_STOP_PEAK_RESET_SPEED (30)` actualiza pico;
     también si `speed > 30` y `speed > last_speed`.
  4. `drop = peak_speed - speed`. Si `drop < SUDDEN_STOP_DROP_THRESHOLD (80)` o
     `speed > SUDDEN_STOP_STOPPED_MAX (30)` → si `speed > 30` resetea
     `sudden_stop_count`; → `None`.
  5. Incrementa `sudden_stop_count`; si `< SUDDEN_STOP_CONFIRM_FRAMES (3)` → `None`.
  6. Corroboración: `has_crash_evidence = current.has_impact or
     damage_accumulated_impact > IMPACT_MIN_MAGNITUDE (0.15) or has_detached_parts`.
     `effectively_stopped = speed < 5.0 and (game_time - stopped) >= MECH_STOPPED_SECONDS (8)`.
     Si no hay evidencia ni está detenido → `None`.
  7. Emite ACCIDENT; `game_time = scan_history_for_earliest(history.snapshots, drop_threshold, 2)`
     (primer frame en que la caída de velocidad >= 80) o `game_time - 1.0` si no hay cruce.
     `magnitude = min(peak_speed / 200.0, 1.0)`, descripción
     `"Accident: speed drop {peak:.0f} -> {cur:.0f} km/h"`, `world_pos = current.world_pos`.
  8. Resetea pico, contador y `_stopped_since`.

### `SpinDetector.detect(...)`
- **Qué hace**: detecta giros (spin/half spin/sobreviraje/corrección).
- **Algoritmo/pasos**:
  1. Si `speed < SPIN_MIN_SPEED (15)` o en pits → `None`.
  2. Primer frame: inicializa `last_yaw = current.yaw`, `initialized = True`, `None`.
  3. Si `yaw_rate < SPIN_YAW_RATE_CORRECTION (0.6)` → `armed = True` y `heading_accum = 0` (re-armado).
  4. Delta de yaw normalizado a (-π, π]; acumula `heading_accum += abs(delta)`.
  5. Si no `armed` → `None`. Si `(game_time - last_report_time) < SPIN_DEBOUNCE_SECONDS (2)` → `None`.
  6. Clasifica:
     - `yaw_rate >= SPIN_YAW_RATE_FULL (3.5)` o `heading_accum >= SPIN_HEADING_DELTA_FULL (4.5)` → "Full spin [with impact]" mag 1.0/0.85.
     - `yaw_rate >= SPIN_YAW_RATE_SEMI (2.0)` o `heading_accum >= SPIN_HEADING_DELTA_SEMI (1.6)` → "Half spin [with impact]" mag 0.9/0.7.
     - `yaw_rate >= SPIN_YAW_RATE_OVERSTEER (1.2)` → "Oversteer" mag 0.45.
     - `yaw_rate >= SPIN_YAW_RATE_CORRECTION (0.6)` → "Correction" mag 0.25.
  7. Si no hay etiqueta → `None`.
  8. Actualiza `last_report_time`, resetea `heading_accum` y `armed=False`.
  9. Emite SPIN; `severity = SEVERE si mag > 0.8, MODERATE si > 0.5, LIGHT si no`;
     `with_impact` sólo si `has_impact` y `last_impact_magnitude >= IMPACT_MIN_MAGNITUDE`.
  10. Actualiza `history.last_incident_time`.

### `DamageDetector.detect(...)`
- **Qué hace**: emite DAMAGE por abolladuras o piezas desprendidas.
- **Algoritmo/pasos**:
  1. Si en pits → `None`.
  2. `dent_max = max(dent_severity)` (lista de 8); `detached = has_detached_parts or any(wheel_detached)`.
  3. Si `dent_max < DAMAGE_DENT_SEVERE (2)` y no detached → `None`.
  4. Debounce: `(game_time - last) < DAMAGE_DEBOUNCE_SECONDS (2)` → `None`.
  5. Emite DAMAGE con `magnitude = DAMAGE_MAGNITUDE_DETACHED (0.5)` si detached sino `DAMAGE_MAGNITUDE_DENT (0.3)`;
     descripción `"Detached part"` o `"Structural damage"`. Actualiza `last_incident_time`.

### `StoppedDetector.detect(...)`
- **Qué hace**: emite STOPPED cuando un coche en RUNNING está parado.
- **Algoritmo/pasos**:
  1. Si en pits → resetea estado del driver y `None`.
  2. Si `speed >= STOPPED_SPEED (8)` o `status != RUNNING` → resetea `since`/`reported`, `None`.
  3. Si `since == 0` fija `since = game_time`.
  4. Si `(game_time - since) < STOPPED_DURATION (3)` o ya `reported` → `None`.
  5. Emite STOPPED con `game_time = st.since`, `magnitude = STOPPED_MAGNITUDE (0.5)`, descripción `"Stopped on track"`.

### `MechanicalDetector.detect(...)`
- **Qué hace**: emite MECHANICAL por pieza desprendida o pérdida persistente de rendimiento.
- **Algoritmo/pasos**:
  1. Si `race_phase == COUNTDOWN` → resetea estado, `None`. Si FCY/safety car → `None`.
     Si en pits → resetea estado, `None`. Si `status != RUNNING` → `None`.
  2. `detached = has_detached_parts or any(wheel_detached)`.
  3. Si `speed >= MECHANICAL_RACING_SPEED (80)` → `had_racing_speed = True`.
  4. Lentitud persistente: si `had_racing_speed` y `speed < MECHANICAL_SLOW_SPEED (45)`:
     si `slow_since == 0` fíjalo a `game_time`; si no `slow_since = 0`.
     `persistent_slow = had_racing_speed and slow_since > 0 and (game_time - slow_since) >= MECHANICAL_SLOW_DURATION (5)`.
  5. Si no detached y no persistent_slow → `None`.
  6. Debounce: `(game_time - last) < MECHANICAL_DEBOUNCE_SECONDS (8)` → `None`.
  7. Emite MECHANICAL; `magnitude = MECHANICAL_MAGNITUDE_DETACHED (0.9)` si detached sino `MECHANICAL_MAGNITUDE_SLOW (0.6)`;
     descripción según sea caso. Actualiza `last_incident_time`.

### `WheelLockDetector.detect(...)`
- **Qué hace**: detecta ruedas bloqueadas comparando rotación con velocidad del coche.
- **Algoritmo/pasos**:
  1. Si toda `wheel_rotation == 0` → `None`. Si `speed < WHEEL_LOCK_MIN_SPEED (30)` → `None`.
     Si `brake_input < WHEEL_LOCK_MIN_BRAKE (0.2)` → `None`.
  2. `vehicle_ms = speed / 3.6`; `wheel_radius = WHEEL_LOCK_WHEEL_RADIUS (0.32)`.
  3. Para cada rueda (0-3): si `wheel_flat[i]` la omite; `wheel_ms = wheel_rotation[i] * wheel_radius`;
     si `wheel_ms < vehicle_ms * WHEEL_LOCK_RATIO (0.45)` → `locked += 1`.
  4. Si `locked == 0` → `None`. Debounce `WHEEL_LOCK_DEBOUNCE_SECONDS (3)`.
  5. Emite WHEEL_LOCK; `severity = MODERATE si locked >= 2 sino LIGHT`;
     `magnitude = 0.6 si locked >= 2 sino 0.35`; descripción `"Wheel lock: {locked} wheel(s) locked"`.

## Constantes / config relevante
Ver `incidents/config.py` para todos los valores. Los esenciales usados aquí:
- Impacto: `IMPACT_MIN_MAGNITUDE=0.15`, `IMPACT_LIGHT_MAX=0.3`, `IMPACT_MODERATE_MAX=1.0`,
  `IMPACT_SEVERE_MAX=2.0`, `IMPACT_HYSTERESIS_SECONDS=0.25`, `IMPACT_CORRELATION_WINDOW=0.5`.
- Superficie: `SURFACE_DEBOUNCE_MS=400`, `SURFACE_DEBOUNCE_SECONDS=1.5`,
  `SURFACE_EXCURSION_WHEELS=3`, `SURFACE_PARTIAL_SEVERITY=0.5`, `SURFACE_EXCURSION_SEVERITY=0.7`,
  `SURFACE_GRAVEL_SEVERITY=0.8`, `SURFACE_FULL_SEVERITY=0.9`, `GROUPING_DISTANCE_METERS=30`.
- Sudden stop: `SUDDEN_STOP_DROP_THRESHOLD=80`, `SUDDEN_STOP_PEAK_RESET_SPEED=30`,
  `SUDDEN_STOP_PEAK_TIMEOUT=8`, `SUDDEN_STOP_STOPPED_MAX=30`, `SUDDEN_STOP_CONFIRM_FRAMES=3`.
- Spin: `SPIN_MIN_SPEED=15`, `SPIN_YAW_RATE_CORRECTION=0.6`, `SPIN_YAW_RATE_OVERSTEER=1.2`,
  `SPIN_YAW_RATE_SEMI=2.0`, `SPIN_YAW_RATE_FULL=3.5`, `SPIN_HEADING_DELTA_SEMI=1.6`,
  `SPIN_HEADING_DELTA_FULL=4.5`, `SPIN_DEBOUNCE_SECONDS=2.0`.
- Damage: `DAMAGE_DENT_SEVERE=2`, `DAMAGE_DEBOUNCE_SECONDS=2.0`,
  `DAMAGE_MAGNITUDE_DETACHED=0.5`, `DAMAGE_MAGNITUDE_DENT=0.3`.
- Stopped: `STOPPED_SPEED=8.0`, `STOPPED_DURATION=3.0`, `STOPPED_MAGNITUDE=0.5`.
- Mecánico: `MECHANICAL_RACING_SPEED=80`, `MECHANICAL_SLOW_SPEED=45`,
  `MECHANICAL_SLOW_DURATION=5`, `MECHANICAL_DEBOUNCE_SECONDS=8`,
  `MECHANICAL_MAGNITUDE_DETACHED=0.9`, `MECHANICAL_MAGNITUDE_SLOW=0.6`, `MECH_STOPPED_SECONDS=8`.
- Wheel lock: `WHEEL_LOCK_RATIO=0.45`, `WHEEL_LOCK_MIN_SPEED=30`, `WHEEL_LOCK_MIN_BRAKE=0.2`,
  `WHEEL_LOCK_WHEEL_RADIUS=0.32`, `WHEEL_LOCK_DEBOUNCE_SECONDS=3`.
- `SuddenStopDetector.__init__` recibe `min_interval` con default `5.0`.

## Notas para la reescritura
- Solo stdlib (`math`, `abc`, `dataclasses`, `typing`) y paquete `incidents`.
- Cada detector es una clase con estado propio por driver (dicts); se comportan
  como máquinas por driver independientes, lo que encaja con un diseño de
  *stateless detector + state store* en otros lenguajes.
- Umbrales de `config.py` deben respetarse literalmente (espejo del C++).
- `last_impact_et` (ET = *event time*) es el sello de tiempo del impacto dentro
  del coche; se usa para histéresis, no `game_time`.

## Advertencias / puntos de riesgo
- `ImpactDetector` y `ContactDetector` comparten umbrales de magnitud: ambos pueden
  emitir IMPACT para el mismo evento; el clasificador luego consolida.
- `SuddenStopDetector` muta `history.peak_speed`, `peak_speed_time` y
  `sudden_stop_count` (estado compartido del `CarHistory`).
- El rastreo `_stopped_since` usa velocidad dura `< 5.0` (no una constante de config).
- `WheelLockDetector` ignora ruedas con `wheel_flat=True`.
- `SpinDetector` arranca `armed = True` (campo de la dataclass) pero el primer
  frame siempre retorna `None` (inicialización).

→ Volver al [índice](README.md)