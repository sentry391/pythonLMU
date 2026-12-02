# Módulo Race Data Buffer (`autopilot/race_data_buffer.py`)

## Propósito
Implementa un patrón **productor-consumidor** thread-safe que separa la captura de
datos de telemetría (carrera) del proceso de toma de decisiones, evitando que la
latencia de red afecte al cambio de cámaras. Guarda el snapshot más reciente (el
último) y ofrece lecturas no bloqueantes.

## Rol en el sistema
- **Qué consume**: `models.race_car.RaceCar` (solo para el typing), `threading`,
  `dataclasses`, `datetime`.
- **Quién lo consume**: `autopilot/driver_autopilot_core.py` importa `RaceDataBuffer`
  y `RaceDataProducer`. El hilo productor (fetcher de red) escribe; el consumidor
  (decision maker) lee cada ciclo.
- **Cuándo se ejecuta**: `RaceDataProducer` corre en un **hilo propio daemon**
  (`threading.Thread(target=self._run, daemon=True)`) lanzado con `start()`; loop de
  sondeo cada `poll_interval_ms`. `RaceDataBuffer` es pasivo, accesible desde ambos hilos.
- **Dependencias importantes**: `threading.RLock`; el servicio de datos debe exponer
  `get_latest_race_data()` y `get_session_info()`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `RaceDataSnapshot` | Dataclass inmutable: `cars`, `session_info`, `timestamp`. Property `age_ms` (edad del snapshot en ms). |
| `RaceDataBuffer` | Buffer thread-safe (RLock) con escritura/relectura del último snapshot, control de frescura y flags de productor. |
| `RaceDataProducer` | Hilo que sondea un `race_data_service` y escribe en el buffer cada `poll_interval_ms`. |

## Inventario completo de funciones
### `RaceDataBuffer`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(max_age_ms=1000.0)` | Estado: RLock, snapshot, `_max_age_ms`, `_last_update`, `_update_count`, `_producer_active` | `float` | — |
| `write(cars, session_info=None)` | Crea `RaceDataSnapshot` con timestamp ahora y lo guarda; incrementa `_update_count` | `List[RaceCar], Any` | `None` |
| `read()` | Snapshot más reciente o `None` si vacío o rancio | — | `Optional[RaceDataSnapshot]` |
| `read_cars()` | `read().cars` o `[]` | — | `List[RaceCar]` |
| `read_session_info()` | `read().session_info` o `None` | — | `Any` |
| `_is_stale()` | `age_ms > _max_age_ms` | — | `bool` |
| `is_fresh` (property) | Snapshot existe y no está rancio | — | `bool` |
| `age_ms` (property) | Edad del snapshot o `float('inf')` si vacío | — | `float` |
| `update_count` (property) | Número de escrituras recibidas | — | `int` |
| `clear()` | Pone snapshot a `None` | — | `None` |
| `set_producer_active(active)` | Marca al productor activo/inactivo | `bool` | `None` |
| `producer_active` (property) | Flag de productor | — | `bool` |

### `RaceDataProducer`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(buffer, race_data_service, poll_interval_ms=500.0)` | Guarda buffer/servicio y convierte intervalo a segundos | `RaceDataBuffer, Any, float` | — |
| `start()` | Lanza el hilo daemon `_run` (idempotente) y marca productor activo | — | `None` |
| `stop()` | Pone `_running=False`, desactiva productor, `join(timeout=2.0)` | — | `None` |
| `_run()` | Bucle: `get_latest_race_data()` + `get_session_info()` → `buffer.write(...)`; espera `_poll_interval`; try/except con `logging.warning` | — | `None` |
| `is_running` (property) | Estado del hilo | — | `bool` |

## Funciones esenciales (explicación detallada)

### `RaceDataBuffer.write(cars, session_info)` / `read()`
- **Qué hace**: escribe/relee el último snapshot bajo `RLock`.
- **Algoritmo de escritura**: crea `RaceDataSnapshot(cars, session_info,
  datetime.now())`, lo asigna a `_snapshot`, actualiza `_last_update` y `_update_count += 1`.
- **Algoritmo de lectura**: si `_snapshot is None` → `None`. Si `_is_stale()` → `None`.
  Si no, devuelve el snapshot. Un snapshot rancio se considera "sin datos" (el tracker
  seguirá con el snapshot anterior hasta que expire).
- **Por qué es imprescindible**: separa hilos de red y decisión sin bloqueos ni datos corruptos.

### `RaceDataBuffer._is_stale()`
- **Fórmula**: `age_ms = (datetime.now() - _last_update) * 1000`; `stale` si
  `age_ms > _max_age_ms` (por defecto 1000 ms = 1 s).

### `RaceDataProducer._run()`
- **Qué hace**: bucle infinito de sondeo hasta `stop()`.
- **Algoritmo**: mientras `_running`: intenta `cars =
  self._race_data.get_latest_race_data()` y `session_info =
  self._race_data.get_session_info()`; `self._buffer.write(cars, session_info)`.
  Cualquier excepción → `logging.getLogger(__name__).warning(...)` (usa `logging`
  estándar, no `loguru`). Luego `time.sleep(poll_interval)` (por defecto 0.5 s).
- **Por qué es imprescindible**: alimenta de datos frescos todo el autopilot.
- **Efectos secundarios**: hilo daemon; escritura continua en el buffer; warnings en consola.

### `RaceDataProducer.start()` / `stop()`
- `start`: bajo lock, si `_running` ya está → retorna; si no, `_running=True`,
  `buffer.set_producer_active(True)`, crea `Thread(target=_run, daemon=True)` y `.start()`.
- `stop`: bajo lock `_running=False`, `set_producer_active(False)`; fuera del lock
  `thread.join(timeout=2.0)`, resetea `_thread=None`.

## Constantes / config relevante
- `max_age_ms` por defecto `1000.0` (1 s de frescura máxima).
- `poll_interval_ms` por defecto `500.0` (0.5 s entre sondeos).
- Hilo daemon; `join(timeout=2.0)` en parada.
- Snapshot con `timestamp = datetime.now()` en cada escritura.

## Notas para la reescritura
- Uso de `threading.RLock` (reentrante) en vez de `Lock`: permite que métodos internos
  que ya tienen el lock llamen a otros métodos con lock.
- `RaceDataProducer` importa `logging` dentro de `_run` (import local), es decir, usa
  el logging estándar de Python y no `loguru` a diferencia del resto del proyecto.
- Patrón fácil de portar: en C# `lock` + `volatile`; en C++ `std::mutex`/`shared_mutex`;
  en Go `sync.RWMutex`.
- `_is_stale` se computa dos veces en `read` (una en el `if`, otra vía `read_cars` que
  llama `read`) — sin riesgo por estar bajo lock, pero ineficiente.

## Advertencias / puntos de riesgo
- `read()` devuelve el snapshot **compartido** (no una copia): el consumidor podría
  mutar los objetos `RaceCar` y corromper lecturas futuras.
- Después de `_is_stale()`, sigue devolviendo `None` hasta que el productor escriba de
  nuevo: cuidado con la política de "sin datos".
- `stop()` espera hasta 2 s; si el hilo está haciendo `sleep(poll_interval)` largo y
  `poll_interval_ms` se configuró > 2000, `join` puede terminar por timeout quedando
  `_thread = None` mientras el hilo aún corre (entonces el `while self._running` lo detiene).
- `_producer_active` no bloquea ninguna operación del buffer: solo es informativo.

→ Volver al [índice](README.md)