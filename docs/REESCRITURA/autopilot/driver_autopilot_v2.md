# Driver Autopilot V2 (`autopilot/driver_autopilot_v2.py`)

## Propósito
Versión mejorada de `DriverAutopilot` (v1) con integración ML más profunda:
reemplaza la puntuación estática por una mezcla ML+heurística, evalúa decisiones
con `FeedbackEvaluator`, implementa cambios anticipados (`_should_switch_early`) y
cambios por aburrimiento ("boredom"), y aprende qué features predicen el interés
del espectador. Hereda de v1.

## Rol en el sistema
- `class DriverAutopilotV2(DriverAutopilot)` → hereda de `DriverAutopilot`
  (que hereda de `DriverAutopilotCore` + `DriverAutopilotLearningMixin`). No usa
  el buffer de datos: consulta `self._race_data.get_latest_race_data()` directo.
- Se ejecuta en hilo propio daemon con `_run_loop_v2` (idéntico nombre que el de
  v1 pero implementación distinta).
- Consume: `LmuClient`, `RaceDataService`, `PinnedCarService`, y ML
  (`core.FeatureExtractor`, `core.FeedbackEvaluator`, `core.LearningEngine`).
- OJO: `start()` de v2 **no** llama a `super().start()` (no arranca el
  productor de buffer ni publica eventos); `stop()` llama a `super().stop()`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `DriverAutopilotV2(DriverAutopilot)` | Autopilot de driver con scoring mixto ML y evaluación avanzada de decisiones. |
| (importado) `AutopilotMode`, `AutopilotCandidate` | Reexportados desde `autopilot.driver_autopilot`. |

## Inventario completo de funciones

### Ciclo de vida (overrides)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `DriverAutopilotV2.__init__` | Configura aprendizaje con `ml_confidence_threshold = 0.6` por defecto. | `client: LmuClient`, `race_data: RaceDataService`, `pinned_car_service: PinnedCarService`, `interval: int = 10`, `use_enhanced: bool = True`, `learning_enabled: bool = True`, `ml_confidence_threshold: float = 0.6` | — |
| `start()` | Marca `_active`, lanza hilo `_run_loop_v2` (sin llamar a `super().start()`). | — | — |
| `stop()` | Evalúa decisión pendiente, guarda modelos, luego `super().stop()`. | — | — |

### Bucle y selección
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_run_loop_v2()` | Bucle principal con evaluación previa, cambios anticipados, pin, selección con ML, boredom y force change. | — | — |
| `_get_candidates_with_ml()` | Puntos base con `_calculate_score` + mezcla ML si el motor está entrenado (`_is_trained`). | — | `List[AutopilotCandidate]` |
| `_select_candidate_v2(candidates)` | Selección: random top3 o `candidates[0]`. | `candidates` | `Optional[AutopilotCandidate]` |
| `_save_previous_state()` | Guarda `position`, `time_behind_leader`, `best_lap_time`, `laps_completed`, `pitting` por slot (sin buffer). | — | — |
| `_record_decision(slot_id)` | Guarda `_current_decision` con `decision_time` y `cars_before`; fija `_focus_start_time`, `_action_detected=False`; suma `total_decisions`. | `slot_id` | — |

### Cambio anticipado y evaluación
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_should_switch_early()` | True si: coche ya no existe; enfocado en boxes >5 s; o (tras 15 s) hay candidato un 30% mejor. Si hay `_action_detected`, se mantiene. | — | `bool` |
| `_early_switch()` | Suma `early_switches`, `_evaluate_current_decision()`, `_action_detected=False`. | — | — |
| `_evaluate_current_decision()` | Evalúa con `FeedbackEvaluator.evaluate_driver_decision` o `_simple_evaluate`; registra experiencia; podría llamar `train()` cuando `driver_samples >= 100` y no entrenado. | — | — |
| `_simple_evaluate(slot_id, before, after)` | Fallback heurístico: base 0.5; overtake (pos_after < pos_before) → +0.3; mejor `best_lap_time` → +0.1; pitting → -0.2. Clamp 0-1. | `slot_id: int`, `before: Dict[int, Dict]`, `after: Dict[int, Dict]` | `float` |

### Features y scoring
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_extract_features_for_car(car, all_cars)` | Construye `RaceState` con dicts de coches + sesión (`get_session_info()`) y llama `FeatureExtractor.extract(race_state, focused_car_id=car.slot_id)`. | `car`, `all_cars` | `Dict[str, float]` |
| `_get_basic_features(car)` | Features mínimas: `position`, `gap_to_leader`, `gap_to_next`, `battle_intensity` (1.0 si gap<3, si no 0.5). | `car` | `Dict[str, float]` |
| `_calculate_score(car)` | Override del score: base `100 - position*5`, comp de clase, bonus de batalla por tramos, posición_change, vueltas rápidas, penalización de boxes. | `car: RaceCar` | `float` |
| `_update_stats(feedback)` | Media incremental de `avg_feedback`. | `feedback: float` | — |

### API pública de aprendizaje (overrides/propiedades)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `get_learning_stats()` | `_stats` + stats del `LearningEngine`. | — | `Dict[str, Any]` |
| `reset_learning()` | `learning_engine.reset_learning()`, limpia `_current_decision` y `_stats`. | — | — |
| `save_models()` / `load_models()` | `learning_engine.save()` / `.load()`. | — | `bool` |
| `force_train()` | `learning_engine.train()`. | — | `bool` |
| `export_learning_data(filepath="learning_data/driver_decisions.csv")` | `learning_engine.export_experiences_csv(filepath)`. | `filepath` | — |
| `is_learning_enabled` (property) | Flag. | — | `bool` |
| `is_trained` (property) | `learning_engine._is_trained`. | — | `bool` |
| `enable_learning()` / `disable_learning()` | Enciende/apaga componentes. | — | — |
| `get_feature_importance()` | Importancia de features. | — | `Dict[str, float]` |

## Funciones esenciales (explicación detallada)

### `_run_loop_v2` (bucle v2)
- **Qué hace**: decide el foco cada intervalo integrando ML y evaluación previa.
- **Algoritmo/pasos**:
  1. Si hay `_current_decision` y `_action_detected` y `_should_switch_early()` → `_early_switch()` y `continue`.
  2. Si hay `_current_decision` → `_evaluate_current_decision()`.
  3. Crea y cierra un `asyncio.new_event_loop()` en cada iteración (para el `finally: loop.close()`).
  4. Pin activo y distinto → `_save_previous_state()`, `_focus_on_car(pinned_id)`, `_record_decision(pinned_id)`.
  5. Sino: `candidates = _get_candidates_with_ml()`; `candidate = _select_candidate_v2(candidates)`.
  6. Si candidato y hay foco previo: calcula `current_score`; **boredom**: si
     `since_last >= _phase_calculator.get_min_stay_time() * 2` → `force_change=True`
     y si el mejor es el actual, coge el 2º mejor.
  7. `should_change = _should_change_car(last_focus_slot, candidate.slot_id, candidate.score, current_score)`.
  8. Si `(candidate.slot_id != last_focus_slot or force_change) and should_change` → `_save_previous_state()`, `_focus_on_car(candidate.slot_id)`, `_record_decision(candidate.slot_id)`.
  9. `_update_boredom()`; `interval = _get_next_interval()`; `time.sleep(interval)`.
- **Condiciones de salida**: `while self._active`.
- **Por qué es imprescindible**: es el bucle productivo de v2.
- **Efectos secundarios**: evalúa/limpia `_current_decision`; entrena el modelo
  si acumula muestras; crea/destruye un event loop asyncio por iteración.

### `_get_candidates_with_ml` (score mixto)
- **Qué hace**: listado de candidatos con score base + mezcla ML.
- **Algoritmo/pasos**:
  1. `cars = self._race_data.get_latest_race_data()`; vacío → `[]`.
  2. Por coche: `base_score = _calculate_score(car)`.
  3. Si `_learning_enabled` y `_learning_engine._is_trained`:
     `predicted_score, ml_confidence = predict_best_driver(features, last_focus_slot, [c.slot_id...])`.
     - Si `ml_confidence >= self._ml_confidence_threshold` (0.6):
       `enhanced_score = base_score * 0.4 + predicted_score * 100 * 0.6`; `stats['ml_decisions'] += 1`.
     - Si no → `enhanced_score = base_score`.
  4. Ordena desc por `score`.
- **Por qué es imprescindible**: es donde v2 "mezcla" ML con heurística.
- **Efectos secundarios**: muta `_stats['ml_decisions']`.

### `_calculate_score` (override de scoring)
- `base_score = 100 - position * 5`.
- Compensación de clase: `comp = 1.0 + class_focus_tracker.get_adjustment(car_class_str)` (o 1.0 sin tracker).
- Battle bonus: `0 < time_behind_next < 1.0 → 25`; `<2.0 → 20`; `<3.0 → 15`; `pos <= 3 y gap a líder < 5 → +15`; `position_change > 0 → + position_change * 5`; `last_lap_time < best_lap_time * 1.02 (ambos >0) → +10`.
- Penalización: `pitting → -30`.
- Devuelve `(base_score * comp) + battle_bonus - pit_penalty`.

### `_evaluate_current_decision`
- Descarta si `elapsed < 5` segundos. Compara `cars_before` vs `cars_after`
  (dicts {slot → position/time_behind_leader/best_lap_time/laps_completed/pitting}).
- Si learning y `FeedbackEvaluator`: `outcome = evaluate_driver_decision(slot_id, before_cars, after_cars, before_focused_time, after_focused_time)` → `feedback = outcome.score`.
- Sino `feedback = _simple_evaluate(...)`.
- `record_decision("driver", features, slot_id, feedback)` y entrena al llegar a
  `driver_samples >= 100` sin estar entrenado.

## Constantes / config relevante
- `ml_confidence_threshold = 0.6` (default; v1 usa 0.2).
- `interval = 10`; mezcla ML `0.4/0.6`; umbral "better candidate" `1.3` (30%).
- `_should_switch_early`: `elapsed < 8 → False`; pitting >5 s → cambio; tras 15 s
  revisa candidatos.
- Boredom: `force_change` cuando `since_last >= min_stay * 2`.
- `LearningEngine(max_memory=2000, model_dir="models/driver")`; puertas de entreno en v2: `driver_samples >= 100`.

## Notas para la reescritura
- v2 NO usa `RaceDataBuffer`/`RaceDataProducer` ni `get_cars_from_buffer()`; accede
  directamente a `RaceDataService`. En la reescritura, mantener coherencia de
  fuente de datos entre v1 y v2.
- Diferencias clave v2 vs v1:
  - `start()` no arranca productor ni publica `EventBus` (no se publican `STARTED/STOPPED/FOCUS_CHANGED/ACCIDENT_DETECTED` desde v2).
  - Sin `VectorizedScorer`, sin cooldown explicitado, sin LSTM.
  - `_record_decision`/`_evaluate_current_decision`/`_simple_evaluate`/`_get_basic_features` redeclarados con semántica propia (no usa el mixin).
  - `_save_previous_state` distinta (sin `_state_lock`).
  - `_current_decision` usa `'decision_time'` y `'cars_before'` (v1 usa `'timestamp'` y `'cars_state'`).
- `asyncio.new_event_loop()` dentro del bucle es un antipatrón a replicar con cuidado en la reescritura (crea y cierra un loop por iteración).

## Advertencias / puntos de riesgo
- Sin `super().start()` en `start()`: si se arranca v2, `_data_producer` nunca corre y todo se lee de `RaceDataService` directo. V2 también omite `_active=False` del `super().start()` (lo pone él mismo).
- `import datetime` dentro de `_run_loop_v2` (import local) coexiste con el `from datetime import datetime` del módulo; en la reescritura unificar.
- `learning_engine._is_trained` y `._is_trained` se leen como atributo "privado" (acoplamiento al inner state del motor).
- `force_change` permite cambiar aunque el ratio no supere el umbral (rompe el cooldown implícito de `_should_change_car`).
- No hay protecciones con locks en `_stats` de v2; si otro hilo leyera stats durante la escritura podría ver inconsistencias.
- `_should_switch_early` no comprueba replay; puede generar decisiones espurias durante replay.

→ Volver al [índice](README.md)