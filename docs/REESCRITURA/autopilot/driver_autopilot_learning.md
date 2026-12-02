# Driver Autopilot Learning Mixin (`autopilot/driver_autopilot_learning.py`)

## Propósito
Mixin con toda la lógica de aprendizaje/ML extraída de `driver_autopilot.py`:
registro/evaluación de decisiones, extracción de features, exportación,
snapshots de telemetría para entrenar con decisiones humanas, y control del
ciclo de vida del aprendizaje (enable/disable/restart del hilo).

## Rol en el sistema
- Lo mezcla `DriverAutopilot` (v1): `class DriverAutopilot(DriverAutopilotCore, DriverAutopilotLearningMixin)`.
- **No** lo usa `DriverAutopilotV2` (v2 redefine todas estas funciones con otra
  semántica y vive en `driver_autopilot_v2.py`).
- Se ejecuta dentro del hilo del autopilot (`_run_loop_v2`) y bajo demanda por
  API pública (feedback manual, stats, export, snapshot).
- Depende de atributos que pone `DriverAutopilot.__init__`: `_learning_enabled`,
  `_learning_engine`, `_feature_extractor`, `_feedback_evaluator`,
  `_current_decision`, `_previous_cars_state`, `_state_lock`, `_stats_lock`,
  `_stats`, `_decision_history`, `_phase_calculator`, `_battle_tracker`. Además
  usa el método abstracto `_select_candidate()` y `_focus_on_car()` del core.
- Dependencias ML opcionales (import con try/except): `core.feature_extractor.FeatureExtractor`,
  `core.feedback_evaluator.FeedbackEvaluator`, `core.learning_engine.LearningEngine`.
- Logs con `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `DriverAutopilotLearningMixin` | Mixin de aprendizaje para `DriverAutopilot`. |
| (módulo) `FeatureExtractor`/`FeedbackEvaluator`/`LearningEngine` | Referencias a `core.*`; `LEARNING_AVAILABLE` si el import funciona. |
| (constante) `TELEMETRY_EXPORT_DIR = "data/telemetry_snapshots"` | Directorio de snapshots pickle. |

## Inventario completo de funciones

### Registro / evaluación de decisiones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_save_previous_state()` | Guarda estado de todos los coches (`position`, `time_behind_leader`, `time_behind_next`, `lap_distance` por `slot_id`) bajo `_state_lock`. | — | — |
| `_record_decision(slot_id: int)` | Suma `total_decisions`; si learning activo extrae features y llama `_learning_engine.record_decision(decision_type="driver", features, decision=slot_id, feedback=0.5)`. Guarda `_current_decision`. | `slot_id` | — |
| `_should_switch_early()` | Si el foco actual perdió ≥3 posiciones o su tiempo a líder creció >10 s → True (cambio anticipado). | — | `bool` |
| `_early_switch()` | Incrementa `early_switches`, selecciona candidato y enfoca. | — | — |
| `_evaluate_current_decision()` | Evalúa la decisión anterior: `_simple_evaluate`, `_update_stats`, `record_decision` con el feedback real y lista en `_decision_history` (recorta a los últimos 1000 si supera 2000). | — | — |

### Evaluación / features / stats
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_simple_evaluate(car, cars)` | Feedback heurístico 0-1: base 0.5; `pitting → -0.3`; `pos_ratio < 0.3 → +0.2`; `> 0.7 → -0.1`; `time_behind_next < 2 → +0.2`; `< 5 → +0.1`. Clamp 0-1. | `car: RaceCar`, `cars: List[RaceCar]` | `float` |
| `_update_stats(feedback)` | Media incremental de `avg_feedback` contando `evaluations_done` (bajo lock). | `feedback: float` | — |
| `_extract_features_for_car(car, cars)` | Features vía `FeatureExtractor.extract_features(car, cars)` o fallback `_get_basic_features`. | `car`, `cars` | `Dict[str, float]` |
| `_get_basic_features(car, cars)` | Features sin ML: `position` (normalizado), `time_behind_leader`, `time_behind_next`, `lap_distance`, `is_pitting`, `battle_intensity` (del `BattleTracker`). | `car`, `cars` | `Dict[str, float]` |

### API pública de aprendizaje
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `get_learning_stats()` | Stats + `learning_enabled` + `is_trained`. | — | `Dict[str, Any]` |
| `add_manual_feedback(feedback)` | Feedback manual sobre `_current_decision` (vía `record_decision`). | `feedback: float` | `bool` |
| `get_current_decision_info()` | Info de la decisión en curso. | — | `Optional[Dict]` |
| `get_recent_decisions(limit=10)` | Historial reciente de decisiones. | `limit` | `List[Dict]` |
| `reset_learning()` | `learning_engine.reset()`, reinicia `_stats` y `_decision_history`. | — | — |
| `save_models()` / `load_models()` | `learning_engine.save()` / `.load()`. | — | — |
| `force_train()` | `learning_engine.train()`. | — | — |
| `export_learning_data(filepath="learning_data/driver_decisions.csv")` | CSV con header `timestamp,slot_id,position,battle_intensity,feedback`. | `filepath` | — |
| `is_learning_enabled()` | Estado del flag. | — | `bool` |
| `is_trained()` | `learning_engine.is_trained()`. | — | `bool` |
| `enable_learning()` | Activa componentes (lazy `FeatureExtractor`, `FeedbackEvaluator`, `LearningEngine(max_memory=2000, model_dir="models/driver")`) y `_restart_thread()`. | — | `bool` |
| `disable_learning()` | Apaga flag y `_restart_thread()` si estaba activo. | — | — |
| `_restart_thread()` | Para el hilo actual y lo relanza con `_run_loop_v2` (learning) o `_run_loop_sync`. | — | — |
| `get_feature_importance()` | Importancia de features del modelo. | — | `Dict[str, float]` |
| `notify_manual_focus_change(slot_id, car)` | Override: llama `super().notify_manual_focus_change` y captura snapshot si learning activo. | `slot_id`, `car` | — |

### Snapshots de telemetría (datos de decisiones humanas)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `capture_telemetry_snapshot(human_slot_id)` | Construye un `TelemetrySnapshot` (importado de `autopilot.driver_autopilot`) con coches, candidatos del autopilot, battles, scores de posición/proximidad, gap_trends del overtake predictor y datos de sesión. | `human_slot_id: int` | `bool` |
| `_save_telemetry_snapshot(snapshot)` | Guarda pickle en `TELEMETRY_EXPORT_DIR` con nombre `snapshot_%Y%m%d_%H%M%S_%f.pkl`. | `snapshot` | `bool` |

## Funciones esenciales (explicación detallada)

### `_record_decision(slot_id)`
- **Qué hace**: registra la decisión de foco en el motor de aprendizaje.
- **Algoritmo/pasos**:
  1. `_stats['total_decisions'] += 1` bajo `_stats_lock`.
  2. Si `not _learning_enabled or not _learning_engine` → sale.
  3. Busca el coche actual en el buffer; si no existe → sale.
  4. `features = _extract_features_for_car(car, cars)`.
  5. `_current_decision = {'slot_id', 'timestamp', 'features', 'cars_state'}`.
  6. `_learning_engine.record_decision(decision_type="driver", features, decision=slot_id, feedback=0.5)` (feedback neutro provisional).
- **Por qué es imprescindible**: acumula experiencias para entrenar el modelo.

### `_evaluate_current_decision()`
- **Qué hace**: cierra el ciclo de la decisión anterior asignando un feedback real.
- **Algoritmo/pasos**:
  1. Si no hay `_current_decision` o engine → sale.
  2. Recupera el coche decidido del buffer; si no existe → sale.
  3. `feedback = _simple_evaluate(car, cars)`; `_update_stats(feedback)`.
  4. `record_decision("driver", features_guardadas, slot_id, feedback)`.
  5. Añade `{'slot_id','timestamp','position','battle_intensity': 0.0,'feedback'}` a `_decision_history`; recorta a 1000 si pasa de 2000.
- **Por qué es imprescindible**: convierte decisiones en ejemplos etiquetados.

### `capture_telemetry_snapshot(human_slot_id)`
- **Qué hace**: captura el estado completo cuando el humano cambia el foco a mano,
  para entrenar al autopilot a imitar al humano.
- **Algoritmo/pasos**: lee buffer + candidatos (`get_top_candidates_with_score`),
  battles y `gap_trends` del `OvertakePredictor` (`get_closing_battles` → `-0.1`),
  position/proximity scores por coche, y arma `TelemetrySnapshot(...)` con
  `human_selected_slot_id`, `autopilot_top_choice_slot_id`, etc.; luego
  `_save_telemetry_snapshot` (pickle).
- **Por qué es imprescindible**: es la fuente de datos de "imitación del humano".
- **Efectos secundarios**: escritura de archivos `.pkl` en disco.

## Constantes / config relevante
- `TELEMETRY_EXPORT_DIR = "data/telemetry_snapshots"`.
- `_stats` con claves: `total_decisions`, `ml_decisions`, `fallback_decisions`,
  `early_switches`, `avg_feedback`, `evaluations_done`, `overtakes_captured`,
  `time_improvements`.
- `LearningEngine(max_memory=2000, model_dir="models/driver")`.
- Umbral de `_should_switch_early`: pérdida ≥3 posiciones o +10 s a líder.
- Historico: recorte a `[-1000:]` cuando `len > 2000`.

## Notas para la reescritura
- `feedback=0.5` en `_record_decision` es un estado "neutro" que luego se corrige
  en `_evaluate_current_decision`.
- El mixin depende del orden de MRO: `DriverAutopilot(DriverAutopilotCore,
  DriverAutopilotLearningMixin)`; `notify_manual_focus_change` llama a
  `super()` → `DriverAutopilotCore.notify_manual_focus_change`.
- En la reescritura, valorar convertir el mixin en una *traits*/interfaz o
  composición, dado que v2 no lo reutiliza.
- El pickle de snapshots usa `datetime` como clave de nombre; requiere que
  `TelemetrySnapshot` sea serializable.

## Advertencias / puntos de riesgo
- `_restart_thread` compara `_active` y relanza el hilo; llamado simultáneamente
  desde el propio bucle o desde UI puede duplicar hilos si `_active` cambia entre
  check y start (no hay lock en el restart).
- `_record_decision` deja `_current_decision` sin limpiar; la limpieza solo ocurre
  al evaluar o en `stop()`.
- `_evaluate_current_decision` usa buffer actual y puede evaluar con datos obsoletos.
- `capture_telemetry_snapshot` importa `TelemetrySnapshot` por referencia circular
  (import diferido dentro de la función).
- `export_learning_data` escribe con `open(filepath, 'w')` y `os.makedirs`; ruta
  relativa al CWD.

→ Volver al [índice](README.md)