# Camera Autopilot v1 (`autopilot/camera_autopilot.py`)

## Propósito
Selección automática de la cámara de retransmisión en función de la situación de
carrera (líder, batalla, pit stop, incidente, FCY). Estilo C# (probabilidades y
priorities por situación), con aprendizaje ML opcional para elegir cámara e
intervalo. Se suscribe a los cambios de foco del `DriverAutopilot`.

## Rol en el sistema
- Lo crea `ServiceInitializer.create_autopilots()` como
  `CameraAutopilot(client, race_data, driver_autopilot, switch_interval=15, learning_enabled=use_ml)`.
- Se ejecuta en hilo propio daemon: `_run_loop_v2` (learning) o `_run_loop_sync`.
- Consume: `LmuClient` (`change_camera(name, cycle=...)`), `RaceDataService`
  (`get_leader`, `get_latest_race_data`), el `DriverAutopilot` (lee
  `_current_focus_car` y se suscribe a `on_focus_changed`), y ML optativo
  `core.FeatureExtractor`, `core.FeedbackEvaluator`, `core.LearningEngine`.
- Bibliotecas: `loguru`, `threading`, `time`, `random`, `datetime`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `CameraAutopilot` | Autopilot de cámara v1 (estilo C#). |
| (constante) `AVAILABLE_CAMERAS` | Presets: `CIRCUITO` (id 1), `Piloto` (2), `Parachoques` (3), `Persecucion` (4), `PITSTOP` (5), `SWINGMAN` (6). |
| (constante) `PRIORITIES` | Cámaras preferidas por situación. |

## Inventario completo de funciones

### API pública y estado
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `CameraAutopilot.__init__` | Configura learning, suscripción a focus del driver, estado, probabilidades C#. | `client: LmuClient`, `race_data: RaceDataService`, `driver_autopilot=None`, `switch_interval: int = 15`, `learning_enabled: bool = True`, `ml_confidence_threshold: float = 0.5` | — |
| `is_active` (property) | Estado activo. | — | `bool` |
| `is_paused()` | ¿Pausado (replays)? | — | `bool` |
| `pause()` / `resume()` | Pausa/continúa el autopilot. | — | — |
| `current_camera` (property) | Nombre de la cámara actual. | — | `str` |
| `get_available_cameras()` (classmethod) | Nombres de `AVAILABLE_CAMERAS`. | — | `List[str]` |
| `start()` / `stop()` | Arranca/para el hilo; `stop` evalúa decisión pendiente y guarda modelos. | — | — |

### Situación y selección de cámara
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_analyze_situation()` | Clasifica la situación: `"fcy"`, `"incident"`, `"pit_stop"`, `"battle"`, `"race_leader"`, `"default"`. | — | `str` |
| `_select_camera(situation)` | Elige cámara por situación usando `self._random.randint(0,99)`. | `situation: str` | `str` |
| `_switch_camera(camera)` | `client.change_camera(camera, cycle=(camera.upper() == "CIRCUITO"))`; actualiza estado y feature extractor. | `camera: str` | — |
| `set_camera(camera)` | Cambio manual (siempre `cycle=False`). | `camera: str` | `bool` |
| `_get_current_focused_car(cars)` | Coche enfocado por el driver (`_current_focus_car`) si es válido; si no, primer coche no problemático. | `cars` | `Optional[RaceCar]` |

### Eventos externos y callbacks
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `on_flag_status_changed(phase, yellow_flag)` | Pone `_is_full_course_yellow = (phase == 5 or yellow_flag != 0)`. | `phase: int`, `yellow_flag: int` | — |
| `on_impact_detected(magnitude, slot_id=0)` | Marca impacto y timestamp (`datetime.now().timestamp()`). | `magnitude: float`, `slot_id: int` | — |
| `_on_focus_changed(car)` | Callback suscrito a `DriverAutopilot.on_focus_changed`; guarda `_current_car`. | `car: RaceCar` | — |

### Bucles
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_run_loop_sync()` | Bucle sin learning: `_analyze_situation` + `_select_camera`; cambia si `elapsed > 8` y cámara distinta; `sleep(switch_interval)`. Respeta `_paused`. | — | — |
| `_run_loop_v2()` | Bucle con learning: evalúa decisión previa, features, `_decide_with_learning`, intervalo ML, mínimo 8 s entre cambios. | — | — |

### Aprendizaje
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_extract_features(cars)` | `FeatureExtractor.extract(RaceState, focused_car_id)` o fallback `_get_basic_features`. | `cars` | `Dict[str, float]` |
| `_get_basic_features(cars)` | Features sin ML: `position`, `time_behind_leader`, `time_behind_next`, `battle_intensity` (1.0 si gap<3, si no 0.5), `is_fcy`, `is_pitting`. | `cars` | `Dict[str, float]` |
| `_decide_with_learning(features, cars)` | `predict_best_camera`; si `confidence >= _ml_confidence_threshold` (0.5) devuelve `("ml", camera)`; si no, fallback `_analyze_situation`+`_select_camera` → `("fallback", camera)`. | `features`, `cars` | `tuple` `(camera, source)` |
| `_get_ml_interval(features)` | `predict_camera_interval` con `confidence >= 0.4` o fallback. | `features` | `int` |
| `_calculate_fallback_interval(features)` | Intervalo heurístico: FCY→15; pitting→15; `battle_intensity > 0.7→8`; `> 0.4→10`; default `_switch_interval`. | `features` | `int` |
| `_record_decision(camera, features, decision_source, cars_state, interval_seconds)` | Guarda `_current_decision` (`camera`, `timestamp`, `features`, `decision_source`, `interval_seconds`); `total_decisions += 1`. | — | — |
| `_evaluate_current_decision()` | Feedback vía `_simple_evaluate`, `_update_stats`, `record_decision("camera", ...)` y añade a `_decision_history`. | — | — |
| `_simple_evaluate(focused_car, cars)` | Base 0.5; `pos <= 3 → +0.2`; `0 < gap < 2 → +0.15`; pitting → -0.1. Clamp 0-1. | `focused_car: RaceCar`, `cars` | `float` |
| `_update_stats(feedback)` | Media incremental de `avg_feedback`. | `feedback: float` | — |
| `get_learning_stats()` | Stats + `learning_enabled` + `is_trained`. | — | `Dict[str, Any]` |
| `add_manual_feedback(feedback)` | Feedback manual sobre `_current_decision`. | `feedback: float` | `bool` |
| `get_current_decision_info()` | Info de decisión actual. | — | `Optional[Dict]` |
| `get_recent_decisions(limit=10)` | Últimas decisiones. | `limit` | `List[Dict]` |
| `export_learning_data(filepath="learning_data/camera_decisions.csv")` | CSV `timestamp,camera,decision_source,feedback`. | `filepath` | — |
| `reset_learning()` / `save_models()` / `load_models()` / `force_train()` | Reset/guardar/cargar/entrenar del `LearningEngine`. | — | — |
| `is_learning_enabled()` / `is_trained()` | Estado. | — | `bool` |
| `enable_learning()` / `disable_learning()` | Alternan flag y `_restart_thread()`. | — | — |
| `_restart_thread()` | Reinicia el hilo con `_run_loop_v2` o `_run_loop_sync` según learning. | — | — |
| `get_feature_importance()` | Importancia de features del modelo. | — | `Dict[str, float]` |

## Funciones esenciales (explicación detallada)

### `_analyze_situation()`
- **Qué hace**: decide el estado de la carrera para escoger cámara.
- **Algoritmo/pasos**:
  1. `_is_full_course_yellow → "fcy"`.
  2. Si `_impact_detected` y `elapsed < 10` desde `_last_impact_time` → `"incident"` (si pasaron 10 s, resetea la flag).
  3. Sin líder → `"default"`; sin coches → `"default"`.
  4. `current_car = _get_current_focused_car(cars)`.
  5. Si el coche enfocado está en boxes: toma un coche que no esté en boxes; si no hay ninguno → `"pit_stop"`.
  6. `gap_front = time_behind_next`, `gap_rear = lap_delta`; `in_battle = (0 < gap_front < 1.2) or (0 < gap_rear < 1.2)`.
  7. Si `in_battle → "battle"`; si no → `"race_leader"`.
- **Por qué es imprescindible**: es la entrada de todo el sistema de cámara v1.

### `_select_camera(situation)` (probabilidades reales)
- `_is_full_course_yellow → "CIRCUITO"`.
- Impacto <10 s → `"SWINGMAN"`.
- `current_car.is_pitting → "PITSTOP"` (filtro previo de coches con datos válidos).
- `battle`: `0 < gap_front < 0.5 → "Piloto"`; `<1.0 → "SWINGMAN" 25% / "CIRCUITO" 75%`; resto → `"SWINGMAN" 15% / "CIRCUITO" 85%`.
- `pit_stop → "PITSTOP"`.
- `incident → "SWINGMAN" 70% / "CIRCUITO" 30%`.
- `fcy → "CIRCUITO"`.
- default → `"SWINGMAN" 10% / "CIRCUITO" 90%`.
- Los `PRIORITIES` de clase son informativos (no se consumen directamente en `_select_camera`).

### `_switch_camera(camera)`
- `cycle = (camera.upper() == "CIRCUITO")` — solo el circuito cicla; SWINGMAN y el resto no.
- `success = client.change_camera(camera, cycle=cycle)`; si éxito actualiza `_current_camera` y `_last_switch_time` y `feature_extractor.update_camera_change_time()`.

### `_run_loop_v2` (bucle con aprendizaje)
- **Algoritmo/pasos**:
  1. Evalúa decisión previa si existe.
  2. Coches del `RaceDataService`; sin coches → sleep e continue.
  3. Detecta replay (`_client.is_replay_active()`); si `_paused` (replay) → sleep e continue.
  4. `features = _extract_features(cars)`; añade `time_since_camera_change`.
  5. `camera, source = _decide_with_learning(features, cars)`; `interval = _get_ml_interval(features)`.
  6. Si `time_since_change >= 8` y `camera != _current_camera` → `_switch_camera(camera)`, `_last_camera_change_time = time.time()`, y (si no replay) `_record_decision(...)`.
  7. `time.sleep(interval)`.
- **Por qué es imprescindible**: la v1 con learning funciona aquí.

## Constantes / config relevante
- `switch_interval = 15` (default); mínimo entre cambios: **8 s**.
- `ml_confidence_threshold = 0.5`; intervalo ML aceptado con `confidence >= 0.4`.
- Probabilidades C#: `BASE_CIRCUIT = 90`, `BASE_PILOT = 10`, `GT3_CIRCUIT = 95`, `BATTLE_PILOT_STRONG = 15`, `BATTLE_PILOT_MEDIUM = 7` (definidas como atributos, no usadas directamente en `_select_camera`).
- `PRIORITIES`: `race_leader`, `battle`, `default → [CIRCUITO, Piloto, SWINGMAN]`; `pit_stop → [PITSTOP]`; `incident → [CIRCUITO, SWINGMAN]`; `fcy → [CIRCUITO]`.
- `LearningEngine(max_memory=2000, model_dir="models/camera")`.
- Impacto/incidente: ventana de 10 s; FCY detectada cuando `phase == 5 or yellow_flag != 0`.

## Notas para la reescritura
- Las probabilidades y `PRIORITIES` son configurables; conviene sacarlas a un
  fichero de config en la reescritura.
- El cálculo `cycle` por nombre es frágil (depende del string `"CIRCUITO"`).
- Aprendizaje: `predict_best_camera(features, current_camera)` y `predict_camera_interval(features)` del `LearningEngine`; intervalos posibles 8/10/15/20/25.
- `random.Random()` local para reproducibilidad opcional; en otros lenguajes usar el RNG de la librería estándar.
- `_paused` y `is_replay_active()` son dos mecanismos distintos con el mismo fin (replays).
- `_evaluate_current_decision` registra incluso con learning deshabilitado si hay engine (comentario del código).

## Advertencias / puntos de riesgo
- El callback `_on_focus_changed` guarda `_current_car` pero `_analyze_situation` vuelve a resolver el coche con `_get_current_focused_car`; puede haber desincronía.
- `skill`: `_select_camera` asume `cars[0]` tras filtrar; hay accesos a `is_pitting`/`time_behind_next` con try/except (datos opcionales).
- `_evaluate_current_decision` depende de `_current_car` que puede quedar desactualizado tras un cambio manual.
- `_record_decision` se llama solo cuando hay switch; si llevan >8 s con la misma cámara no hay evaluaciones nuevas.
- Las probabilidades de `battle` leen `gap_front` de `time_behind_next` pero la verificación previa en `_analyze_situation` incluye también `lap_delta` (inconsistencia posible).
- `stop()` guarda los modelos solo si hay `_learning_engine`; el `join(timeout=2)` puede dejar el hilo terminando.

→ Volver al [índice](README.md)