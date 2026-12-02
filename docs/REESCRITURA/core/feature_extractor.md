# FeatureExtractor (`core/feature_extractor.py`)

## Propósito
Extrae y normaliza features numéricas (0-1) del estado de la carrera para servir de
entrada a los modelos ML del sistema de broadcasting autónomo. Incluye caché de
estados y seguimiento de historial (posiciones, adelantamientos).

## Rol en el sistema
- **Qué lo consume**: el learning engine / autopilot para obtener vectores de
  features de decisión (cámara, intervalo, piloto).
- **Qué consume él**: nada de otros módulos internos; usa `numpy` (opcional),
  `hashlib.md5`, `datetime`, `time`, `collections.OrderedDict`, `dataclasses`,
  `logging`. El estado de entrada lo aporta el consumidor vía `RaceState`.
- **Cuándo se ejecuta**: bajo demanda; el autopilot llama `extract()` repetidamente
  (típicamente a ~10 Hz) con caché TTL de 0.5 s.
- **Dependencias importantes**: numpy opcional (`NUMPY_AVAILABLE`); cuando no hay
  numpy `get_feature_vector` devuelve `list` en vez de `np.array`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `RaceState` | Dataclass: representación simplificada del estado de la carrera (input) |
| `FeatureExtractor` | Extrae 41 features, normaliza, cachea y gestiona historial |

## Inventario completo de funciones

### `RaceState` (dataclass)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `RaceState.total_cars` | Property: `len(self.cars)` | — | `int` |
| `RaceState.get_state_hash` | Hash MD5 determinista del estado (para caché) | — | `str` hexdigest |

### `FeatureExtractor`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `FeatureExtractor.__init__` | Inicializa features, bounds, historial y caché | `cache_ttl=0.5, max_cache_size=100` | — |
| `FeatureExtractor._init_feature_names` | Fija la lista de 41 names de feature | — | — |
| `FeatureExtractor._get_state_hash` | Hash MD5 del estado + `focused_car_id` | `state, focused_car_id` | `str` |
| `FeatureExtractor._get_from_cache` | Devuelve features cacheadas si no han expirado | `state_hash` | `Optional[Dict[str, float]]` |
| `FeatureExtractor._set_in_cache` | Guarda features en caché (LRU con `popitem(last=False)`) | `state_hash, features` | — |
| `FeatureExtractor.extract` | Extrae, normaliza y cachea features (punto de entrada) | `state: RaceState, focused_car_id=None` | `Dict[str, float]` |
| `FeatureExtractor._calculate_raw_features` | Calcula las 41 features crudas | `state, focused_car_id` | `Dict[str, float]` |
| `FeatureExtractor._get_default_features` | Features por defecto si no hay coches | — | `Dict[str, float]` |
| `FeatureExtractor._count_battles` | Cuenta batallas (gap < 1 s entre pares) | `sorted_cars: List[Dict]` | `int` |
| `FeatureExtractor._calculate_overtake_rate` | Adelantamientos por minuto (según historial de posiciones) | `state: RaceState` | `float` |
| `FeatureExtractor._count_position_changes` | Cambios de posición vs estado previo | `state: RaceState` | `int` |
| `FeatureExtractor._calculate_pit_probability` | Probabilidad de pit stop por vueltas completadas | `state: RaceState` | `float` |
| `FeatureExtractor._estimate_tire_degradation` | Degradación de neumáticos estimada (%) | `state: RaceState` | `float` |
| `FeatureExtractor.update_focus_time` | Marca ahora como último cambio de foco | — | — |
| `FeatureExtractor.update_camera_change_time` | Marca ahora como último cambio de cámara | — | — |
| `FeatureExtractor._get_time_since_focus_change` | Segundos desde el último cambio de foco | — | `float` |
| `FeatureExtractor._calculate_focus_interest` | Puntuación de interés del coche enfocado (0-10) | `state, focused_car_id` | `float` |
| `FeatureExtractor._get_position_change` | Cambio de posición del coche enfocado | `focused_car_id` | `int` |
| `FeatureExtractor._get_gap_change` | Cambio de gap del coche enfocado | `focused_car_id` | `float` |
| `FeatureExtractor._get_time_since_camera_change` | Segundos desde el último cambio de cámara (default 10) | — | `float` |
| `FeatureExtractor._calculate_battle_intensity` | Intensidad de batallas agregada (0-1) | `sorted_cars` | `float` |
| `FeatureExtractor._count_recent_overtakes` | Adelantamientos recientes desde historial | — | `int` |
| `FeatureExtractor._update_history` | Actualiza `_previous_state` e historial de posiciones | `state: RaceState` | — |
| `FeatureExtractor._normalize_features` | Normaliza cada feature a 0-1 por bounds | `raw_features` | `Dict[str, float]` |
| `FeatureExtractor.normalize` | Método público de normalización | `features` | `Dict[str, float]` |
| `FeatureExtractor.get_feature_names` | Copia de la lista de names | — | `List[str]` |
| `FeatureExtractor.get_feature_vector` | Vector ordenado para ML (np.array si hay numpy) | `state, focused_car_id=None` | `np.ndarray` o `List` |
| `FeatureExtractor.get_cache_stats` | Estadísticas de la caché | — | `Dict[str, Any]` |
| `FeatureExtractor.clear_cache` | Vacía caché y contadores | — | — |
| `FeatureExtractor.set_cache_ttl` | Cambia el TTL de caché | `ttl: float` | — |
| `FeatureExtractor.set_max_cache_size` | Cambia el tamaño máx de caché | `max_size: int` | — |
| `FeatureExtractor.reset` | Reinicia historial y caché | — | — |

## Funciones esenciales (explicación detallada)

### `extract` — punto de entrada con caché
- **Qué hace**: devuelve features normalizadas del estado actual.
- **Algoritmo/pasos**:
  1. Calcula `state_hash` (MD5 de estado + foco) y consulta caché.
  2. Si hay hit y no expiró (TTL), actualiza historial (`_update_history`) y devuelve
     las features cacheadas (copia).
  3. Si no, `_calculate_raw_features` → `_update_history` → `_normalize_features` →
     `_set_in_cache`; devuelve normalizadas.
- **Por qué es imprescindible**: es la API pública de features para el ML.
- **Efectos secundarios**: actualiza historial interno, contadores de caché.

### `_calculate_raw_features` — cálculo de las 41 features
- **Qué hace**: deriva cada feature cruda del estado.
- **Algoritmo/pasos** por grupos:
  - *Posición*: ordena coches por `position`. `gap_to_leader` = `time_behind_leader`
    del líder; `leader_gap` = gap del 1º al 2º; `gap_to_next` = `time_behind_next`
    del 2º (0 si hay 1 coche); `field_density` = nº de coches a ≤5 s del líder;
    `avg_gap_first_third` = (gap del 3º − gap del 1º)/2 si hay ≥3; `avg_gap_midfield`
    = media de `time_behind_leader` de posiciones 10–20 (0 si vacío).
  - *Actividad*: `overtakes_per_minute` (min 10) = `_calculate_overtake_rate`;
    `position_changes` = `_count_position_changes`; `battle_count` = pares con
    `0 < time_behind_next < 1.0`; `close_race_battle` = 1.0 si `leader_gap < 1.0`.
  - *Incidentes*: `incident_gravity` y `incident_proximity` son **0.0 fijas**
    (simuladas, el código comentado indica que vendrían de un detector real);
    `cars_lapped_count` = coches con `laps_completed < laps del líder`.
  - *Estrategia*: `pit_stop_probability` = media por coche: 0 si laps<20;
    `(laps-20)/10*0.3` si `<30`; `min(1.0, (laps-20)/15)` si ≥30.
    `tire_degradation` = media de `min(100, laps*2.5)`; `pit_stop_count` = coches
    con `pitting == True`.
  - *Condición*: `race_time_ratio` = `min(session_time / (6*3600), 1.0)` (asume
    carrera de 6 h); `laps_remaining` = `max(0, 55 - lap_number)`; `is_first_half`
    = 1 si ratio < 0.5; `is_final_lap` = 1 si quedan ≤3 vueltas;
    `track_status_code`: `{'green':0, 'yellow':0.5, 'safety_car':0.75, 'red':1.0}`;
    `weather_code`: `{'dry':0, 'wet':0.5, 'rain':1.0}`.
  - *Historia*: `time_since_focus_change` = `_get_time_since_focus_change`;
    `focus_interest_score` = `_calculate_focus_interest`; `focus_position_change` /
    `focus_gap_change` de histórico (reposo en 0 si no hay comparables).
  - *Target* (si hay foco): `target_gap_ahead` = `time_behind_next` del coche;
    `target_gap_behind` = su `time_behind_leader` − el del líder (0 si es líder);
    `target_in_battle` = 1 si `0 < time_behind_next < 3.0`; `target_lapped` = 1 si
    tiene menos `laps_completed` que el líder. Sin foco, todos 0.
  - *Clase* (one-hot del coche enfocado): `target_class_hypercar/lmp2/lmp3/gt3`
    según subcadena en `car_class` (p. ej. `'HYPER'` en mayúsculas). Distribución
    global: `class_focus_needed_hypercar/lmp2/gt3` = recuento de cada clase / total
    de coches.
  - *Intervalo*: `time_since_camera_change` (default 10 s si nunca cambió);
    `battle_intensity` = `_calculate_battle_intensity`; `is_fcy` = 1 si
    `track_status in ('safety_car','yellow')`; `focused_car_pitting` = 1 si el foco
    está en pits; `recent_overtakes_count` = `_count_recent_overtakes` (min 10).
- **Por qué es imprescindible**: produce la entrada completa de los modelos.
- **Efectos secundarios**: ninguno; puro cálculo (usa `_position_history` que se
  actualiza en `_update_history`).

### `_normalize_features` — normalización 0-1
- **Qué hace**: mapea cada feature a `[0, 1]` linealmente según `normalization_bounds`.
- **Algoritmo/pasos**: para cada `(nombre, valor)`, toma `(min, max)` de bounds
  (default `(0,1)`). Si `max == min` → `0.5`; si no
  `(value - min) / (max - min)` recortado a `[0,1]`.
- **Por qué es imprescindible**: el ML de scikit-learn (scaler) y la estabilidad de
  las features lo requieren.
- **Efectos secundarios**: ninguno.

### `get_feature_vector` — vector para ML
- **Qué hace**: extrae features y las ordena según `feature_names`.
- **Algoritmo/pasos**: `extract(...)`, luego `[features.get(name, 0) for name in
  feature_names]`; devuelve `np.array` si `NUMPY_AVAILABLE`, si no la `list`.
- **Por qué es imprescindible**: el learning engine consume el vector ordenado.
- **Efectos secundarios**: delega en `extract` (historial/caché).

### `_update_history`
- **Qué hace**: guarda `_previous_state`, la posición actual por `slot_id` en
  `_position_history` (mantiene las últimas 10 por coche) y refresca
  `_last_overtake_check = now`.

## Constantes / config relevante
| Constante | Valor | Significado |
|---|---|---|
| `DEFAULT_BOUNDS` | varios | bounds (min, max) por feature (ver lista) |
| `cache_ttl` (default) | `0.5` s | TTL de caché de features |
| `max_cache_size` (default) | `100` | Entradas máx. de la caché LRU |
| Duración carrera estimada | `6 * 3600` s | Para `race_time_ratio` |
| Vueltas de carrera | `55` | Para `laps_remaining` |
| Longitud media stint | `35` | No usada (variable local muerta en `_calculate_pit_probability`) |
| `_calculate_pit_probability` umbrales | laps `20`/`30` | Tramos de la probabilidad |
| Degradación neumáticos | `laps * 2.5`, máx `100` | Porcentaje por vuelta |
| `_calculate_battle_intensity` | `0.5`/`1.0`/`2.0` s y divisor `3.0` | Pesos de intensidad |

### Bounds de normalización completos (de `DEFAULT_BOUNDS`)
| Feature | (min, max) |
|---|---|
| `gap_to_leader` | (0, 120) s |
| `gap_to_next` | (0, 30) s |
| `field_density` | (0, 50) coches en 5 s |
| `overtakes_per_minute` | (0, 10) |
| `position_changes` | (0, 20) |
| `incident_gravity` | (0, 1) |
| `incident_proximity` | (0, 10) |
| `pit_stop_probability` | (0, 1) |
| `tire_degradation` | (0, 100) % |
| `race_time_ratio` | (0, 1) |
| `time_since_focus_change` | (0, 300) s |
| `focus_interest_score` | (0, 10) |
| `target_class_*` (4) | (0, 1) |
| `class_focus_needed_hypercar/lmp2/gt3` | (0, 1) |
| `time_since_camera_change` | (0, 60) |
| `battle_intensity` | (0, 1) |
| `is_fcy` | (0, 1) |
| `focused_car_pitting` | (0, 1) |
| `recent_overtakes_count` | (0, 10) |
| Features sin bounds (default `(0,1)`): `leader_gap`, `avg_gap_first_third`, `avg_gap_midfield`, `battle_count`, `close_race_battle`, `cars_lapped_count`, `pit_stop_count`, `laps_remaining`, `is_first_half`, `is_final_lap`, `track_status_code`, `weather_code`, `focus_position_change`, `focus_gap_change`, `target_gap_ahead`, `target_gap_behind`, `target_in_battle`, `target_lapped`, `target_class_lmp3`, `class_focus_needed_lmp3` (este último no está en DEFAULT_BOUNDS pero sí en la lista de features) |

## Notas para la reescritura
- `feature_names` (41 nombres, en orden de `_init_feature_names`) configura el
  **orden del vector ML**: gap_to_leader, gap_to_next, leader_gap, field_density,
  avg_gap_first_third, avg_gap_midfield, overtakes_per_minute, position_changes,
  battle_count, close_race_battle, incident_gravity, incident_proximity,
  cars_lapped_count, pit_stop_probability, tire_degradation, pit_stop_count,
  race_time_ratio, laps_remaining, is_first_half, is_final_lap, track_status_code,
  weather_code, time_since_focus_change, focus_interest_score, focus_position_change,
  focus_gap_change, target_gap_ahead, target_gap_behind, target_in_battle,
  target_lapped, target_class_hypercar, target_class_lmp2, target_class_lmp3,
  target_class_gt3, class_focus_needed_hypercar, class_focus_needed_lmp2,
  class_focus_needed_gt3, time_since_camera_change, battle_intensity, is_fcy,
  focused_car_pitting, recent_overtakes_count. **(41 features)**
- Dependencias: `numpy` opcional, resto Stdlib. MD5 se usa solo para caché (clave).
- El caché es LRU manual con `OrderedDict`: `popitem(last=False)` al exceder el
  límite; en reescritura usar una estructura LRU o TTL-map.
- El `extract` conserva la lógica de actualización de historial aunque la caché
  acierte: el historial de posiciones sirve para conteos de overtakes.
- En un lenguaje sin datetime/hasl, el hash de estado se puede replicar con
  cualquier función hash determinista sobre la representación canónica.

## Advertencias / puntos de riesgo
- Two features son **placeholders fijos**: `incident_gravity` y `incident_proximity`
  siempre `0.0`; dependen de un incident detector que no alimenta el extractor.
- `_get_position_change` / `_get_gap_change` referencian `self._current_state`, que
  **nunca se asigna** en el código (`_update_history` guarda `_previous_state`, no
  `_current_state`): ambas devuelven siempre `0`/`0.0`. Es comportamiento real del
  código, no un error de documentación.
- `avg_stint_length = 35` en `_calculate_pit_probability` está definida pero no se
  usa (laps 20/30 están hardcodeados).
- Valores mágicos hardcodeados: carrera de 6 h, 55 vueltas, `min(10, rate)`,
  intervalo default de cámara de 10 s y de focus 5.0.
- `get_feature_vector` usa `features.get(name, 0)`: si una feature no aparece en el
  dict (p. ej. estado sin coches), se pone `0` silenciosamente.
- La normalización asume bounds correctos; si `max == min` devuelve `0.5` (centro).
- `RaceState.get_state_hash` y `FeatureExtractor._get_state_hash` difieren (el de
  `extract` incluye `focused_car_id` y omite `laps_completed`/`pitting` de `RaceState`).

→ Volver al [índice](README.md)