# FeedbackEvaluator (`core/feedback_evaluator.py`)

## Propósito
Evalúa si una decisión de broadcasting (cámara o foco de piloto) fue buena o mala,
produciendo la señal de feedback (score 0-1) que alimenta al sistema de aprendizaje.
También detecta y registra eventos (adelantamientos, batallas, paradas en pits).

## Rol en el sistema
- **Qué lo consume**: el aprendizaje (learning engine) que usa el score como
  `feedback` de cada experiencia; y el controlador que registra cambios de foco.
- **Qué consume él**: nada de otros módulos internos; usa solo Stdlib
  (`dataclasses`, `enum`, `datetime`, `logging`).
- **Cuándo se ejecuta**: bajo demanda, tras cada decisión de cámara/piloto
  (evalúa `before_state` vs `after_state` pasado un tiempo).
- **Dependencias importantes**: ninguna externa.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `DecisionType` | Enum de tipos de decisión evaluables (4 valores) |
| `DecisionOutcome` | Dataclass: resultado de una evaluación (score, breakdown, reasons) |
| `OvertakeInfo` | Dataclass: info de un adelantamiento detectado |
| `BattleInfo` | Dataclass: info de una batalla detectada |
| `FeedbackEvaluator` | Evaluador principal (cámara y piloto) con pesos de scoring |

## Inventario completo de funciones

### `DecisionType` (Enum)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `DecisionType.<NOMBRE>` | `CAMERA_FOCUS`, `CAMERA_SWITCH`, `DRIVER_FOCUS`, `MODE_CHANGE` | — | miembro |

### `DecisionOutcome` (dataclass)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `DecisionOutcome.__post_init__` | Calcula `is_positive = score >= 0.5` | — | — |
| `DecisionOutcome.success` | Property: `score >= 0.5` | — | `bool` |
| `DecisionOutcome.to_dict` | Serializa el resultado (timestamps ISO) | — | `Dict[str, Any]` |

### `OvertakeInfo` / `BattleInfo` (dataclasses)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `OvertakeInfo.overtaker_gain` | Property: posiciones ganadas (`pos_before - pos_after`) | — | `int` |
| `BattleInfo` | Campos `car1_slot_id`, `car2_slot_id`, `car1_name`, `car2_name`, `gap`, `timestamp` | — | — |

### `FeedbackEvaluator`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `FeedbackEvaluator.__init__` | Fija umbrales e inicializa listas de tracking | — | — |
| `FeedbackEvaluator.evaluate_camera_decision` | Evalúa una decisión de cámara | `camera, situation, before_state, after_state, focused_car_id=None` | `DecisionOutcome` |
| `FeedbackEvaluator.evaluate_driver_decision` | Evalúa una decisión de foco de piloto | `slot_id, before_cars, after_cars, before_focused_time, after_focused_time` | `DecisionOutcome` |
| `FeedbackEvaluator._detect_overtakes` | Detecta adelantamientos entre dos estados | `before, after` | `List[OvertakeInfo]` |
| `FeedbackEvaluator._detect_battles` | Detecta batallas (gaps cercanos) | `cars` | `List[BattleInfo]` |
| `FeedbackEvaluator._detect_pit_stops` | Detecta coches que empiezan a parar | `before, after` | `List[int]` (slot_ids) |
| `FeedbackEvaluator._get_car_by_slot` | Busca un coche por `slot_id` | `cars, slot_id` | `Optional[Dict]` |
| `FeedbackEvaluator._check_nearby_incidents` | Cuenta incidentes cercanos (simplificado) | `slot_id, cars` | `int` |
| `FeedbackEvaluator.record_focus_change` | Registra cambio de foco a un coche | `slot_id, timestamp` | — |
| `FeedbackEvaluator.get_recent_overtakes` | Adelantamientos de los últimos N segundos | `seconds=60` | `List[OvertakeInfo]` |
| `FeedbackEvaluator.get_current_battles` | Batallas actuales | — | `List[BattleInfo]` |
| `FeedbackEvaluator.reset` | Vacía todo el estado interno | — | — |

## Funciones esenciales (explicación detallada)

### `evaluate_camera_decision` — evaluación de cámara
- **Qué hace**: calcula un score Good/Bad (0-1) para la cámara que estuvo activa.
- **Algoritmo/pasos** (arranca `score = 0.5` neutral):
  - Detecta `overtakes` (before vs after), `battles` (after) y `pit_stops`.
  - **Positivo**: por cada adelantamiento
    `+CAMERA_WEIGHTS['overtake_captured'] (0.3) * min(n, 3)`; por incidentes
    `situation.get('incident_count', 0)`: `+0.3 * min(count, 2)`. Si hay paradas y
    `camera in ['PITSTOP', 'pit']`: `+0.2`. Si el `focused_car_id` está en alguna
    batalla: `+0.2`. Cada uno se guarda en `breakdown` y añade a `reasons`.
  - **Negativo**: si el coche enfocado es líder (`position == 1`) y no hubo
    adelantamientos ni batallas → `-0.2` (`leader_shown_no_action`).
  - Recorta a `[0.0, 1.0]` y devuelve `DecisionOutcome(score, breakdown, reasons)`
    (el `is_positive`/`success` se computan en `__post_init__`).
- **Por qué es imprescindible**: convierte la acción de cámara en señal de
  aprendizaje (feedback para el learning engine).
- **Efectos secundarios**: `_detect_overtakes` añade a la lista interna `_overtakes`
  (podada a últimos 5 min); `_detect_battles` reemplaza `_battles`.

### `evaluate_driver_decision` — evaluación de piloto
- **Qué hace**: puntúa el foco en un piloto según qué pasó mientras estaba enfocado.
- **Algoritmo/pasos** (arranca `score = 0.5` neutral):
  - Si no encuentra el coche en ambos estados → `DecisionOutcome(0.0,
    {'error': -1.0}, reasons=['Car not found in state'])`.
  - Calcula `focus_duration` (diferencia de tiempos).
  - **Positivo**: si el piloto adelantó (`overtaking_slot_id == slot_id`):
    `+0.3` (`overtake_made`). Si mejoró `best_lap_time` (y `after_best > 0`):
    `+0.1`. Incidentes cercanos (`_check_nearby_incidents`): `+0.2 * min(n, 2)`
    (la función devuelve siempre 0). Si `0 < time_behind_next < battle_threshold
    (1.5)`: `+0.2` (`in_battle`).
  - **Negativo**: si `pitting` → `-0.2`. Si perdió más de 2 posiciones:
    `-0.1 * min(pos_after - pos_before - 2, 3)`. Si `focus_duration > 15`, sin
    overtakes y `gap_ahead > 5`: `-0.05` (`stayed_too_long`).
  - Recorta a `[0, 1]`.
- **Por qué es imprescindible**: genera el feedback de las experiencias `driver`.
- **Efectos secundarios**: ninguno de estado (solo lecturas).

### `_detect_overtakes`
- **Qué hace**: identifica adelantamientos comparando posiciones.
- **Algoritmo/pasos**: construye mapas `before_pos`/`after_pos`. Para cada coche que
  mejoró posición (`pos_after < pos_before`) crea `OvertakeInfo` por cada rival
  "superado" dentro del rango de posiciones (la condición
  `pos_before < p <= pos_before` es siempre falsa → normalmente lista vacía, ver
  advertencias). Añade los `overtakes` a `_overtakes` y poda los de más de 300 s
  (5 min). Devuelve la lista de `OvertakeInfo`.
- **Por qué es imprescindible**: alimenta el scoring de cámara/piloto.
- **Efectos secundarios**: muta y poda `_overtakes`.

### `_detect_battles`
- **Qué hace**: detecta batallas entre pares consecutivos por posición.
- **Algoritmo/pasos**: ordena por `position`; para cada par consecutivo, si
  `0 < gap (time_behind_next del 2º) < battle_threshold (1.5)` crea `BattleInfo`;
  reemplaza `_battles` con el resultado. Devuelve la lista.
- **Por qué es imprescindible**: aporta el factor `battle_shown`/`in_battle`.
- **Efectos secundarios**: sobreescribe `_battles`.

### `_detect_pit_stops`
- **Qué hace**: devuelve los `slot_id` de coches que pasaron de no pitting a pitting.
- **Algoritmo/pasos**: mapa `before_pitting`; por cada coche `after`, si
  `is_pitting and not was_pitting` → añade. Devuelve lista de IDs.

### `record_focus_change`
- **Qué hace**: registra `(slot_id, timestamp)` en `_focused_slots_history` y poda
  las entradas de más de 3600 s (1 hora).

### `get_recent_overtakes` / `get_current_battles`
- Devuelven listas copiadas de los últimos N segundos de `_overtakes` (filtro por
  `<= seconds`, default 60) y copia de `_battles` respectivamente.

## Constantes / config relevante
| Constante | Valor | Significado |
|---|---|---|
| `CAMERA_WEIGHTS['overtake_captured']` | `0.3` | Bonus por adelantamiento captado |
| `CAMERA_WEIGHTS['incident_captured']` | `0.3` | Bonus por incidente captado (×min(n,2)) |
| `CAMERA_WEIGHTS['pit_stop_captured']` | `0.2` | Bonus si cámara PITSTOP y hubo parada |
| `CAMERA_WEIGHTS['battle_shown']` | `0.2` | Bonus si el foco está en batalla |
| `CAMERA_WEIGHTS['leader_shown_no_action']` | `-0.2` | Penalización líder sin acción |
| `CAMERA_WEIGHTS['missed_action']` | `-0.1` | Definido pero **no usado** en el código |
| `DRIVER_WEIGHTS['overtake_made']` | `0.3` | Bonus adelantamiento del piloto enfocado |
| `DRIVER_WEIGHTS['time_improved']` | `0.1` | Bonus si mejora mejor vuelta |
| `DRIVER_WEIGHTS['incident_nearby']` | `0.2` | Bonus incidente cercano (×min(n,2)) |
| `DRIVER_WEIGHTS['in_battle']` | `0.2` | Bonus si el piloto está en batalla |
| `DRIVER_WEIGHTS['pitting']` | `-0.2` | Penalización si está en pits |
| `DRIVER_WEIGHTS['falling_back']` | `-0.1` | Penalización por perder posiciones (×factor) |
| `min_overtake_interval` | `3.0` s | Definido, **no usado** en la lógica |
| `battle_threshold` | `1.5` s | Gap máx para considerar batalla |
| Podado de overtakes | `300` s (5 min) | Retención de `_overtakes` |
| Podado de focus history | `3600` s (1 h) | Retención de `_focused_slots_history` |
| `focus_duration` umbral | `> 15` s | Para penalizar `stayed_too_long` |
| Caída de posiciones | `pos_after > pos_before + 2` | A partir de la que penaliza `falling_back` |

## Notas para la reescritura
- Sin dependencias externas: reescritura directa en cualquier lenguaje. Requiere:
  - un tipo `DecisionOutcome` (score, breakdown map, reasons list, timestamp);
  - funciones puras de detección de eventos entre dos snapshots.
- Los pesos son constantes de clase: en otro lenguaje conviene tabla de configuración.
- La señal `success = score >= 0.5` es el umbral binario Good/Bad que alimenta el
  aprendizaje.
- `DecisionType` existe pero no se usa dentro del evaluador (es una API para el
  consumidor).

## Advertencias / puntos de riesgo
- **Bug latente en `_detect_overtakes`**: la condición para los "superados" es
  `pos_before < p <= pos_before` (el mismo valor en ambos lados), que nunca se
  cumple → la lista `overtaken_ids` queda vacía y cada adelantamiento registra UN
  `OvertakeInfo` con `overtaken_slot_id` de un oponente fantasma. Replicar el
  comportamiento sería un error; en reescritura corregir a algo como
  `pos_before <= p < pos_after` o similar.
- `_check_nearby_incidents` devuelve siempre `0` (placeholder). El factor
  `incident_nearby` nunca puntúa positivamente en la práctica.
- `incident_count` para cámara sale de `situation.get('incident_count', 0)`: si el
  llamador no lo aporta, el bonus de incidente es 0.
- `CAMERA_WEIGHTS['missed_action']` y `min_overtake_interval` están definidos pero
  jamás se usan (valores muertos).
- `is_leader` para el castigo `leader_shown_no_action` se evalúa sobre el `after_state`
  y con `focused_car_id`; si no hay foco, `is_leader` es `False` y nunca se penaliza.
- Los tiempos de podado dependen de `datetime.now()` (wall-clock del proceso).

→ Volver al [índice](README.md)