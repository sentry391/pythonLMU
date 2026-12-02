# Servicio de datos híbrido (`services/hybrid_data_service.py`)

## Propósito
Combina dos fuentes de datos: la API REST (vía `RaceDataService`, 5 Hz efectivo)
y la **shared memory** (50–100 Hz) para obtener telemetría de máxima frecuencia,
fusionándolas en un modelo `HybridRaceCar` por `slot_id`. Detecta penalizaciones,
cortes de chicane (*cuts*), combustible bajo y accidentes (detenciones/sudden stop).

## Rol en el sistema
- Lo consumen: la UI/overlays (vía callbacks `on_cars_updated`, `on_penalty_changed`,
  `on_cuts_changed`, `on_fuel_low`, `on_accident_detected`).
- Consume `RaceDataService` (caché REST) y `LMUSharedMemoryReader`.
- Se ejecuta en un `threading.Thread` daemon con bucle a **10 Hz**.
- Dependencias: `threading`, `time`, `loguru`, modelos `RaceCar` y `HybridRaceCar`,
  `services.race_data_service.RaceDataService`,
  `sharedmemory.lmu_shared_memory_reader.LMUSharedMemoryReader`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `HybridDataService` | Fusión REST + shared memory, detección de eventos y callbacks. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `HybridDataService.__init__(race_data_service, shared_memory_reader=None)` | Guarda servicios, inicializa `_hybrid_cars: Dict[int, HybridRaceCar]`, 5 listas de callbacks, estado `_running`, contadores de rendimiento e historiales de detección (`_last_penalties`, `_last_cuts`, `_last_fuel`, `_last_speed`). | `RaceDataService`, `Optional[LMUSharedMemoryReader]` | — |
| `is_running` (property) | ¡Estado de `_running`. | — | `bool` |
| `is_shared_memory_connected` (property) | `_shared_memory_reader.is_connected`. | — | `bool` |
| `cars` (property) | Dict `slot_id → HybridRaceCar`. | — | `Dict[int, HybridRaceCar]` |
| `on_cars_updated(callback)` | Registra callback de coches actualizados. | `Callable[[List[HybridRaceCar]], None]` | — |
| `on_penalty_changed(callback)` | Registra callback de cambio de penalización. | `Callable[[HybridRaceCar], None]` | — |
| `on_cuts_changed(callback)` | Registra callback de cambio de cortes de chicane. | `Callable[[HybridRaceCar], None]` | — |
| `on_fuel_low(callback)` | Registra callback de combustible bajo (< 10 %). | `Callable[[HybridRaceCar], None]` | — |
| `on_accident_detected(callback)` | Registra callback de accidente detectado. | `Callable[[HybridRaceCar], None]` | — |
| `start()` | Arranca hilo `_update_loop` daemon. | — | — |
| `stop()` | Para el bucle, `join(timeout=2)` y desconecta shared memory. | — | — |
| `_update_loop()` | Bucle principal: API + shared memory a 10 Hz. | — | — |
| `_update_from_api()` | Actualiza/crea/borra `HybridRaceCar` desde el caché REST y detecta accidentes. | — | — |
| `_update_from_shared_memory()` | Actualiza cada coche con datos SM y detecta cambios (penalización, cuts, fuel). | — | — |
| `_detect_accidents()` | Detecta detenciones súbitas / `finish_status` de accidente. | — | — |
| `get_performance_stats()` | Cadena con frecuencias calculadas y nº de coches. | — | `str` |

## Funciones esenciales (explicación detallada)

### `_update_loop()`
- **Qué hace**: orquesta las dos fuentes.
- **Algoritmo/pasos**:
  1. `sm_connected = self._shared_memory_reader.connect()` (una sola vez).
  2. Si no conecta: warning "Shared Memory not available. Using REST API only";
     si conecta: info "Ultra-fast data active".
  3. `while self._running:` → `_update_from_api()`; si `sm_connected` →
     `_update_from_shared_memory()`; `time.sleep(0.1)` (**10 Hz**).
  4. Excepción → `logger.error` + `time.sleep(1)`.
- **Por qué es imprescindible**: es el bucle que mantiene vivos los datos híbridos.
- **Efectos secundarios**: notifica callbacks; guarda timestamps de rendimiento.

### `_update_from_api()`
- **Qué hace**: sincroniza el dict `_hybrid_cars` con la lista `RaceCar` del caché REST.
- **Algoritmo/pasos**:
  1. `api_cars = race_data.get_latest_race_data()`; si vacía → retorna.
  2. Ignora slots `<= 0`.
  3. Si el slot no existe en `_hybrid_cars`, crea `HybridRaceCar(slot_id=...)`;
     después `hybrid_car.update_from_api(api_car)`.
  4. Borra los `HybridRaceCar` cuyo slot ya no esté en `active_ids`.
  5. `_detect_accidents()`.
  6. Incrementa `_api_update_count`, guarda `_last_api_update = time.time()`.
  7. Notifica a `_on_cars_updated` con `list(self._hybrid_cars.values())`
     (try/except por callback).
- **Por qué es imprescindible**: aporta la capa REST (estructura, penalizaciones
  reales, posiciones).
- **Efectos secundarios**: dispara `on_cars_updated` y `on_accident_detected`.

### `_update_from_shared_memory()`
- **Qué hace**: sobreescribe con datos de alta frecuencia y detecta transiciones.
- **Algoritmo/pasos**:
  1. `sm_data = reader.get_realtime_data()`; si `None` → retorna (sin notificar).
  2. Por cada `hybrid_car`:
     - Guarda `old_penalty`, `old_cuts`, `old_fuel`.
     - `hybrid_car.update_from_shared_memory(sm_data)`.
     - Si `old_penalty != current` **y** `current != NO_PENALTY` → notifica
       `on_penalty_changed`.
     - Si `old_cuts != current` **y** `current > old_cuts` → notifica `on_cuts_changed`.
     - Si `old_fuel > 0 and fuel_percent < 10 and old_fuel > fuel_liters` →
       notifica `on_fuel_low`.
  3. Incrementa `_sm_update_count`, guarda `_last_sm_update`.
- **Por qué es imprescindible**: aporta la frecuencia 50–100 Hz (neumáticos,
  combustible, motor) que la API no da.
- **Efectos secundarios**: callbacks de penalización/cuts/fuel; logs info.
  Nota: no llama a `_on_cars_updated` en este paso (solo en `_update_from_api`).

### `_detect_accidents()`
- **Qué hace**: detecta accidentes a partir del `finish_status`.
- **Algoritmo/pasos**:
  1. Por cada coche: si `is_in_pit` o `not is_on_track` → pone `_last_speed[slot] = 0`
     y continua.
  2. `finish_status` en minúsculas; `is_real_accident = "accident" in finish_status`.
  3. Si `is_real_accident and not car.is_still_racing` → notifica `on_accident_detected`
     (y log info con conductor y slot).
  4. Si el slot no está en `_last_speed` lo inicializa a 0 (no usa el historial
     para decidir, solo registra).
- **Por qué es imprescindible**: es la fuente de avisos de accidente en vivo.
- **Efectos secundarios**: invoca `on_accident_detected`.

### `get_performance_stats()`
- **Qué hace**: calcula frecuencias instantáneas.
- **Algoritmo/pasos**: `api_hz = 1000.0 / (time.time() - _last_api_update)` si existe
  timestamp; igual para SM. Devuelve `f"API: {api_hz:.1f}Hz | SM: {sm_hz:.1f}Hz | Cars: {len(...)}"`.
  Nota: la fórmula divide 1000 por segundos, por lo que el resultado NO es Hz real
  (es 1000/s).

## Constantes / config relevante
- Bucle principal a **10 Hz** (`time.sleep(0.1)`).
- Frecuencias nominales de log: `API REST: 5Hz | Shared Memory: 50-100Hz`.
- Umbra de combustible bajo: `fuel_percent < 10` y `old_fuel > 0`.
- `LMU_PenaltyTypes.NO_PENALTY`: umbral para no notificar penalizaciones.
- `join(timeout=2)` en `stop()`.

## Notas para la reescritura
- Dependencias: `threading`, `time`, `RaceCar`, `HybridRaceCar`,
  `LMUSharedMemoryReader`. El modelo `HybridRaceCar` ya incorpora la lógica de
  fusión (`update_from_api`, `update_from_shared_memory`) — este servicio solo orquesta.
- El bucle "5 Hz" de la API no es real: `_update_from_api` se llama a 10 Hz pero
  depende de que `RaceDataService` haya refrescado su caché (que corre a 2 Hz).
- En la reescritura mantener la distinción de dos pasos de actualización con
  transiciones (old→new) para no repetir eventos.
- Los callbacks de penalización/cuts/fuel se disparan SOLO en el paso de shared
  memory; los de accidente y coches actualizados solo en el paso de API.

## Advertencias / puntos de riesgo
- **Bug de rendimiento posible**: `_update_from_shared_memory` escribe
  `update_from_shared_memory(sm_data)` a cada coche con el MISMO `sm_data` global;
  la lectura del dict (`self.cars`) no está protegida con lock (race entre escritura
  del hilo y lectura de la UI).
- `get_performance_stats` usa una fórmula optimista (1000/s), no Hz matemáticos.
- Los callbacks `on_penalty_changed`/`on_cuts_changed`/`on_fuel_low` no están
  envueltos en try/except dentro de `_update_from_shared_memory` (a diferencia de
  `_update_from_api`): una excepción en un callback rompe el bucle.
- En `_update_from_api` los coches nuevos se crean y actualizan; los coches
  eliminados se borran del dict, pero `_last_penalties`/`_last_cuts`/`_last_fuel`
  no se limpian (dicts históricos pueden acumular slots muertos).

→ Volver al [índice](README.md)