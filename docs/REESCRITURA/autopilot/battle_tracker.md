# Módulo Battle Tracker (`autopilot/battle_tracker.py`)

## Propósito
Detecta y rastrea batallas entre pares de coches adyacentes en la parrilla (por gap
temporal), calcula su intensidad y ofrece batallas activas/intensas para el scoring.

## Rol en el sistema
- **Qué consume**: `models.race_car` (`RaceCar`, `RaceCarProtocol`, `adapt_to_race_car`).
- **Quién lo consume**: `driver_autopilot_core.py` instancia `BattleTracker()`
  (fácil de enhanced) y lo pasa a `driver_autopilot.py` y a
  `scoring/enhanced_scorer.py`; `driver_autopilot_learning.py` llama
  `get_battle_for_car(car.slot_id)` (líneas 199, 395).
- **Cuándo se ejecuta**: en cada ciclo de actualización del autopilot se llama
  `update_battles(cars, car_metrics)` y `increment_lap_counter()` por vuelta.
- **Dependencias importantes**: `collections.defaultdict`, `datetime`, `dataclasses`,
  `loguru`, `models.race_car`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `Battle` | Dataclass de una batalla: ids/nombres/clases de los dos coches, vueltas peleando, historial de gaps, flags de intensidad/actividad, timestamp de última actualización. Calcula `intensity_score` y `average_gap`. |
| `BattleTracker` | Mantiene diccionario de batallas, mapa coche→batalla, contador de vueltas, umbral de detección y posiciones previas. Gestión del ciclo detectar/actualizar/limpiar. |

## Inventario completo de funciones
### `Battle` (dataclass)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `Battle.intensity_score` (property) | Score 0–1 según vueltas peleando, gap medio de `gap_history` y tendencia reciente | — | `float` |
| `Battle.average_gap` (property) | Media de `gap_history` | — | `float` |

Campos: `car1_id:int`, `car2_id:int`, `car1_name:str`, `car2_name:str`,
`car1_class:str`, `car2_class:str`, `laps_battling:int=0`,
`gap_history:List[float]=[]`, `is_intense:bool=False`, `is_active:bool=True`,
`last_update:datetime=datetime.now()`.

### `BattleTracker`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(battle_threshold_seconds=1.2)` | Inicializa estado | `float` | — |
| `_ensure_protocol_compliance(car)` | Devuelve el coche si tiene `safe_get`, si no lo adapta con `adapt_to_race_car` | `Any` | `'RaceCar'` |
| `update_battles(cars, car_metrics=None)` | Ciclo completo de detección/actualización/limpieza | `List[RaceCar], Dict=None` | `None` |
| `_detect_new_battles(cars)` | Crea batallas entre coches adyacentes con gap < umbral | `List[RaceCar]` | `None` |
| `_update_existing_battles(cars)` | Añade gap al historial y marca intensidad | `List[RaceCar]` | `None` |
| `_remove_inactive_battles(cars)` | Marca `is_active=False` si falta alguno de los coches | `List[RaceCar]` | `None` |
| `_get_gap(car_a, car_b)` | Gap en segundos entre dos coches | `RaceCar, RaceCar` | `float` |
| `increment_lap_counter()` | Suma vuelta y avanza `laps_battling` de batallas intensas activas | — | `None` |
| `get_battle_for_car(car_id)` | Batalla activa de un coche si existe | `int` | `Optional[Battle]` |
| `get_all_active_battles()` | Todas las batallas activas | — | `List[Battle]` |
| `get_intense_battles()` | Batallas activas e intensas | — | `List[Battle]` |
| `__str__()` | Resumen `"BattleTracker: {active} active, {intense} intense"` | — | `str` |

## Funciones esenciales (explicación detallada)

### `BattleTracker.update_battles(cars, car_metrics)`
- **Qué hace**: pipeline completo de detección. Ejecuta `_detect_new_battles`,
  `_update_existing_battles` y `_remove_inactive_battles` en ese orden.
- **Algoritmo**:
  1. Filtra coches con `getattr(c, 'is_on_track', True)` (ignora pits/garaje).
  2. Adapta cada coche a protocolo.
  3. `current_positions = {c.slot_id: c.position}`; inicializa `_previous_positions`
     para slots nuevos.
  4. Detecta, actualiza, limpia.
  5. `_previous_positions = current_positions` (se computa pero no se usa en el ciclo).
- **Por qué es imprescindible**: actualiza el estado de batallas en cada frame.
- **Efectos secundarios**: muta `_battles`, `_car_to_battle`, `_previous_positions`.

### `BattleTracker._detect_new_battles(cars)`
- **Qué hace**: detecta batallas entre coches adyacentes ordenados por posición.
- **Algoritmo**: ordena por `position`; para cada par `(a, b)` adyacente calcula gap
  con `_get_gap`; si `0 < gap < battle_threshold` (1.2 s por defecto) y **ninguno** de
  los dos está ya en una batalla (`_car_to_battle`), crea `Battle` y registra:
  - `_battles[slot_a] = battle` (clave = slot del coche de delante)
  - `_car_to_battle[slot_a] = slot_a` y `_car_to_battle[slot_b] = slot_a`.
- **Por qué es imprescindible**: detecta nuevas batallas.

### `Battle.intensity_score` (property)
- **Qué hace**: puntúa 0–1 la intensidad de la batalla.
- **Algoritmo** (suma acumulada, tope `min(score, 1.0)`):
  - Vueltas: `laps_battling >= 5` → `+0.3`; `>= 3` → `+0.2`; `>= 1` → `+0.1`.
  - Gap medio de `gap_history`: `< 0.5` → `+0.4`; `< 1.0` → `+0.3`; `< 2.0` → `+0.15`.
  - Tendencia (si hay ≥ 6 muestras): si `media(últimos 3) < media(anterior 3) - 0.3` → `+0.2`.
- **Por qué es imprescindible**: define "batalla intensa" que alimenta batallas emergentes/eventos.

### `BattleTracker._update_existing_battles(cars)`
- **Qué hace**: actualiza gaps y estado de cada batalla.
- **Algoritmo**: si ambos coches presentes en el frame, obtiene gap y lo añade a
  `gap_history` (máx 20 entradas); `is_intense = gap < 0.5`; `last_update = now`.
  Si falta algún coche, `is_active = False`.

### `BattleTracker._get_gap(car_a, car_b)`
- **Qué hace**: diferencia de tiempo con el líder.
- **Fórmula**: `gap = car_b.time_behind_leader - car_a.time_behind_leader` (a usa
  `safe_get('time_behind_leader', 0.0)`); si `gap < 999` devuelve `max(0, gap)`, si no `0`.

## Constantes / config relevante
- `battle_threshold_seconds` por defecto `1.2` (umbral de detección).
- Detección: `0 < gap < threshold`; intensidad: `gap < 0.5`.
- `gap_history` máx 20; detección de tendencia con `-0.3` s de diferencia.
- `laps_battling` se incrementa solo en batallas activas E intensas y solo al llamar `increment_lap_counter()`.

## Notas para la reescritura
- Dependencia de `models.race_car` y su adaptador `adapt_to_race_car` (protocolo con `safe_get`).
- `_battles` está indexado por el slot del coche de delante (clave del par) — no es el id de batalla.
- `car_metrics` se acepta en `update_battles` pero **no se usa**.
- Porte sencillo a cualquier lenguaje con struct/clase y colecciones.

## Advertencias / puntos de riesgo
- Una pareja ya batallando no re-detecta: solo se crea cuando ambos coches están libres; si se pierde la marca por `_remove_inactive_battles`... en realidad la batalla queda `is_active=False` pero **no se elimina** de `_battles`/`_car_to_battle`, bloqueando nuevas batallas para esos coches.
- `_previous_positions` se almacena y restaura pero no influye en el ciclo (posible resto de una versión anterior).
- `get_battle_for_car` busca por clave = slot del coche de delante (`battle.car1_id`); el coche detrás (`car2_id`) no tiene entrada directa en `_battles`.

→ Volver al [índice](README.md)