# Driver Autopilot v1 (`autopilot/driver_autopilot.py`)

## Propósito
Selección automática del piloto/coche que se muestra en pantalla durante la
retransmisión. Combina puntuación heurística, vectorizada (NumPy), aprendizaje
ML (`LearningEngine`), predicciones LSTM opcionales y publicación de eventos en
el `EventBus`. Es la versión "standard" que integra `DriverAutopilotCore`
(base) + `DriverAutopilotLearningMixin` (ML).

## Rol en el sistema
- Lo consume `ServiceInitializer.create_autopilots()` (crea
  `DriverAutopilot(client, race_data, pinned_car, interval=10, use_enhanced=True, learning_enabled=use_ml)`).
- Se ejecuta en un hilo propio `daemon` (`_run_loop_v2` si el aprendizaje está
  activo, `_run_loop_sync` si no). Arranca además un hilo productor de datos
  (`RaceDataProducer`, herencia de `DriverAutopilotCore`).
- Consume: `LmuClient` (cambia foco vía `focus_driver`, consulta replay),
  `RaceDataService`, `PinnedCarService`, buffer `RaceDataBuffer`
  (productor/consumidor), y los componentes "enhanced" `RacePhaseCalculator`,
  `BattleTracker`, `ClassFocusTracker`, `OvertakePredictor`, `AutopilotSettings`,
  `VectorizedScorer`, y `core.LearningEngine`, `core.FeatureExtractor`,
  `core.FeedbackEvaluator`. Publica en `core.event_bus.EventBus` (singleton).
- Es consumido por `CameraAutopilot` (se suscribe a `on_focus_changed`).
- Bibliotecas: `loguru` (logs), `numpy` (vía `VectorizedScorer`), `threading`,
  `time`, `datetime`, dataclasses/enums.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `TelemetrySnapshot` (`@dataclass`) | Snapshots de estado para entrenar ML con decisiones humanas (persistidos en pickle). |
| `AutopilotCandidate` (`@dataclass`) | Candidato puntuado: `slot_id`, `driver_name`, `car_class`, `position`, `score`. |
| `DriverAutopilot(DriverAutopilotCore, DriverAutopilotLearningMixin)` | Autopilot de driver v1 completo: scoring, selección, bucles, eventos, ML, LSTM. |

## Inventario completo de funciones

### Dataclasses y flags de módulo
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `TelemetrySnapshot` | Snapshots ML de decisiones humanas | campos: `timestamp`, `human_selected_slot_id`, `human_selected_driver`, `cars_data`, `autopilot_candidates`, `autopilot_top_choice_slot_id`, `battle_intensities`, `gap_trends`, `position_scores`, `proximity_scores`, `race_phase`, `total_cars`, `lap_number`, `session_type` | instancia |
| `AutopilotCandidate` | Candidato con score | `slot_id`, `driver_name`, `car_class`, `position`, `score` | instancia |
| `LEARNING_COMPONENTS_AVAILABLE` | Flag import de `core.*` | — | `bool` |
| `ENHANCED_AVAILABLE` | Flag import de `RacePhase` | — | `bool` |
| `INCIDENT_DETECTOR_AVAILABLE` | Flag import de `IncidentDetector` | — | `bool` |
| `VECTORIZED_AVAILABLE` | Flag import del scorer vectorizado | — | `bool` |
| `LSTM_AVAILABLE` | Flag import de `LSTMPredictor`/`LSTMIntegrator`/`LSTMDataCollector` | — | `bool` |

### API pública
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `DriverAutopilot.__init__` | Configura aprendizaje, LSTM, cooldowns, compensación de clase, EventBus, stats. | `client: LmuClient`, `race_data: RaceDataService`, `pinned_car_service: PinnedCarService`, `interval: int = 10`, `use_enhanced: bool = True`, `learning_enabled: bool = True`, `ml_confidence_threshold: float = 0.2`, `shared_memory_reader=None` | — |
| `set_mode(mode: AutopilotMode)` | Cambia modo y publica evento STARTED/STOPPED. | `mode` | — |
| `get_mode()` | Devuelve modo actual. | — | `AutopilotMode` |
| `get_top_candidates_with_score()` | Top candidatos con score (vectorizado si disponible). | — | `List[AutopilotCandidate]` |
| `get_top3_candidates()` | Top 3 candidatos. | — | `List[AutopilotCandidate]` |
| `get_class_compensations()` | Factores de compensación de clase. | — | `dict` |
| `get_incidents()` | Incidentes recientes (siempre `[]` porque el detector REST está deshabilitado). | — | `List[Incident]` |
| `start()` | Arranca productor + hilo del bucle + publica `DRIVER_AUTOPILOT_STARTED`. | — | — |
| `stop()` | Evalúa decisión pendiente, guarda modelos, cierra hilo/productor, publica `DRIVER_AUTOPILOT_STOPPED`. | — | — |
| `on_impact_detected(magnitude: float, slot_id: int = 0)` | Marca `_impact_detected`, publica `ACCIDENT_DETECTED` y programa reset en 10 s. | `magnitude`, `slot_id` | — |
| `_reset_impact()` | Pone `_impact_detected = False` (vía `threading.Timer`). | — | — |

### Scoring
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_calculate_score(car: RaceCar)` | Puntuación de un coche (delega en enhanced o basic). | `car` | `float` |
| `_calculate_score_enhanced(car: RaceCar)` | Scoring detallado con fase/batallas/compensación (usado si `self._use_enhanced`). | `car` | `float` (clamp 0-100) |
| `_calculate_score_basic(car: RaceCar)` | Scoring simple sin enhanced. | `car` | `float` |
| `_get_top_candidates_vectorized(cars: List[RaceCar])` | Puntúa toda la parrilla con numpy (`VectorizedScorer.calculate_all_scores`) y aplica cooldown hard-exclude. | `cars` | `List[AutopilotCandidate]` |

### Selección de candidato
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_select_candidate()` | Selecciona mejor candidato (ML → random top5 → `_should_change_car` / mantener → mejor). | — | `Optional[AutopilotCandidate]` |
| `_select_with_ml(candidates: List[AutopilotCandidate])` | Predice vía `LearningEngine.predict_best_driver` y valida que el coche no esté parado/en boxes. | `candidates` | `Optional[AutopilotCandidate]` |

### Bucles de ejecución
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_run_loop_sync()` | Bucle síncrono sin aprendizaje (pin → candidato → focus → sleep). | — | — |
| `_run_loop_v2()` | Bucle con aprendizaje/LSTM/cooldown/interválo mínimo. | — | — |

### Focus y eventos
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_focus_on_car(slot_id: int)` | Cambia foco (override): registra `_last_focused_time`, actualiza feature extractor, tracker de clase, notifica callbacks y publica `FOCUS_CHANGED`. | `slot_id` | — |
| `_forward_incident(incident)` | Ruta de incidentes hacia callbacks (quedó en desuso con el detector deshabilitado). | `incident` | — |
| `_filter_problematic_cars(cars: List[RaceCar])` | Excluye coches sin `driver_name` (override del core). | `cars` | `List[RaceCar]` |

### Métodos de aprendizaje heredados del mixin (definidos en `driver_autopilot_learning.py`)
`_save_previous_state`, `_record_decision`, `_should_switch_early`, `_early_switch`,
`_evaluate_current_decision`, `_simple_evaluate`, `_update_stats`,
`_extract_features_for_car`, `_get_basic_features`, `get_learning_stats`,
`add_manual_feedback`, `get_current_decision_info`, `get_recent_decisions`,
`reset_learning`, `save_models`, `load_models`, `force_train`,
`export_learning_data`, `is_learning_enabled`, `is_trained`, `enable_learning`,
`disable_learning`, `_restart_thread`, `get_feature_importance`,
`notify_manual_focus_change`, `capture_telemetry_snapshot`,
`_save_telemetry_snapshot`.

## Funciones esenciales (explicación detallada)

### `_run_loop_v2` (bucle principal con aprendizaje)
- **Qué hace**: decide cada `self._interval` segundos (o intervalo aleatorio en
  modo random) a qué coche enfocar.
- **Algoritmo/pasos**:
  1. `_focus_start_time = datetime.now()`; `_save_previous_state()`.
  2. Si hay foco previo y `elapsed < self._interval`: `sleep(min(remaining, interval))` y continua.
  3. Si hay coche "pin" (`_pinned_car.is_pinned`) y distinto del foco → guarda estado, `_focus_on_car(pinned_id)`, `_record_decision`.
  4. Sino: `candidates = get_top_candidates_with_score()`. Si vacío → sleep e continue.
  5. Detecta replay (`_client.is_replay_active()`); en replay **no** ejecuta ML/LSTM.
  6. **LSTM** (si `_lstm_enabled` y no replay): filtra coches en pista, por cada coche llama `_lstm_predictor.update_car_state(car, cars, session_info, battle_intensity)` y `_lstm_collector.record_frame(...)` con ~16 features; después `_lstm_integrator.get_integrated_driver_scores(candidates, last_focus_slot, {})` **sobrescribe `c.score`** de cada candidato y reordena `candidates.sort(score desc)`.
  7. `candidate = _select_candidate()` (vuelve a puntuar internamente). Si no → sleep.
  8. Si el coche actual está en boxes → forzar cambio. Si no, `_should_change_car(last_focus_slot, candidate.slot_id, candidate.score, current_score)`.
  9. Si `candidate.slot_id != last_focus_slot and should_change` → `_save_previous_state()`, `_focus_on_car(candidate.slot_id)`, `_record_decision(...)` (omitido en replay salvo excepción).
  10. `interval = _get_next_interval()` (random 8-15 si `_random_mode`, si no `_interval`); `time.sleep(interval)`.
  11. Excepción → `logger.error` + `time.sleep(1)`.
- **Condiciones de salida**: `while self._active`; al parar, `stop()` pone
  `_active = False` y hace `join(timeout=2)`.
- **Por qué es imprescindible**: es el corazón que mueve el foco en producción.
- **Efectos secundarios**: publica `FOCUS_CHANGED` vía `_focus_on_car`; ajusta
  scores de candidatos con LSTM; registra decisiones de aprendizaje.

### `_get_top_candidates_vectorized` (pipeline de puntuación principal)
- **Qué hace**: produce la lista ordenada de `AutopilotCandidate`.
- **Algoritmo/pasos**:
  1. `_update_phase_and_battles(cars)`.
  2. Calcula `delta_seconds` para la compensación de clase.
  3. Detecta **FCY**: `is_fcy = (game_phase == 5 and yellow_flag != 0)`.
  4. Congela/descongela la acumulación de clase si `is_fcy or impact` (`freeze_accumulation`/`unfreeze_accumulation`).
  5. `register_classes(car_classes)` + `update_compensations(car_classes, delta_seconds)`.
  6. `overtake_predictor.update_lap_data(c)` por coche.
  7. `weights = _phase_calculator.get_phase_weights()` multiplicadas por
     `_settings.get_weights()` (por clave presente).
  8. Construye `battle_intensities` (slot → `intensity_score`) y
     `overtake_predictions` (solo `is_imminent`, chaser → `likelihood`).
  9. `class_adjustments = _class_focus_tracker.get_adjustment(class)` por clase.
  10. `cooldown_config = _settings.get_cooldown_config()` (40 s, umbral 0.8).
  11. Llama `scored = _vectorized_scorer.calculate_all_scores(cars, weights, phase, battle_intensities, overtake_predictions, focus_slot, focus_time_seconds, class_adjustments, cooldown_last_focused, cooldown_seconds, cooldown_intensity_threshold, cooldown_enabled)` → lista `(slot_id, score)` desc.
  12. **Cooldown hard-exclude**: si `cooldown_hard_exclude` y el slot fue enfocado hace menos de `cooldown_seconds` → descartado del resultado (no aparece).
- **Por qué es imprescindible**: alimenta tanto la selección del loop como la API pública `get_top_candidates_with_score`.
- **Efectos secundarios**: muta estado de phase/battle/class tracker; congela/descongela compensaciones.

### `VectorizedScorer.calculate_all_scores` (detalle del scoring, `vectorized_scorer.py`)
- `base_score = 50.0`.
- `position_scores = 1 - ((pos-1)/max(n-1,1))`; multiplicadores por gap a líder: `>45 → 0.3`, `25-45 → 0.5`, `12-25 → 0.75`; bonus ClosingLaps/Finish: top3 `*1.3`, top5 `*1.1` sobre el valor base.
- `proximity` vectorizado: gap frontal = `time_behind_next`, trasero = diferencia de `time_behind_leader` con el coche 1 posición detrás; `closest = min(...)` con cap en `3.0`; score `1 - closest/3.0`.
- `battle_scores = intensity * 20`; `overtake_scores = likelihood * 20`.
- Penalizaciones: `pitting * 30`; cooldown: si `(now - last_focused) < cooldown_seconds` y `battle_intensity < 0.8` → `penalty = (1 - elapsed/cooldown) * 25`.
- Ajuste de focus (solo slot enfocado): `<5 s → *0.6`, `<10 s → *0.8`, `>40 s → *1.2`.
- `class_scores = adjustment * 10` (ajuste en `[-0.15, +0.25]`).
- `final = (base + prox*w(proximity)*10 + pos*w(position)*10 + battle*w(battle) + overtake + class - pitting - cooldown) * focus_adj`, `clip(0,100)`.

### `_calculate_score_enhanced` (scoring no vectorizado equivalente)
- Misma fórmula: `score = 50 + proximity*w(proximity)*10 + position*w(position)*10 + battle*20 + overtake*20 + class_adj*10 - 30(pitting) - 200(stop)`, con `focus_time` `<5→*0.6`, `<10→*0.8`, `>40→*1.2` y `random.uniform(-1,1)`; clamp 0-100. Se usa cuando el scorer vectorizado no está disponible o `_use_enhanced=False`.

### `set_mode` y eventos
- `set_mode` publica `EventType.DRIVER_AUTOPILOT_STARTED` si `_active` o
  `DRIVER_AUTOPILOT_STOPPED` si no, con `{"mode": mode.value}`.
- `_focus_on_car` publica `FOCUS_CHANGED` con `{"slot_id", "driver_name", "position", "car_class"}` (atributos con `safe_getattr_safe`).
- `on_impact_detected` publica `ACCIDENT_DETECTED` con `{"magnitude", "slot_id"}`.
- Los eventos NO se publican con el singleton global: `self._event_bus = EventBus()` vuelve a la instancia singleton de `core/event_bus.py`.

### `_select_candidate` y `_select_with_ml`
- `_select_candidate`: si ML activo → `_select_with_ml`; si devuelve candidato, suma `stats['ml_decisions']`. Si no: modo random → `random.choice(candidates[:5])`; si hay foco previo y `_should_change_car(...)` → el mejor; si no se cambia → devuelve el candidato actual (mantener) o `None`; sin foco → `candidates[0]`. Suma `stats['fallback_decisions']`.
- `_select_with_ml`: extrae features del coche enfocado, llama
  `_learning_engine.predict_best_driver(features, self._last_focus_slot, candidate_slots)`; usa la predicción solo si `confidence >= self._ml_confidence_threshold` (default **0.2**) y el coche no está parado (`speed <= 0`) ni en boxes.

## Constantes / config relevante
- `self._interval = 10` (default), `_random_interval = (8, 15)`.
- `ml_confidence_threshold = 0.2` (default de v1).
- `scoring._class_compensation = {"Hypercar": 1.0, "LMP2_ELMS": 1.0, "LMP2": 1.0, "LMP3": 1.0, "GTE": 1.0, "GT3": 1.0}`.
- `ClassFocusTracker`: `_penalty_per_1s = -0.01`, `_compensation_per_800ms = 0.01`, `_max_penalty = -0.15`, `_max_compensation = 0.25`.
- Cooldown: `cooldown_seconds = 40`, `cooldown_intensity_threshold = 0.8`, `hard_exclude = True` (config de `AutopilotSettings`).
- LSTM: activo solo si `LSTM_AVAILABLE` y `os.getenv("LMU_USE_LSTM", "false") == "true"`; `LSTMPredictor(sequence_length=30, prediction_horizon=10)`, modelo `models/lstm/lstm_model.pt`, `LSTMIntegrator(lstm_weight=0.25, min_confidence=0.6)`, `LSTMDataCollector(save_dir="data/lstm_training", sequence_length=30, batch_size=50)`.
- `_mode` default `AutopilotMode.BALANCED`.
- Stats con claves: `total_decisions`, `ml_decisions`, `fallback_decisions`, `early_switches`, `avg_feedback`, `evaluations_done`, `overtakes_captured`, `time_improvements`.

## Notas para la reescritura
- `numpy` se usa en `VectorizedScorer` (arrays y operaciones vectorizadas); hay fallback python puro (`_fallback_scoring`).
- El patrón hilos Python daemon + `threading.Lock` (`_state_lock`, `_stats_lock`) protege estado compartido; en otros lenguajes usar mutex/semáforos del runtime.
- El `EventBus` es **singleton** en `core/event_bus.py`; la referencia local `self._event_bus = EventBus()` devuelve la misma instancia.
- `_current_focus_car` y `_last_focus_slot` son accedidos directamente por `CameraAutopilot` (acoplamiento débil).
- El aprendiz (`LearningEngine`) usa `record_decision(decision_type="driver", features, decision, feedback)` y `predict_best_driver(features, current_focus, candidate_slot_ids)`; entrenamiento automático cada `_experience_count % 100` y autosave cada `auto_save_threshold`.
- Modeo random: v1 coge de `candidates[:5]`; v2 de `candidates[:3]`.

## Advertencias / puntos de riesgo
- **No thread-safe fuera de locks**: `_current_focus_car`, `_last_focus_slot` y `_class_compensation_frozen` se leen/escriben desde el hilo y desde fuera (GUI), a veces sin lock.
- `get_incidents()` devuelve siempre `[]`; `_incident_detector` se deja explícitamente como `None` (detección por REST deshabilitada de propósito; solo se usa la de memoria compartida vía `on_impact_detected`).
- `_run_loop_sync` no respeta el intervalo mínimo ni cooldowns (solo se usa sin learning).
- El `sleep` del bucle se computa tras la iteración; el intervalo mínimo usa `_last_focus_change_time`, no el inicio del ciclo.
- El overtake predictor usa `pred.is_imminent` como filtro; si no hay predictor, `overtake_predictions` queda vacío.
- En `_focus_on_car`, `self._last_focused_time[slot_id]` es `datetime.now()`; el cooldown hard-exclude lo compara con `datetime.now().timestamp()` en `_get_top_candidates_vectorized` y usa el helper de seguridad para timestamps datetime/float.

→ Volver al [índice](README.md)