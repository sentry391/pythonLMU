# Camera Autopilot V2 (`autopilot/camera_autopilot_v2.py`)

## Propósito
Versión mejorada de `CameraAutopilot` (v1) con integración ML más agresiva:
umbral de confianza más bajo, evaluación de decisiones con `FeedbackEvaluator`
(tanto cámara como intervalos), entrenamiento automático y registro de
experiencias con `cars_before/cars_after`.

## Rol en el sistema
- `class CameraAutopilotV2(CameraAutopilot)` → hereda de v1. Reutiliza
  `_analyze_situation()`, `_select_camera()` y `_switch_camera()` del padre,
  pero redefine el bucle, features, decisiones, evaluación y API ML.
- Se ejecuta en hilo propio daemon con `_run_loop_v2`.
- Consume: `LmuClient`, `RaceDataService`, y ML (`core.FeatureExtractor`,
  `core.FeedbackEvaluator` con `DecisionOutcome`, `core.LearningEngine`).
- OJO: `start()` de v2 **no** llama a `super().start()`; `stop()` llama a
  `super().stop()`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `CameraAutopilotV2(CameraAutopilot)` | Autopilot de cámara con ML v2. |
| (importado) `DecisionOutcome` | Tipo de salida de `FeedbackEvaluator.evaluate_camera_decision`. |

## Inventario completo de funciones

### Ciclo de vida (overrides)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `CameraAutopilotV2.__init__` | Configura learning con `ml_confidence_threshold = 0.4` (comentario: bajado de 0.7). | `client: LmuClient`, `race_data: RaceDataService`, `driver_autopilot=None`, `switch_interval: int = 30`, `learning_enabled: bool = True`, `ml_confidence_threshold: float = 0.4` | — |
| `start()` | Marca `_active` y lanza hilo `_run_loop_v2` (sin `super().start()`). | — | — |
| `stop()` | Evalúa decisión pendiente, guarda modelos, luego `super().stop()`. | — | — |

### Bucle y decisión
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_run_loop_v2()` | Bucle ML: evalúa decisión previa, features, `_decide_with_learning`, intervalo ML, cambia si cámara distinta. | — | — |
| `_extract_features(cars)` | `FeatureExtractor.extract(RaceState, focused_car_id=...)` con weather según `session.raining` (`>0.5 → "rain"`, `>0.2 → "wet"`, si no `"dry"`). | `cars` | `Dict[str, float]` |
| `_get_basic_features(cars)` | Features sin ML: `gap_to_leader` (cars[0]), `gap_to_next` (cars[1]), `battle_intensity: 0.5` fijo, `pit_stop_count` (nº de coches en boxes). | `cars` | `Dict[str, float]` |
| `_decide_with_learning(features, cars)` | `predict_best_camera`; si `confidence >= 0.4` → `("ml", camera)`; si no → fallback → `("fallback", camera)`. | `features`, `cars` | `Tuple[str, str]` |
| `_get_ml_interval(features)` | `predict_camera_interval` con `confidence >= 0.4` o fallback. | `features` | `int` |
| `_calculate_fallback_interval(features)` | `battle_intensity > 0.7 → 20`; `> 0.4 → 15`; `is_fcy > 0.5 → 8`; `is_pitting > 0.5 → 15`; default `10`. | `features` | `int` |

### Registro y evaluación
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_record_decision(camera, features, decision_source, cars_state, interval_seconds=None)` | Guarda `_current_decision` con `cars_before` (por slot: position, time_behind_leader, pitting), `decision_time`; `total_decisions += 1`. | — | — |
| `_evaluate_current_decision()` | Si `elapsed < 5` sale. Feedback con `FeedbackEvaluator.evaluate_camera_decision(camera, situation, before_state, after_state, focused_car_id)` o `_simple_evaluate`; `record_decision("camera", ...)`; entrena cuando `camera_samples >= 100`. | — | — |
| `_simple_evaluate(camera, before, after)` | Base 0.5; `+0.1` por cada adelantamiento (pos_after < pos_before); si `camera == "PITSTOP"` y hay pitting → `+0.2`. Clamp 0-1. | `camera: str`, `before: List[Dict]`, `after: List[Dict]` | `float` |
| `_update_stats(feedback)` | Media incremental de `avg_feedback`. | `feedback: float` | — |

### API pública de aprendizaje (overrides/propiedades)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `get_learning_stats()` | `_stats` + stats del `LearningEngine`. | — | `Dict[str, Any]` |
| `get_recent_decisions(limit=10)` | Últimas decisiones (requiere que `_decision_history` esté poblado manualmente). | `limit` | `List[Dict]` |
| `export_learning_data(filepath="learning_data/camera_decisions.csv")` | `learning_engine.export_experiences_csv(filepath)`. | `filepath` | — |
| `reset_learning()` | `learning_engine.reset_learning()`, limpia historial/decisión/stats. | — | — |
| `save_models()` / `load_models()` | `learning_engine.save()` / `.load()`. | — | `bool` |
| `force_train()` | `learning_engine.train()`. | — | `bool` |
| `is_learning_enabled` (property) | Flag. | — | `bool` |
| `is_trained` (property) | `learning_engine._is_trained`. | — | `bool` |
| `enable_learning()` / `disable_learning()` | Enciende/apaga componentes. | — | — |
| `get_feature_importance()` | Importancia de features. | — | `Dict[str, float]` |

## Funciones esenciales (explicación detallada)

### `_run_loop_v2` (bucle v2)
- **Qué hace**: cambia de cámara cada intervalo ML.
- **Algoritmo/pasos**:
  1. Crea un `asyncio.new_event_loop()` por iteración (con `finally: loop.close()`).
  2. Si hay `_current_decision` → `_evaluate_current_decision()`.
  3. Coches del `RaceDataService`; vacío → sleep e continue.
  4. `features = _extract_features(cars)`; añade `time_since_camera_change = time.time() - _last_camera_change_time`.
  5. `camera, source = _decide_with_learning(features, cars)`; `interval = _get_ml_interval(features)`.
  6. Si `camera != _current_camera` → `_switch_camera(camera)`, `_last_camera_change_time = time.time()`, `_record_decision(...)`.
  7. `time.sleep(interval)`.
- **Condiciones de salida**: `while self._active`.
- **Por qué es imprescindible**: es el bucle productivo de v2.
- **Efectos secundarios**: evalúa y limpia `_current_decision`; registra eventos ML; crea/destruye event loop por iteración.

### `_extract_features(cars)` (diferencias v1)
- `cars_dict` incluye `driver_name`, `best_lap_time` y `car_class` (v1 no).
- `track_status = 'green'` siempre; `weather` derivado de `session.raining`.
- `focused_car_id` se toma de `self._current_decision.get('target_slot_id')` (campo que **no** se rellena en `_record_decision` → suele ser `None`).
- `lap_number = cars[0].laps_completed`.

### `_evaluate_current_decision`
- Descarta si `elapsed < 5` s desde `decision_time`.
- Construye `cars_after` con `{slot_id, position, time_behind_leader, pitting}`.
- Si `self._feedback_evaluator` disponible: `outcome = evaluate_camera_decision(...)`; acepta tanto tupla `(feedback, reasons)` como objeto con `.score`/`.reasons`.
- Sino `feedback = _simple_evaluate(camera, before, after)`.
- `record_decision("camera", features, decision, feedback, interval_seconds)`.
- Auto-entreno: cuando `stats['camera_samples'] >= 100 and not stats['is_trained']` → `train()`.

## Constantes / config relevante
- `switch_interval = 30` (default) y `ml_confidence_threshold = 0.4` (comentario:
  "Lowered from 0.7 for more ML usage").
- Umbral intervalo ML: `confidence >= 0.4`.
- Fallback interval: FCY → 8; pitting → 15; battle alta → 20/15; default 10.
- NOTA: v2 **no** aplica el mínimo de 8 s entre cambios (v1 sí). Cualquier cámara
  distinta dispara switch en la misma iteración.
- Entreno automático de cámara con `camera_samples >= 100`.

## Notas para la reescritura
- Diferencias clave v2 vs v1:
  - Umbral ML 0.4 (vs 0.5) y `switch_interval` 30 (vs 15).
  - Elimina el chequeo de `paused`/replay y el mínimo de 8 s del bucle.
  - Features con weather real (`raining`) y `best_lap_time`/`car_class`.
  - `_record_decision` guarda `cars_before` para evaluación antes/después (v1 no).
  - `_evaluate_current_decision` usa `FeedbackEvaluator.evaluate_camera_decision`.
  - `_simple_evaluate` cuenta adelantamientos entre antes/después.
  - No llama a `super().start()` (no arranca nada extra) y sí a `super().stop()`.
- `_decision_history` de v2 **nunca se rellena** en `_evaluate_current_decision`
  (solo lo resetea `reset_learning`); `get_recent_decisions` dependerá de quien
  lo alimente externamente.
- El `focused_car_id` de `_extract_features` lee `_current_decision.get('target_slot_id')`, clave que no se escribe en `_record_decision` → inconsistencia a corregir.

## Advertencias / puntos de riesgo
- Cambiar de cámara sin mínimo de 8 s puede producir "flapping" (oscilación rápida) si el ML alterna predicciones.
- `asyncio.new_event_loop()`/`close()` por iteración es un antipatrón de rendimiento.
- Se accede a `learning_engine._is_trained` (estado privado del motor).
- No hay pausa para replays en v2 (a diferencia de v1), por lo que podría cambiar cámaras durante una reproducción.
- `get_recent_decisions` rompe si `_decision_history` está vacío y usa slicing sin protección de longitud (devuelve [] correctamente por corte, pero no hay registros nunca salvo inyección externa).
- `stop()` guarda modelos solo si hay `_learning_engine`.

→ Volver al [índice](README.md)