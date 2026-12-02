# Servicio de datos de carrera (`services/race_data_service.py`)

## Propósito
Servicio con hilo propio que encuesta la API REST de LMU a **2 Hz** (cada 0,5 s)
y mantiene en caché las dos fuentes de datos: clasificación (`DriverStanding`) y
coches (`RaceCar`). Expone getters thread-safe y notifica a callbacks tras cada
actualización.

## Rol en el sistema
- Lo consume `HybridDataService` (obtiene `get_latest_race_data()` del caché),
  la UI y los autopilotos vía los getters.
- Consume `LmuClient.get_standings()` y `LmuClient.get_session_info()`.
- Se ejecuta en un `threading.Thread` daemon, lanzado con `start()`, con bucle
  infinito mientras `_running`.
- Dependencias: `threading`, `time`, `copy`, `loguru`, modelos `RaceCar`,
  `DriverStanding`, `SessionInfo`, y `services.lmu_client.LmuClient`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `RaceDataService` | Caché thread-safe de standings + cars + session info; hilo de actualización. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `RaceDataService.__init__(client)` | Guarda cliente, inicializa cachés (`_latest_cars`, `_latest_standings`, `_session_info`, `_last_update`, `_sorted_standings`, `_standings_dirty=True`), crea `threading.Lock()`, lista de callbacks y estado de hilo. | `client: LmuClient` | — |
| `add_update_handler(callback)` | Registra un callback sin argumentos que se llama tras cada ciclo. | `callback: Callable[[], None]` | — |
| `start()` | Arranca el hilo `_update_loop` (daemon). | — | — |
| `stop()` | Pone `_running=False` y espera al hilo con `join(timeout=2)`. | — | — |
| `_update_loop()` | Bucle principal: REST + derivación + notificación + sleep. | — | — |
| `_update_cars_inplace(new_cars)` | Actualiza/añade/elimina los `RaceCar` en caché preservando instancias. | `List[RaceCar]` | — |
| `_update_standings_inplace(new_standings)` | Ídem para `DriverStanding`. | `List[DriverStanding]` | — |
| `_copy_car_data(existing, new)` | Copia campos de un `RaceCar` nuevo a uno existente. | `RaceCar, RaceCar` | — |
| `_copy_standing_data(existing, new)` | Copia campos de un `DriverStanding` nuevo a uno existente. | `DriverStanding, DriverStanding` | — |
| `get_latest_race_data()` | Lista de coches actual (copia superficial bajo lock). | — | `List[RaceCar]` |
| `get_latest_standings()` | Standings ordenados por (`car_class_order`, `position`), con caché de ordenado; devuelve copia. | — | `List[DriverStanding]` |
| `get_session_info()` | Info de sesión actual. | — | `Optional[SessionInfo]` |
| `get_latest_session_info()` | Alias de `get_session_info()`. | — | `Optional[SessionInfo]` |
| `get_car_by_slot(slot_id)` | Busca un coche por slot. | `slot_id` (int) | `Optional[RaceCar]` |
| `get_standings_by_class(car_class)` | Standings filtrados por clase exacta. | `car_class` (str) | `List[DriverStanding]` |
| `get_leader()` | Coche con `position == 1`. | — | `Optional[RaceCar]` |
| `get_focused_car()` | Coche del slot enfocado según `client.last_focused_slot_id`. | — | `Optional[RaceCar]` |
| `update_session_info(session)` | Sobrescribe la sesión manualmente (thread-safe). | `session: SessionInfo` | — |

## Funciones esenciales (explicación detallada)

### `_update_loop()`
- **Qué hace**: ciclo de refresco de datos.
- **Algoritmo/pasos**:
  1. `while self._running:` llamadas REST: `standings = client.get_standings()` y
     `session = client.get_session_info()`.
  2. Bajo `with self._lock:`:
     - Si hay `standings`: `_update_standings_inplace(standings)`, marca
       `_standings_dirty = True`, DERIVA los `RaceCar` con
       `[s.to_race_car() for s in standings]` (evita una segunda llamada REST) y
       llama a `_update_cars_inplace(cars)`.
     - Si hay `session`: `self._session_info = session`.
  3. FUERA del lock notifica a cada callback con try/except (error → log).
  4. `time.sleep(0.5)` (2 Hz).
  5. Ante excepción global: `logger.error` y `time.sleep(1)`.
- **Por qué es imprescindible**: es la única fuente de datos de carrera; sin él
  `_latest_cars`/`_latest_standings` quedan vacíos.
- **Efectos secundarios**: notifica callbacks, mantiene `_last_update` (campo
  definido pero nunca escrito en este bucle), sleep de 0,5-1 s.

### `_update_standings_inplace()` / `_update_cars_inplace()`
- **Qué hace**: mantienen los objetos en caché actualizados *en el sitio*
  (misma identidad de objeto) en lugar de reemplazar las listas, para que los
  consumidores que guardan referencias vean los cambios.
- **Algoritmo/pasos** (idéntico en ambos):
  1. Si `not new`: salir.
  2. Construyen índice `{slot_id: item}` de los nuevos.
  3. Si la caché está vacía → `copy.copy(new_lista)`.
  4. Si no: índice `{slot_id: índice}` de la caché; por cada nuevo: si existe en la
     caché, copia campo a campo (`_copy_*_data`); si no, lo añade (`append`).
  5. Después elimina de la caché los slots que ya no aparecen en los nuevos
     (`[c for c in cache if c.slot_id in new_index]`).
- **Por qué es imprescindible**: sin la actualización in-place, cada ciclo
  reemplazaría los objetos y los índices/referencias externos se invalidarían.
- **Efectos secundarios**: muta las instancias existentes; las listas se
  reasignan (por lo que los getters devuelven copias).

### `_copy_car_data()` / `_copy_standing_data()`
- **Qué hace**: copian un conjunto fijo de campos mediante `getattr`/`setattr`.
- **Algoritmo/pasos**: iteran listas de nombres de campo; solo copian si el objeto
  nuevo tiene el atributo (`if hasattr(new, field): setattr(existing, field, getattr(new, field))`).
  - `_copy_car_data` copia 25 campos: `driver_name`, `car_class_raw`, `position`,
    `laps_completed`, `last_lap_time`, `best_lap_time`, `lap_distance`, `sector`,
    `pitting`, `penalties`, `vehicle_name`, `vehicle_filename`, `team_name`,
    `pit_stop_count`, `stint_laps`, `speed`, `time_behind_leader`,
    `time_behind_next`, `lap_delta`, `position_change`, `finish_status`,
    `fuel_fraction`, `tire_compound_front`, `tire_compound_rear`.
  - `_copy_standing_data` copia 30 campos (con duplicados): `driver_name`,
    `car_class`, `position`, `laps_completed`, `last_lap_time`, `best_lap_time`,
    `lap_distance`, `sector`, `pitting`, `penalties`, `vehicle_name`,
    `vehicle_filename`, `team_name`, `pit_stop_count`, `stint_laps`, `speed`,
    `tire_compound_name_front`, `tire_compound_name_rear`, `fuel_fraction`,
    `time_behind_leader`, `time_behind_next`, `lap_delta`, `position_change`,
    `finish_status`, `position_in_class`, `steam_id`, `car_number`, `has_focus`,
    `in_control`, `pit_status`, `in_garage_stall`, `laps_behind_next`,
    `laps_behind_leader`, `speed` (lista repetida).
- **Por qué es imprescindible**: garantiza que las instancias preservadas no se
  queden con datos obsoletos.
- **Efectos secundarios**: ninguno fuera del objeto.

### `get_latest_standings()`
- **Qué hace**: devuelve standings ordenados con caché de ordenado (flag `_standings_dirty`).
- **Algoritmo/pasos**:
  1. Bajo lock: si no hay standings devuelve `[]`.
  2. Si `_standings_dirty` es `True`, reordena con
     `sorted(s._latest_standings, key=lambda s: (s.car_class_order, s.position))`
     y pone el flag a `False`. Busa que la posición original de la API se conserva
     en `DriverStanding.position`; el orden usa además `car_class_order`.
  3. Devuelve `copy.copy(self._sorted_standings)`.
- **Por qué es imprescindible**: ordenar en cada llamada era el cuello de botella
  que este caché resuelve; la UI lo consume de forma muy frecuente.
- **Efectos secundarios**: mutación perezosa de `_sorted_standings`.

## Constantes / config relevante
- Frecuencia de actualización: `time.sleep(0.5)` → **2 Hz**.
- `time.sleep(1)` ante error.
- `join(timeout=2)` en `stop()`.
- Hilo daemon: `threading.Thread(target=self._update_loop, daemon=True)`.
- `_standings_dirty=True` inicial → reordena en la primera consulta.

## Notas para la reescritura
- Uso de `threading.Lock()` para las lecturas/escrituras de estado compartido; en
  otros lenguajes: `lock`/`mutex`, o bien mover a un único hilo de actor/event loop.
- `copy.copy` (copia superficial) en los getters: consume devuelven listas nuevas
  pero objetos compartidos.
- La derivación `standing.to_race_car()` evita una segunda llamada REST: patrón a
  mantener (el costo es de CPU, no de red).
- No usa asyncio; es threading puro con `time.sleep`.

## Advertencias / puntos de riesgo
- `_last_update` se inicializa pero NUNCA se actualiza en `_update_loop` (campo
  muerto, salvo uso externo).
- Los callbacks se notifican fuera del lock pero dentro del mismo hilo de
  `_update_loop`; un callback lento retrasa el siguiente ciclo de refresco.
- `get_latest_standings` devuelve standings ordenados por `car_class_order`
  (campo del modelo) + `position`, no solo por posición global.
- `get_standings_by_class` compara `car_class` exacto (no normaliza).
- `get_focused_car()` depende de que `client.last_focused_slot_id` esté poblado
  por una llamada previa a `focus_driver()`.

→ Volver al [índice](README.md)