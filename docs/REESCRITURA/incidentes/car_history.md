# CarHistory (`incidents/car_history.py`)

## Propósito
Define la historia por conductor que necesitan los detectores para funcionar:
`Snapshot` (ventana deslizante de frames) y `CarHistory` (campos `last_*` y
contadores de velocidad pico/frenadas). También expone el escaneo de la ventana
de snapshots para localizar el instante exacto en que una métrica cruzó un
umbral. Es un *port* de `broadcast/CarHistory.h`.

## Rol en el sistema
- Lo consume `IncidentDetector.analyze()` (creación por coche y actualización de
  campos `last_*` cada frame), y todos los detectores vía `history` en
  `detect(driver_id, current, history, state)`.
- Usado especialmente por `SuddenStopDetector` (pico de velocidad, cuenta de
  frenada, `scan_history_for_earliest`) y por el clasificador de forma indirecta.
- Se ejecuta bajo demanda; el objeto vive en `IncidentDetector._history`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `Snapshot` | Captura por frame: `game_time`, `speed`, `position`, `gap_leader`. |
| `CarHistory` | Estado acumulado por conductor: últimos valores, contadores, ventana de snapshots. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `scan_history_for_earliest(snapshots, threshold, type_)` | Primer tiempo en que la métrica cruzó `threshold`. | `snapshots: List[Snapshot], threshold: float, type_: int` | `float` (`-1.0` si no hay cruce) |

## Funciones esenciales (explicación detallada)

### `scan_history_for_earliest(snapshots, threshold, type_)`
- **Qué hace**: devuelve el `game_time` del primer snapshot previo al cruce de la
  métrica sobre `threshold` en la ventana de snapsot de un coche.
- **Algoritmo/pasos**:
  1. Si hay menos de 2 snapshots devuelve `-1.0`.
  2. Para cada par consecutivo `(snapshots[i], snapshots[i+1])` calcula:
     - `type_ == 0` → `value = float(next.position - prev.position)` (ganancia de posición).
     - `type_ == 1` → `value = next.gap_leader - prev.gap_leader` (ganancia de gap con el líder).
     - `type_ == 2` → `value = prev.speed - next.speed` (caída de velocidad).
     - si no → `value = 0.0`.
  3. Si `value >= threshold` devuelve `prev.game_time`.
  4. Si no cruza nada devuelve `-1.0`.
- **Por qué es imprescindible**: usado por `SuddenStopDetector` para fijar el
  `game_time` del ACCIDENT en el momento real de la caída de velocidad (tipo 2),
  no en el frame de confirmación.
- **Efectos secundarios**: ninguno (función pura).

### `CarHistory` (dataclass, campos y uso)
- Campos que actualiza `IncidentDetector` cada frame: `last_position`,
  `last_gap_leader`, `last_gap_next`, `last_speed`, `last_laps`,
  `last_track_pos`, `last_status`, `last_penalty_count`, `last_penalty_type`,
  `last_is_full_course_yellow`, `last_is_yellow_flag`, `last_is_safety_car`.
- Campos que mutan los detectores: `last_incident_time` (todos al emitir),
  `peak_speed`, `peak_speed_time`, `sudden_stop_count` (SuddenStopDetector),
  `stopped_time`/`stopped_timer_start`/`frozen_track_pos`/`frozen_time`/
  `reported_stopped` (campos definidos pero no usados por los detectores actuales).
- `snapshots` es la ventana deslizante; `IncidentDetector` la limita a 20
  elementos (`pop(0)`).

## Constantes / config relevante
- No define constantes: los umbrales y tamaños de ventana viven en `config.py` y
  en `IncidentDetector.analyze` (la ventana de 20 snapshots con `> 20`).

## Notas para la reescritura
- Solo stdlib (`dataclasses`, `field`, `List`).
- En C++ estos campos eran structs planos; en otros lenguajes puede ser un
  `record`, clase o diccionario tipado.
- La ventana de snapshots puede ser un `deque` con límite en lugar de una lista
  con `pop(0)` (O(20) por frame actual).

## Advertencias / puntos de riesgo
- Campos sin uso activo (`stopped_time`, `stopped_timer_start`, `frozen_track_pos`,
  `frozen_time`, `reported_stopped`) podrían eliminarse o ser residuos del port.
- `scan_history_for_earliest` devuelve `-1.0` como valor centinela; quien lo usa
  (`SuddenStopDetector`) lo sustituye por `game_time - 1.0`.
- La ventana está acotada a 20 frames: si la frecuencia de frames es alta, la
  ventana temporal puede ser corta.

→ Volver al [índice](README.md)