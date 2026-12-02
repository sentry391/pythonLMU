# Driver Autopilot Core (`autopilot/driver_autopilot_core.py`)

## Propósito
Clase base (`DriverAutopilotCore`) con la lógica compartida de los autopilots de
driver: gestión de estado común, acceso a datos vía buffer thread-safe
(productor/consumidor), scoring de proximidad/posición, decisión de cambio,
manejo de foco, callbacks y componentes "enhanced" (fase, batallas, clase,
overtakes, settings). Es la base de `DriverAutopilot` (v1) y, transitivamente,
de `DriverAutopilotV2` (v2).

## Rol en el sistema
- Lo heredan `DriverAutopilot` y `DriverAutopilotV2` (éste vía v1).
- Provee el método abstracto `_calculate_score`, `_select_candidate` y
  `get_top_candidates_with_score` que los hijos deben implementar.
- Arranca un hilo productor `RaceDataProducer` que rellena `RaceDataBuffer`; los
  hijos leen con `get_cars_from_buffer()` / `get_session_info_from_buffer()`.
- Depende de: `models.race_car.RaceCar`, `incidents.models.Incident`,
  `LmuClient`, `RaceDataService`, `PinnedCarService`, `RaceDataBuffer` +
  `RaceDataProducer`, y opcionalmente `RacePhaseCalculator`, `BattleTracker`,
  `ClassFocusTracker`, `OvertakePredictor`, `AutopilotSettings` (flag
  `ENHANCED_AVAILABLE`). Logs con `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `DriverAutopilotCore` | Base con estado, buffer, scoring base, decisión de cambio, foco y callbacks. |
| (importados) `RaceDataBuffer`, `RaceDataProducer` | Patrón productor/consumidor thread-safe (ver `race_data_buffer.py`). |

## Inventario completo de funciones

### Acceso a datos (buffer)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `get_cars_from_buffer()` | Última lista de coches no obsoleta. | — | `List[RaceCar]` |
| `get_session_info_from_buffer()` | Última info de sesión. | — | `SessionInfo`/`None` |
| `buffer_is_fresh` (property) | ¿Datos frescos? | — | `bool` |
| `buffer_age_ms` (property) | Edad del snapshot en ms. | — | `float` |
| `data_producer_active` (property) | ¿Productor corriendo? | — | `bool` |

### Callbacks
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `on_focus_changed(callback)` | Registra callback de foco. | `callback: Callable[[RaceCar], None]` | — |
| `on_incident_detected(callback)` | Registra callback de incidentes. | `callback: Callable[[Incident], None]` | — |
| `on_overtake(callback)` | Registra callback de adelantamientos. | `callback: Callable[[int, int, str, str], None]` | — |

### Ciclo de vida
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `DriverAutopilotCore.__init__` | Construye buffer/productor y componentes enhanced; estado inicial. | `client: LmuClient`, `race_data: RaceDataService`, `pinned_car_service: PinnedCarService`, `interval: int = 10`, `use_enhanced: bool = True`, `data_buffer_max_age_ms: float = 1000.0`, `data_poll_interval_ms: float = 500.0` | — |
| `start()` | Arranca el productor y marca `_active = True` (el hilo del bucle lo añaden los hijos). | — | — |
| `stop()` | `_active = False`, detiene productor, `join(timeout=2)` del hilo, `_data_buffer.clear()`. | — | — |
| `toggle_random_mode()` | Alterna modo aleatorio. | — | `bool` (nuevo estado) |
| `notify_manual_focus_change(slot_id: int, car: RaceCar)` | Notifica cambio manual: guarda slot y cuenta cambios (resetea a 0 al llegar a 3). | `slot_id`, `car` | — |

### Scoring y decisión de cambio
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_calculate_proximity_score(car, cars)` | Score de cercanía por gaps (frontal y trasero). | `car: RaceCar`, `cars: List[RaceCar]` | `float` (0-1) |
| `_calculate_position_score(car, cars, phase)` | Score por posición de carrera, con descuentos por gap a líder y bonus en fases finales. | `car: RaceCar`, `cars: List[RaceCar]`, `phase` | `float` |
| `_should_change_car(current_car_id, best_car_id, best_score, current_score)` | Decide si cambiar de coche según ratio y tiempo mínimo de permanencia. | `int`, `int`, `float`, `float` | `bool` |
| `_get_min_stay_time()` | Tiempo mínimo de permanencia según fase (fallback 4 s). | — | `float` |
| `_get_change_ratio()` | Umbral de ratio para cambiar según fase (fallback 1.20). | — | `float` |
| `_get_next_interval()` | Próximo intervalo (aleatorio si `_random_mode`, si no `_interval`). | — | `float` |

### Foco
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_focus_on_car(slot_id: int)` | Llama `client.focus_driver(slot_id)`; actualiza `_last_focus_slot`, `_last_focus_change_time`, `_current_focus_car`; notifica al `ClassFocusTracker` y a callbacks. | `slot_id` | — |
| `_notify_focus_change(car: RaceCar)` | Invoca todos los callbacks de foco con try/except por callback. | `car` | — |

### Helpers
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_filter_problematic_cars(cars)` | Filtra `c.is_problematic` (los hijos lo redefinen). | `cars: List[RaceCar]` | `List[RaceCar]` |
| `_get_class_adjustment(car)` | Ajuste de compensación de clase vía `ClassFocusTracker.get_adjustment`. | `car: RaceCar` | `float` |
| `_update_phase_and_battles(cars)` | Actualiza `RacePhaseCalculator` (con session info) y `BattleTracker`. | `cars: List[RaceCar]` | — |

### Métodos abstractos para hijos
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_calculate_score(car)` | Puntuación de un coche. | `car: RaceCar` | `float` |
| `_select_candidate()` | Selecciona mejor candidato. | — | `Any`/`None` |
| `get_top_candidates_with_score()` | Top candidatos con score. | — | `List` |
- Los tres lanzan `NotImplementedError` en la base.

### Propiedades
`is_active` (`bool`), `is_random_mode_enabled` (`bool`), `last_focus_slot`
(`Optional[int]`), `current_focus_car` (`Optional[RaceCar]`),
`settings` (`dict` con `mode`, `interval`, `random_mode`, `use_enhanced`).

## Funciones esenciales (explicación detallada)

### `_calculate_proximity_score(car, cars)`
- **Qué hace**: mide lo "apretada" que está la batalla de un coche.
- **Algoritmo/pasos**:
  1. `gap_front = car.time_behind_next` (o 0 si nulo).
  2. Busca el coche con `c.position == car.position + 1`; `gap_rear = car.time_behind_leader - c.time_behind_leader`.
  3. `closest = gap_front` si `>0`, si no `3.0`; si `gap_rear > 0`, `closest = min(closest, gap_rear)`; `closest = min(closest, 3.0)`.
  4. Devuelve `1.0 - (closest / 3.0)`.
- **Por qué es imprescindible**: es el factor "battle" bruto de todos los scorers.
- **Efectos secundarios**: ninguno.

### `_calculate_position_score(car, cars, phase)`
- **Qué hace**: score de posición relativa.
- **Algoritmo/pasos**:
  1. `pos_score = 1 - ((car.position - 1) / max(total-1, 1))`; `total == 0 → 0.5`.
  2. Por gap a líder: `>45 → *0.3`; `>25 → *0.5`; `>12 → *0.75`.
  3. En `ClosingLaps`/`Finish`: `pos <= 3 → *1.3`; `pos <= 5 → *1.1`.
- **Por qué es imprescindible**: da el sesgo hacia delante de la parrilla y hacia
  las fases finales; lo usan tanto v1 como los snapshots de telemetría del mixin.

### `_should_change_car(current_car_id, best_car_id, best_score, current_score)`
- **Qué hace**: decide si merece la pena cambiar el foco.
- **Algoritmo/pasos**:
  1. `current_car_id == 0 → True` (sin foco previo).
  2. `best_car_id == current_car_id → False`.
  3. `since_last_change = (now - _last_focus_change_time).total_seconds()`; si
     `< _get_min_stay_time()` → `False`.
  4. `ratio = best_score / max(current_score, 0.001)`; retorna `ratio > _get_change_ratio()`.
- **Por qué es imprescindible**: evita "bouncing" entre coches; sin él el foco
  cambiaría a cada iteración.
- **Efectos secundarios**: log con ratio y umbral cuando cambia.

### `_get_min_stay_time()` y `_get_change_ratio()` (por fase)
| Fase | min_stay | cambio (ratio) |
|---|---|---|
| Start | 2.0 s | 1.10 |
| MidRace | 4.0 s | 1.25 |
| ClosingLaps | 6.0 s | 1.15 |
| Finish | 10.0 s | 1.30 |
| (sin enhanced / default) | 4.0 s | 1.20 |
Nota: el hijo v2 usa `_phase_calculator.get_min_stay_time()` (igual pero con
`POST_RACE → 3.0`) para la lógica de "boredom".

### `_focus_on_car(slot_id)` (versión base)
- **Qué hace**: ejecuta el cambio de foco real.
- **Algoritmo/pasos**:
  1. Guarda `previous_class` (`car_class_raw`) del coche enfocado actual.
  2. `success = client.focus_driver(slot_id)`.
  3. Si éxito: `_last_focus_slot = slot_id`, `_last_focus_change_time = now`.
  4. `car = race_data.get_car_by_slot(slot_id)`; si existe → `_current_focus_car = car`,
     actualiza `ClassFocusTracker.on_focus_changed(new_class, previous_class)`,
     `_notify_focus_change(car)`, y loguea con la fase actual.
- **Por qué es imprescindible**: es el único punto que comunica con el simulador
  (`LmuClient.focus_driver`).
- **Efectos secundarios**: notifica callbacks (el `CameraAutopilot` se suscribe);
  en los hijos v1/v2 se publican también eventos del `EventBus`.

## Constantes / config relevante
- `interval = 10` (default), `_random_interval = (8, 15)`.
- `data_buffer_max_age_ms = 1000.0`, `data_poll_interval_ms = 500.0`.
- Umbrales de scoring: caps de gap en 3.0 s (proximidad); gap a líder 12/25/45.
- Umbrales de cambio por fase (tabla anterior).
- `ENHANCED_AVAILABLE` flag de import; si fallan los componentes enhanced,
  `_use_enhanced = False` y los scorers caen a básicos.

## Notas para la reescritura
- El patrón productor/consumidor (`RaceDataBuffer` + `RaceDataProducer`, hilo con
  `poll_interval_ms`) separa red de decisiones; clave para no bloquear el bucle.
- `RaceDataBuffer` usa `RLock`; `RaceDataProducer` un `Lock` para `start/stop`.
- En otros lenguajes, replicar las properties como getters, el buffer como clase
  `Monitor` con `RLock`, y el hilo productor como `Task`/`Thread` con intervalo.
- No hay `EventBus` aquí: los eventos los publican los hijos (v1 sobre todo).
- Los métodos abstractos (`NotImplementedError`) indican que en la reescritura
  esto es una clase o interfaz base.

## Advertencias / puntos de riesgo
- `stop()` hace `join(timeout=2)` sobre `self._thread`; si el hilo duerme más de
  2 s el join expira y el hilo puede quedar zombie hasta completar el sleep.
- `notify_manual_focus_change` no usa lock aunque incrementa contadores.
- `_get_min_stay_time`/`_get_change_ratio` dependen de `self._phase_calculator`
  que puede ser `None` si no hay enhanced; en ese caso fallback a constantes.
- `settings` (property) lee `getattr(self, '_mode', "TopBattle")`; en la base el
  atributo `_mode` no existe (se define a "TopBattle" como string).

→ Volver al [índice](README.md)