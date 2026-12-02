# Módulo Overtake Predictor (`autopilot/overtake_predictor.py`)

## Propósito
Predice adelantamientos (overtakes) entre pares de coches a partir de tiempos de vuelta
(pace promedio) y la tendencia de evolución del gap temporal: calcula likelihood, vueltas
estimadas de alcance, confianza, estados "closing"/"imminente" y publica eventos al
EventBus cuando un adelantamiento es inminente.

## Rol en el sistema
- **Qué consume**: `models.race_car` (`RaceCar`, `RaceCarProtocol`, `adapt_to_race_car`);
  opcionalmente `core.event_bus` (`EventBus`, `EventType`) — si no existe, `EVENTBUS_AVAILABLE=False`.
- **Quién lo consume**: `driver_autopilot_core.py` lo instancia; `driver_autopilot.py`
  y `scoring/enhanced_scorer.py` llaman `update_lap_data(c)`,
  `get_all_predictions(cars, calculate_trends=True)`;
  `driver_autopilot_learning.py` usa `get_closing_battles()` (línea 411).
- **Cuándo se ejecuta**: bajo demanda en el ciclo del autopilot; también dispara
  eventos asíncronos al EventBus en `_check_imminent_overtake`.
- **Dependencias importantes**: `dataclasses`, `collections.deque`, `datetime`,
  `loguru`, `models.race_car`, `core.event_bus` (opcional).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `LapData` | Dataclass `{slot_id, lap_time, timestamp(float epoch)}` de un tiempo de vuelta. |
| `GapData` | Dataclass `{chaser_id, leader_id, gap, timestamp(datetime)}` de una medición de gap. |
| `OvertakePrediction` | Resultado: `chaser_id`, `leader_id`, `likelihood`, `estimated_laps(=999)`, `confidence`, `hint`, `is_imminent`, `gap_trend`, `gap`. |
| `OvertakePredictor` | Historial de vueltas por coche (`deque`), historial de gaps por par, cálculo de tendencia, predicción y eventos. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(max_lap_history=5, max_gap_history=10, trend_threshold=-0.05, imminent_likelihood_threshold=0.8, imminent_gap_threshold=0.4)` | Estado: deques por coche y por par, umbrales, EventBus, cooldown inminente, predicciones previas | — | — |
| `_ensure_protocol_compliance(car)` | Devuelve coche con `safe_get` o lo adapta | `Any` | `RaceCar` |
| `update_lap_data(car)` | Appenda a `_car_lap_history[slot]` un `LapData` (si lap_time > 0) | `RaceCar` | `None` |
| `update_gap_data(chaser, leader)` | Appenda a `_gap_history[(chaser,leader)]` un `GapData` (si gap > 0) | `RaceCar, RaceCar` | `None` |
| `_calculate_gap_trend(chaser_id, leader_id)` | Derivada del gap (reciente − anterior) | `int, int` | `float` |
| `_is_consistently_closing(chaser_id, leader_id)` | ¿≥60% de pasos consecutivos decrecientes? | `int, int` | `bool` |
| `get_average_pace(slot_id)` | Media de tiempos de vuelta válidos | `int` | `float` |
| `predict_overtake(chaser, leader, calculate_trend=True)` | Predicción completa de overtake | `RaceCar, RaceCar, bool` | `OvertakePrediction` |
| `_check_imminent_overtake(prediction)` | Publica evento `IMMINENT_OVERTAKE` con cooldown | `OvertakePrediction` | `None` |
| `_get_gap(chaser, leader)` | Gap entre dos coches (chaser − leader) | `RaceCar, RaceCar` | `float` |
| `get_all_predictions(cars, calculate_trends=True)` | Predicciones para pares adyacentes con gap < 5 s y likelihood > 0.3 | `List[RaceCar], bool` | `List[OvertakePrediction]` |
| `get_imminent_overtakes()` | Inminentes de la última tanda | — | `List[OvertakePrediction]` |
| `get_closing_battles(min_trend=-0.1)` | Pares con tendencia fuerte de cierre | `float` | `List[Tuple[int,int]]` |
| `reset_gap_history()` | Limpia gaps, predicciones y cooldowns | — | `None` |

## Funciones esenciales (explicación detallada)

### `_calculate_gap_trend(chaser_id, leader_id)`
- **Qué hace**: derivada de gap: negativa = cerrándose (bueno para el perseguidor).
- **Algoritmo/ventanas**:
  - Requiere ≥ 3 mediciones; si no, `0.0`.
  - Si hay ≥ 5 gaps: `recent_avg = media(gaps[-5:])`, `older_avg = media(gaps[-5:-1])` → `recent_avg - older_avg` (ventana de 5 con solape de 4; preferida).
  - Si hay ≥ 2: `gaps[-1] - gaps[0]`.
  - Menos de 2 → `0.0`.

### `_is_consistently_closing(chaser_id, leader_id)`
- **Qué hace**: comprueba cierre sostenido.
- **Algoritmo**: requiere ≥ 3 gaps; cuenta pares consecutivos donde `gaps[i] < gaps[i-1]`;
  devuelve `decreasing_count >= len(gaps) * 0.6` (el 60% de los pasos es decreciente).

### `predict_overtake(chaser, leader, calculate_trend=True)`
- **Qué hace**: genera la predicción completa.
- **Algoritmo**:
  1. Obtiene `current_gap = _get_gap(...)`; si `<= 0` → hint `"No gap data"`, likelihood 0.
  2. Si `calculate_trend`: registra gap (`update_gap_data`) y calcula `gap_trend`.
  3. Paces: si alguno ≤ 0 → hint `"No lap data"`, likelihood 0.
  4. `pace_advantage = chaser_pace - leader_pace`. Si `>= 0` → likelihood `0.1`, hint `"Slower pace"`.
  5. `seconds_per_lap_advantage = |pace_advantage|`. Casos:
     - **> 1.0 s/vuelta**: `laps_to_catch = gap / advantage`. Si `<=1` → `0.9` ("Very close - this lap!"), `laps=1`; `<=3` → `0.75` ("Catching fast"); `<=5` → `0.5` ("Catching"); resto → `0.3` ("Slow catch"). `estimated_laps = int(laps_to_catch)+1`.
     - **0.3–1.0 s/vuelta**: si `laps_to_catch <= 3` **y** `gap < 2.0` → `0.6` ("Closing in"); si no → `0.25` ("Slowly closing"). `estimated_laps = int(laps_to_catch)+1`.
     - **<= 0.3 s/vuelta**: `0.1` ("Similar pace").
  6. Bonus por tendencia (solo si `calculate_trend`): si `gap_trend < trend_threshold (-0.05)`:
     - `_is_consistently_closing` → `+0.25` ("consistently closing").
     - si no, `gap_trend < trend_threshold*2 (-0.10)` → `+0.15` ("closing").
  7. `likelihood = min(1.0, base + bonus)`.
  8. **Inminente**: si `likelihood > 0.7` y `gap < imminent_gap_threshold (0.4)` →
     `is_imminent=True`, prefijo `"IMMINENT! "`.
  9. `confidence = min(chaser_pace/120, 1.0) * min(leader_pace/120, 1.0)`.
  10. Si `calculate_trend` → `_check_imminent_overtake`.
- **Por qué es imprescindible**: motor del forecasting de adelantamientos.
- **Efectos secundarios**: registra gaps; puede publicar evento inminente.

### `_check_imminent_overtake(prediction)`
- **Qué hace**: publica `EventType.IMMINENT_OVERTAKE` al EventBus.
- **Condiciones**: `_event_bus` existe; `is_imminent`; `likelihood >=
  imminent_likelihood_threshold (0.8)`; cooldown por par: al menos
  `_imminent_cooldown_seconds = 10.0` desde el último evento del mismo par
  (`_last_imminent_event`). Registra timestamp y publica payload:
  `{chaser_id, leader_id, gap, gap_trend, likelihood, hint, camera_preference: "bumper"}`
  desde fuente `"OvertakePredictor"`.
- **Efectos secundarios**: evento en el bus; `logger.info`.

### `get_all_predictions(cars, calculate_trends=True)`
- **Qué hace**: barre pares adyacentes.
- **Algoritmo**: ordena coches por `position`; para cada par `(chaser, leader)` adyacente,
  si `0 < gap < 5`, llama `predict_overtake` (con `calculate_trends`) y conserva los que
  tengan `likelihood > 0.3`. Filtro clave: gap máximo de proceso = 5 s, likelihood mínima = 0.3.
  Guarda en `_previous_predictions`.

### `get_closing_battles(min_trend=-0.1)`
- Recorre `_gap_history`; si `len >= 3` y `trend < min_trend` (por defecto `-0.1`),
  añade el par `(chaser_id, leader_id)`.

## Constantes / config relevante
- Parámetros por defecto del constructor: `max_lap_history=5`, `max_gap_history=10`,
  `trend_threshold=-0.05`, `imminent_likelihood_threshold=0.8`,
  `imminent_gap_threshold=0.4`.
- Cooldown de eventos inminentes: `_imminent_cooldown_seconds = 10.0`.
- Umbrales de likelihood en `predict_overtake`: 1.0 → 0.9; 3.0 → 0.75; 5.0 → 0.5;
  ventaja 0.3–1.0 con `gap<2.0` → 0.6; por defecto 0.25/0.3/0.1.
- Bonus de tendencia: `+0.25` consistente, `+0.15` simple (umbral doble `-0.10`).
- Inminente: `likelihood > 0.7` y `gap < 0.4`.
- Confianza: `min(pace/120, 1)` por cada coche (120 s ≈ vuelta de referencia).
- `get_all_predictions`: solo gap `< 5` y likelihood `> 0.3`.

## Notas para la reescritura
- `defaultdict` no; usa `Dict` con `deque(maxlen=...)` por clave — equivalente en C#
  `Dictionary<K, Queue<T>>`, C++ `unordered_map<K, deque<T>>`.
- `dataclasses` para los 3 DTOs.
- EventBus opcional con flag `EVENTBUS_AVAILABLE` controlado por ImportError.
- Timestamps mezclados: `LapData.timestamp` es `float` (epoch) y `GapData.timestamp` es
  `datetime` — respetar ambas representaciones.
- En `get_average_pace` se filtran lap_times `> 0` (descarta 0/cortados).

## Advertencias / puntos de riesgo
- `_calculate_gap_trend` con ≥5 gaps usa una media que se solapa (`[-5:]` vs `[-5:-1]`);
  con exactly 5 gaps `older_avg` usa los primeros 4 y `recent_avg` los últimos 5 (solape insertado); comportamiento sutil a replicar igual.
- El par en `_gap_history` depende del orden `(chaser, leader)` dado por las posiciones; si se invierte el orden no coincide.
- `estimated_laps = 999` es el valor centinela para "sin datos/sin alcance"; `hint` indica el caso.
- Solo se emite el evento si el lookup previo `_event_bus` existe; la fuente del evento es literal `"OvertakePredictor"`.
- `reset_gap_history` no reinicia `_car_lap_history` (solo gaps/predicciones/cooldowns).

→ Volver al [índice](README.md)