# LearningEngine (`core/learning_engine.py`)

## Propósito
Núcleo del sistema de autoaprendizaje del broadcasting autónomo: almacena
"experiencias" de decisiones, entrena modelos ML (RandomForest de scikit-learn)
para decidir cámara y piloto, predice, y persiste modelos en disco. Incluye
metadatos de métricas y exportación a CSV.

## Rol en el sistema
- **Qué lo consume**: el módulo de autopilot/decisiones (para predecir cámara,
  intervalo y piloto a enfocar) y el feedback evaluator (que alimenta feedback).
- **Qué consume él**: nada de otros módulos internos; usa scikit-learn (`sklearn`),
  `numpy`, `joblib` (opcional) y Stdlib (`json`, `pickle`, `csv`, `threading`).
- **Cuándo se ejecuta**: bajo demanda; hay un entrenamiento incremental automático
  cada 100 experiencias registradas y auto-guardado cada `auto_save_threshold`
  (500) experiencias en un hilo en segundo plano (`save_async`).
- **Dependencias importantes**: `sklearn.ensemble.RandomForestClassifier`,
  `RandomForestRegressor`, `sklearn.preprocessing.StandardScaler`,
  `sklearn.model_selection.train_test_split` (importado pero no usado),
  `numpy`, `joblib`. Todas son opcionales (graceful degradation).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `Experience` | Dataclass: un registro de decisión (features, decisión, feedback, intervalo) |
| `ModelMetrics` | Dataclass: precisión/muestras de cada modelo, última fecha de entrenamiento |
| `LearningEngine` | Motor principal: memoria de experiencias, entrenamiento, predicción, persistencia |

## Inventario completo de funciones

### `Experience` (dataclass)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `Experience.to_dict` | Serializa la experiencia; convierte `decision` Enum a `.value`; aplica `asdict` | — | `Dict[str, Any]` |
| `Experience.from_dict` | Reconstruye desde dict parseando `timestamp` ISO a `datetime` | `data: Dict[str, Any]` | `Experience` |
| `Experience.feature_vector` | Property: `np.array` de los valores de `features` | — | `np.ndarray` (lanza `ImportError` sin numpy) |

### `ModelMetrics` (dataclass)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ModelMetrics.to_dict` | Serializa (timestamps a ISO) | — | `Dict[str, Any]` |
| `ModelMetrics.from_dict` | Reconstruye desde dict tolerando errores de fecha | `data` | `ModelMetrics` |

### `LearningEngine`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `LearningEngine.__init__` | Configura memoria, modelos, métricas y carga modelos existentes | `max_memory=1000, model_dir="models", auto_save_threshold=500` | — |
| `LearningEngine.is_trained` | Indica si los modelos han sido entrenados/cargados | — | `bool` |
| `LearningEngine.record_decision` | Registra una decisión + feedback en memoria y dispara auto-train/save | `decision_type, features, decision, feedback, interval_seconds=None` | `str` (experience_id) |
| `LearningEngine.train` | Entrena los modelos que tengan muestras suficientes | — | `bool` (éxito) |
| `LearningEngine._train_camera_model` | Entrena `RandomForestClassifier` para elegir cámara | — | — |
| `LearningEngine._train_driver_model` | Entrena `RandomForestRegressor` para puntuar pilotos | — | — |
| `LearningEngine._train_interval_model` | Entrena clasificador para el intervalo de cambio de cámara | — | — |
| `LearningEngine.predict_best_camera` | Predice mejor cámara y confianza | `features, current_camera=None` | `Tuple[Optional[str], float]` |
| `LearningEngine.predict_camera_interval` | Predice mejor intervalo entre cambios | `features` | `Tuple[Optional[int], float]` |
| `LearningEngine.predict_best_driver` | Predice el mejor `slot_id` a enfocar y su score | `features, current_focus=None, candidate_slot_ids=None` | `Tuple[Optional[int], float]` |
| `LearningEngine.get_feature_importance` | Importancias de features del modelo de cámara | — | `Dict[str, float]` |
| `LearningEngine.get_model_status` | Estado de carga de cada modelo | — | `Dict[str, str]` |
| `LearningEngine.get_learning_stats` | Estadísticas de aprendizaje | — | `Dict[str, Any]` |
| `LearningEngine._check_and_train` | Entrena si hay suficientes muestras | — | — |
| `LearningEngine.save` | Guarda modelos y metadata a disco | — | `bool` |
| `LearningEngine.save_async` | Guarda en hilo daemon en segundo plano | — | — |
| `LearningEngine.load` | Carga modelos desde disco (delega en `_try_load_models`) | — | `bool` |
| `LearningEngine._try_load_models` | Carga joblib/pickle, metadata y experiencias | — | `bool` |
| `LearningEngine.reset_learning` | Borra modelos, experiencias y ficheros guardados | — | — |
| `LearningEngine.export_experiences_csv` | Exporta experiencias a CSV para análisis | `filepath: str` | `bool` |
| `LearningEngine.get_model_info` | Información detallada de los modelos | — | `Dict[str, Any]` |

## Funciones esenciales (explicación detallada)

### Gestión de librerías ML (fallback)
- **Qué hace**: importa numpy, scikit-learn y joblib de forma opcional.
- **Algoritmo/pasos**: `ML_AVAILABLE` comienza `False`; se pone a `True` solo si
  `sklearn.ensemble` (`RandomForestClassifier`, `RandomForestRegressor`) y
  `sklearn.preprocessing.StandardScaler` importan sin excepción. `np` es `None` si
  no hay numpy. `JOBLIB_AVAILABLE` se activa con `import joblib`.
- **Por qué es imprescindible**: el sistema arranca sin ML y degrada a fallbacks
  aleatorios; es un diseño deliberado de resiliencia.
- **Efectos secundarios**: emite `logger.warning` si falta alguna librería.

### `record_decision` — memoria de experiencias
- **Qué hace**: crea una `Experience`, la guarda en la deque adecuada y dispara el
  mantenimiento.
- **Algoritmo/pasos**:
  1. Genera `experience_id = f"{decision_type}_{YYYYmmdd_HHMMSS}_{_experience_count}"`
     e incrementa el contador.
  2. Crea `Experience` con `features.copy()` y feedback dado.
  3. Si `decision_type == "camera"` → `_camera_experiences.append`; si no, a
     `_driver_experiences`. La primera vez que hay features, copia sus claves a
     `_feature_names`.
  4. Cada `_experience_count % 100 == 0` llama `_check_and_train()`.
  5. Cada `_experience_count % auto_save_threshold == 0` llama `save_async()`.
- **Por qué es imprescindible**: es la única entrada de datos de entrenamiento.
- **Efectos secundarios**: escribe en las deques (limitadas a `maxlen=max_memory`),
  lanza entrenamiento y un hilo de guardado.

### `train` / `_train_camera_model` / `_train_driver_model` / `_train_interval_model`
- **Qué hace**: entrenan los tres modelos ML con las experiencias acumuladas.
- **Algoritmo/pasos (cámara)**:
  1. `train` comprueba `ML_AVAILABLE`; si no, devuelve `False`.
  2. Entrena cámara solo si `len(_camera_experiences) >= _training_threshold` (100).
  3. Construye `X_list` con el orden estable de `_feature_names` (rellena con `0.0`
     los faltantes) y `y_list` con el `decision` (nombre de cámara).
  4. Crea mapping `_camera_classes`, `_camera_to_idx`, `_idx_to_camera` y codifica
     la etiqueta a índice.
  5. `StandardScaler().fit_transform(X)` (guarda el scaler en `_feature_scaler`).
  6. `RandomForestClassifier(n_estimators=100, max_depth=10, class_weight='balanced',
     random_state=42, n_jobs=-1).fit(X_scaled, y_encoded)`.
  7. `accuracy = model.score(X_scaled, y_encoded)`; actualiza `_metrics.camera_*`.
  - **Driver**: regresor con `y = feedback`; usa `_feature_scaler` existente si hay
    (`transform`) o crea uno nuevo (`fit_transform`); métrica = score R².
  - **Intervalo**: usa solo experiencias de cámara con `interval_seconds != None`;
    clases son los intervalos únicos ordenados; clasificador sin `class_weight`.
  - `train` marca `_is_trained = True`, actualiza `last_training` (ahora) e
    incrementa `training_count` si entrenó al menos un modelo.
- **Por qué es imprescindible**: sin entrenamiento no hay predicción real.
- **Efectos secundarios**: modifica `_metrics`, los atributos de clases y el scaler.

### `predict_best_camera` — predicción de cámara
- **Qué hace**: devuelve `(cámara, confianza)` para las features dadas.
- **Algoritmo/pasos**:
  1. Si no hay ML, no está entrenado o no hay modelo → `random.choice(DEFAULT_CAMERAS)`
     con confianza `0.3`.
  2. Construye el vector en orden de `_feature_names` y escala con `_feature_scaler`.
  3. `model.predict_proba`, toma `argmax` como clase y su probabilidad como confianza.
  4. Traduce índice a cámara con `_idx_to_camera` (fallback `DEFAULT_CAMERAS[0]`).
  5. **Umbral de confianza**: si `confidence < 0.4` y hay `current_camera`, se
     devuelve la cámara actual (no cambia).
  6. En excepción, devuelve `(current_camera o DEFAULT_CAMERAS[0], 0.0)`.
- **Por qué es imprescindible**: es la decisión principal de retransmisión.
- **Efectos secundarios**: `logger.error` en fallo; ninguno de estado.

### `predict_camera_interval` — predicción de intervalo
- **Qué hace**: predice el intervalo (8/10/15/20/25 s) entre cambios de cámara.
- **Algoritmo/pasos**: fallback `random.choice(CAMERA_INTERVALS)` con confianza `0.3`
  si no hay modelo; si no, `predict_proba` del `_interval_model` y `argmax`; fuera de
  rango de `_interval_classes` devuelve `10`. Excepción → `(10, 0.0)`.
- **Por qué es imprescindible**: regula la cadencia de cortes de cámara.
- **Efectos secundarios**: ninguno relevante.

### `predict_best_driver` — predicción de piloto
- **Qué hace**: puntúa cada candidato y devuelve el mejor `slot_id`.
- **Algoritmo/pasos**:
  - Sin ML/entrenado/modelo: `random.choice(candidate_slot_ids)` o `current_focus`
    con confianza `0.3`.
  - Con modelo pero sin candidatos: `(current_focus, 0.5)`.
  - Construye una fila de features **por cada candidato** (misma features repetida),
    escala y obtiene `scores = _driver_model.predict(X_scaled)` (regresión).
  - `best_idx = argmax(scores)`; devuelve `(candidate_slot_ids[best_idx], score)`.
- **Por qué es imprescindible**: decide qué piloto enfocar.
- **Efectos secundarios**: `logger.error` en fallo. Nota: el vector de features se
  repite para todos los candidatos (no hay features per-pilot), por lo que la
  predicción es un artefacto del estado global.

### `save` / `save_async` — persistencia
- **Qué hace**: guarda modelos y metadata en `model_dir`.
- **Algoritmo/pasos**:
  1. Bajo `_save_lock`. Si `JOBLIB_AVAILABLE`, `joblib.dump` de
     `camera_model.joblib`, `driver_model.joblib`, `interval_model.joblib` y
     `feature_scaler.joblib`. Si no, dict serializado con `pickle` en
     `learning_engine.pkl` (incluye feature_names, clases, mappings, `is_trained`).
  2. Escribe `metadata.json` con `feature_names`, `camera_classes`,
     `interval_classes`, `is_trained`, `metrics`, `version='2.0'` y `saved_at` ISO.
  3. Escribe `experiences.json` con `version='2.0'`, ambas deques serializadas y
     `exported_at`.
  4. Devuelve `True`; ante excepción `False`.
  - `save_async` lanza `threading.Thread(target=self.save, daemon=True)`.
- **Por qué es imprescindible**: sin persistencia no hay aprendizaje entre carreras.
- **Efectos secundarios**: escribe ficheros; lanza hilos daemon.

### `_try_load_models` — carga desde disco
- **Qué hace**: recupera modelos, metadata y experiencias al arrancar.
- **Algoritmo/pasos**:
  1. Para cada modelo/scaler, si el `.joblib` existe y `JOBLIB_AVAILABLE` → `joblib.load`
     y estado `'loaded'`; si no existe → `'none'`; si existe pero no joblib → `'error'`,
     acumulando mensaje en `load_errors`.
  2. `load_success = True` si se cargó al menos un modelo. Si no hubo éxito y hay
     joblib, intenta el fallback `pickle` (`learning_engine.pkl`) restaurando todos
     los atributos y actualizando estados a `'loaded'`.
  3. Si hubo errores, `_model_load_status['last_load_error']` con ellos.
  4. Carga `metadata.json` (feature_names, classes, `is_trained`, metrics).
  5. Carga `experiences.json` si `version` es `'1.0'` o `'2.0'`; limpia las deques y
     reconstruye con `Experience.from_dict` (por experiencia, tolerando errores);
     `_experience_count` se recalcula como suma de ambas deques.
  6. Si hay modelo de cámara o driver cargado → `_is_trained = True`.
- **Por qué es imprescindible**: aporta continuidad al aprendizaje.
- **Efectos secundarios**: reescribe atributos internos y estado.

### `reset_learning`
- **Qué hace**: limpia todo el aprendizaje y borra los ficheros `*.joblib`, `*.pkl`
  y `*.json` del `model_dir` (fallo de borrado ignorado silenciosamente).

### `export_experiences_csv`
- **Qué hace**: vuelca todas las experiencias a CSV con cabecera
  `experience_id, decision_type, decision, feedback, interval_seconds, timestamp`
  + una columna por feature (ordenadas alfabéticamente). `False` si no hay datos.

## Constantes / config relevante
| Constante | Valor | Significado |
|---|---|---|
| `LearningEngine.DEFAULT_CAMERAS` | `["CIRCUITO", "Piloto", "PITSTOP", "Parachoques", "Persecucion"]` | Fallback aleatorio de cámara |
| `LearningEngine.CAMERA_INTERVALS` | `[8, 10, 15, 20, 25]` | Intervalos posibles entre cambios de cámara |
| `max_memory` (default) | `1000` | `maxlen` de cada deque de experiencias |
| `model_dir` (default) | `"models"` | Directorio de persistencia |
| `auto_save_threshold` (default) | `500` | Auto-guardado cada N experiencias |
| `_n_estimators` | `100` | Árboles de cada RandomForest |
| `_max_depth` | `10` | Profundidad máxima |
| `_training_threshold` | `100` | Muestras mínimas para entrenar |
| Umbral de cambio de cámara | `0.4` | Si confianza < 0.4 se mantiene la cámara actual |
| `Experience.feedback` default | `0.5` | Neutral |
| intervalo de guardado de overtakes (feedback_evaluator ajeno) | — | — |
| `_metrics` R2 driver / accuracy camera | calculado | Se guardan como "precisión" |

## Notas para la reescritura
- ML es **scikit-learn** (no torch): `RandomForestClassifier` (cámara/intervalo),
  `RandomForestRegressor` (driver) y `StandardScaler`. En otro lenguaje: librerías
  equivalentes serían XGBoost/lightgbm/sklearn-port (Python), o stats/ML en C++/Rust.
- Entrenamiento es **offline/batch**: se entrena sobre TODAS las experiencias
  acumuladas (no incremental online), disparado cada 100 experiencias o bajo demanda.
- `joblib` y numpy son opcionales; hay triple fallback: joblib → pickle → `None`.
- Los ficheros en `models/` son: `camera_model.joblib`, `driver_model.joblib`,
  `interval_model.joblib`, `feature_scaler.joblib`, `learning_engine.pkl`,
  `metadata.json`, `experiences.json`.
- `train_test_split` se importa pero nunca se usa (no hay conjunto de validación
  real; la accuracy se calcula sobre el propio train).
- `_idx_to_camera` se construye al entrenar la cámara; sirve para traducir la
  salida del clasificador en nombre de cámara.
- En reescritura, `deque(maxlen=N)` equivale a un buffer circular con evict del más
  antiguo.
- `save_async` lanza hilo sin join: puede haber escrituras concurrentes si se llama
  `save` manualmente a la vez (mitigado por `_save_lock`).

## Advertencias / puntos de riesgo
- `predict_best_driver` repite las mismas features para todos los candidatos: la
  decisión "piloto" no usa datos individuales, solo el estado global; cualquier
  reescritura debe replicarlo o documentar que es aproximado.
- Si scikit-learn no está instalado, `import` falla y `ML_AVAILABLE=False`: las
  predicciones son aleatorias con confianza fija `0.3` (las decisiones "aprenden"
  nada). El sistema sigue funcionando.
- `_feature_names` se fija de la **primera** experiencia registrada; si las keys de
  features cambian después, se rellenan con `0.0`.
- La deque es `maxlen=max_memory` (1000); por defecto se exceden los
  `MIN_TRAINING_SAMPLES=100` de `constants.py` sin problema.
- `reset_learning` borra ficheros de `model_dir` con `f.unlink(missing_ok=True)`
  (solo Python ≥3.8).
- `_metrics.camera_accuracy` y `driver_accuracy` son accuracy/R² sobre train
  (optimistas), no sobre validación.
- `metadata.json` usa `version='2.0'` duro; `experiences.json` valida versiones
  `1.0`/`2.0` y rechaza otras.

→ Volver al [índice](README.md)