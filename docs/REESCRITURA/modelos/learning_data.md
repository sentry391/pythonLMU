# Datos de aprendizaje (`models/learning_data.py`)

## Propósito
Define las tres estructuras de datos del sistema de aprendizaje automático del
autopilot: `SituationFeatures` (características de un instante de carrera),
`DecisionRecord` (decisión tomada por el autopilot con su contexto, acción y
resultado) y `LearningMetrics` (métricas de rendimiento agregadas). Incluyen
serialización JSON, conversión a/desde dict y vector de características
numérico para entrenar el modelo.

## Rol en el sistema
- Lo consumen el módulo de ML del autopilot (`learning_*`): el sistema graba
  `DecisionRecord`s, extrae `SituationFeatures` en cada decisión y agrega
  `LearningMetrics` para evaluación.
- Se ejecuta bajo demanda; sin hilos. Serialización/deserialización explícita
  (`to_dict`/`from_dict`/`to_json`/`from_json`).
- Dependencias: solo stdlib (`dataclasses`, `datetime`, `typing`, `json`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `SituationFeatures` | Características normalizadas de un momento de la carrera para entrenar el modelo. |
| `DecisionRecord` | Registro de una decisión del autopilot (contexto + acción + resultado). |
| `LearningMetrics` | Métricas agregadas y utilidades de salud del sistema. |

## Inventario completo de funciones

### `SituationFeatures`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `to_dict()` | `asdict(self)` con `timestamp` como ISO (str). | — | `Dict[str, Any]` |
| `from_dict(data)` | Construye desde dict; convierte `timestamp` str → `datetime` si lo es. | `data` | `SituationFeatures` |
| `to_json()` | `json.dumps(to_dict(), indent=2)`. | — | `str` |
| `from_json(json_str)` | `from_dict(json.loads(...))`. | `json_str` | `SituationFeatures` |
| `feature_vector` (property) | Vector de 13 floats normalizados para el modelo. | — | `List[float]` |
| `_class_to_numeric()` | Clase → 0..5 (Hypercar=0, LMP2_ELMS=1, LMP2=2, LMP3=3, GTE=4, GT3=5, otro=6) entre 6. | — | `float` |
| `_track_status_to_numeric()` | green=0, yellow=0.5, safety_car=0.75, red=1.0. | — | `float` |
| `_weather_to_numeric()` | dry=0, wet=0.5, rain=1.0. | — | `float` |

### `DecisionRecord`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__post_init__()` | Si no hay `decision_id`, genera `decision_{timestamp:%Y%m%d_%H%M%S}_{id(self)}`. | — | — |
| `to_dict()` | `asdict` con `situation` → dict y `timestamp` ISO. | — | `Dict` |
| `from_dict(data)` | Reconstruye y deserializa `timestamp` y `situation`. | `data` | `DecisionRecord` |
| `to_json()` | `indent=2, ensure_ascii=False`. | — | `str` |
| `from_json(json_str)` | `from_dict(json.loads(...))`. | `json_str` | `DecisionRecord` |
| `mark_success(successful, reward=None)` | Marca el resultado: `reward` si se da; si no `+1.0` si éxito, `-1.0` si no. | `successful`, `reward` | — |
| `is_complete` (property) | `was_successful is not None`. | — | `bool` |
| `label` (property) | -1 si incompleto; 1 si éxito; 0 si fallo. | — | `int` |

### `LearningMetrics`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `to_dict()` | `asdict` con `timestamp`/`last_update` ISO. | — | `Dict` |
| `from_dict(data)` | Deserializa ambos datetimes. | `data` | `LearningMetrics` |
| `to_json()` / `from_json()` | Idem JSON. | — | `str` / `LearningMetrics` |
| `update_from_decisions(decisions)` | Recalcula todas las métricas a partir de una lista de `DecisionRecord`. | `decisions` | — |
| `success_rate` (property) | `accuracy`. | — | `float` |
| `failure_rate` (property) | `(failed / (total - pending)) * 100`. | — | `float` |
| `is_healthy` (property) | `accuracy >= 70.0 and not drift_detected`. | — | `bool` |
| `summary` (property) | Cadena resumen "Accuracy/Max/Success/Pending". | — | `str` |

## Funciones esenciales (explicación detallada)

### `SituationFeatures.feature_vector`
- **Qué hace**: produce el vector numérico de entrada del modelo ML.
- **Algoritmo/pasos** (13 componentes, en orden):
  1. `race_position / max(total_cars, 1)`
  2. `_class_to_numeric()` → 0..1
  3. `lap_number / 100.0`
  4. `min(gap_to_leader / 60.0, 1.0)`
  5. `min(gap_to_next / 10.0, 1.0)`
  6. `float(is_pitting)`
  7. `float(is_on_track)`
  8. `battle_intensity`
  9. `_track_status_to_numeric()`
  10. `_weather_to_numeric()`
  11. `float(telemetry_available)`
  12. `float(is_leader)`
  13. `float(is_in_battle)`
- **Por qué es imprescindible**: es la entrada directa al clasificador/red del
  autopilot.

### `DecisionRecord.mark_success(...)` y `label`
- `mark_success` documenta el resultado de una decisión pasados unos segundos:
  si `reward is not None` lo usa; si `successful` → `1.0`; si no → `-1.0`.
- `label`: -1 (pendiente), 1 (éxito), 0 (fallo) para entrenar clasificador.
- `is_complete`: si ya fue evaluada.

### `LearningMetrics.update_from_decisions(decisions)`
- **Qué hace**: agrega todas las métricas desde la lista de decisiones.
- **Algoritmo/pasos**:
  1. `total_decisions = len(decisions)`;
     `pending = ∑ no is_complete`;
     `successful = ∑ was_successful is True`;
     `failed = ∑ was_successful is False`.
  2. `accuracy = successful / (total - pending) * 100` (si `total > 0` y
     `pending < total`).
  3. Recompensas: media (`average_reward`) de las decisiones con
     `reward_score`; desviación típica (poblacional, `/len`) si hay > 1.
  4. `class_accuracy`: agrupa por `situation.car_class` (solo evaluadas) →
     % éxito por clase.
  5. `position_accuracy`: agrupa por `target_position` (solo evaluadas) →
     % éxito por posición.
  6. `avg_processing_time_ms`: media de las que tienen `processing_time_ms > 0`.
  7. `last_update = datetime.now()`.
- **Por qué es imprescindible**: es la base del tablero de rendimiento del
  autopilot y de la detección de drift.

## Constantes / config relevante
- Normalizaciones: laps máx. 100, gap líder máx. 60 s, gap siguiente máx. 10 s
  (capped con `min`).
- Umbrales de `feature_vector`: gap tope 60 s, gap siguiente tope 10 s.
- `is_healthy`: `accuracy >= 70.0` y sin `drift_detected`.
- `action_type` (Literal): `focus_car`, `switch_camera`, `toggle_random`,
  `pin_car`, `unpin_car`, `manual_navigation`. Default `"focus_car"`.
- `model_version = "1.0.0"` (default en `DecisionRecord` y `LearningMetrics`).
- `track_status`/`weather_condition` son `Literal` con valores concretos.

## Notas para la reescritura
- Solo stdlib; la serialización es manual (no usa `dataclasses.asdict`+JSON
  automático con tipos). En otro lenguaje, tipar con DTOs y serializers.
- `datetime` se serializa a ISO y se reconstruye con `fromisoformat`; conservar
  ese contrato en el JSON persistido.
- `feature_vector` aplica normalizaciones hardcodeadas (constantes 100/60/10 y
  mappings de clase/clima/track); externalizarlas si el modelo se reentrena.
- `reward_score = 1.0 / -1.0` es una convención de recompensa binaria.

## Advertencias / puntos de riesgo
- `decision_id` usa `id(self)` (dirección de memoria del objeto Python) en el
  default: NO es estable entre ejecuciones. Para persistencia real hay que
  generar un UUID/identificador propio.
- `to_json` de `SituationFeatures` añade `indent=2` y `DecisionRecord`
  `ensure_ascii=False`: ambos producen formatos textuales ligeramente distintos.
- `update_from_decisions` sobrescribe `class_accuracy`/`position_accuracy` cada
  vez (no acumula histórico).
- `rewards_std` usa varianza poblacional (÷N), no muestral (÷N-1).
- `accuracy` period sin `pending < total` deja el valor previo (no resetea a 0).

→ Volver al [índice](README.md)