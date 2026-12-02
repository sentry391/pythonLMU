# Servicio de datos de telemetría (`services/telemetry_data_service.py`)

## Propósito
Lee la telemetría de LMU desde **memoria compartida** (shared memory) a **10 Hz**
y alimenta el motor de detección de incidentes (port del pipeline de broadcast de
C++). Notifica impactos (formato legacy `ImpactEvent`) e incidentes clasificados
(modelo `Incident`).

## Rol en el sistema
- Lo consumen: la UI (eventos `impact_detected`, `incident_detected`), autopilotos
  y el incident replay (consume los incidentes).
- Consume: `LMUSharedMemoryReader` (o `MockSharedMemoryReader` si `use_mock=True`)
  y `IncidentDetector`.
- Se ejecuta en un `threading.Thread` daemon que crea un **bucle `asyncio` propio**
  dentro de ese hilo (`_run_loop`).
- Dependencias: `asyncio`, `threading`, `time`, `loguru`, `dataclasses`,
  `sharedmemory.lmu_shared_memory_reader`, `incidents.incident_detector`,
  `incidents.models` (`Incident`, `Severity`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ImpactEvent` (dataclass) | Evento de impacto legacy: `magnitude`, `slot_id`, `timestamp`, `race_time`. |
| `TelemetryDataService` | Hilo que sondea shared memory, ejecuta el detector de incidentes y despacha callbacks. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `TelemetryDataService.__init__(shared_memory_reader=None, use_mock=False)` | Elige lector (mock si `use_mock`; si no, el proporcionado o uno nuevo), inicializa callbacks (`_impact_callbacks`, `_incident_callbacks`), `_incident_detector = IncidentDetector()`, estado `_last_speed`, `_last_position`, `_accidents_enabled=True`. | `Optional[LMUSharedMemoryReader]`, `bool` | — |
| `is_shared_memory_connected` (property) | `True` si `_reader.is_connected`. | — | `bool` |
| `impact_detected` (property) | Lista de callbacks legacy de impacto. | — | `List[Callable]` |
| `incident_detected` (property) | Lista de callbacks de incidentes. | — | `List[Callable]` |
| `add_impact_handler(callback)` | Registra handler de eventos legacy de impacto. | `Callable[[ImpactEvent], None]` | — |
| `add_incident_handler(callback)` | Registra handler de incidentes clasificados. | `Callable[[Incident], None]` | — |
| `set_accidents_enabled(enabled)` | Habilita/deshabilita el reenvío de eventos de accidente. | `bool` | — |
| `_run_loop()` | Crea el event loop asyncio y ejecuta la tarea `_update_loop()` hasta cancelar. | — | — |
| `start()` | Conecta el reader, marca `_running` y arranca el hilo. | — | — |
| `stop()` | Cancela la tarea asyncio de forma thread-safe, hace `join(timeout=2)` y desconecta el reader. | — | — |
| `_update_loop()` (async) | Bucle principal a 10 Hz. | — | — |
| `_dispatch_incident(incident, game_time)` | Despacha un incidente a los handlers legacy y a los nuevos. | `Incident`, `float` | — |
| `_severity_magnitude(incident)` (staticmethod) | Mapea severidad a magnitud 0..1. | `Incident` | `float` |
| `_process_telemetry(data)` | Procesa telemetría (vacío, "pass"). | `dict` | — |
| `_process_graphics(data)` | Procesa gráficos (vacío, "pass"). | `dict` | — |
| `get_current_telemetry()` | Instantánea de telemetría actual. | — | `Optional[dict]` |
| `get_graphics()` | Datos de gráficos actuales. | — | `Optional[dict]` |

## Funciones esenciales (explicación detallada)

### `_run_loop()` y el modelo de hilos
- **Qué hace**: da a cada hilo SU PROPIO event loop asyncio.
- **Algoritmo/pasos**:
  1. `self._loop = asyncio.new_event_loop()`; `asyncio.set_event_loop(self._loop)`.
  2. `self._task = self._loop.create_task(self._update_loop())`.
  3. `self._loop.run_until_complete(self._task)`; ante `CancelledError` hace `pass`.
  4. `finally`: cierra el loop y lo deja a `None`, la tarea a `None`.
- **Por qué es imprescindible**: es lo que permite que `start()`/`stop()` se llamen
  desde otro hilo y que el bucle asyncio viva en un hilo propio sin bloquear la UI.

### `_update_loop()` (async) — 10 Hz
- **Qué hace**: sondeo de shared memory + ejecución del detector de incidentes.
- **Algoritmo/pasos**:
  1. `while self._running:`:
     - `rt_data = self._reader.get_realtime_data()`; si existe → `_process_telemetry(rt_data)`.
     - `game_state = self._reader.get_game_state()`; si no es `None` →
       `incidents = self._incident_detector.analyze(game_state)`, y por cada daño
       `self._dispatch_incident(inc, game_state.game_time)`.
  2. `await asyncio.sleep(0.1)` → **10 Hz**.
  3. `CancelledError` → `break`. Excepción genérica → `logger.error` + `await asyncio.sleep(1)`.
- **Por qué es imprescindible**: es el único punto que convierte los datos crudos
  de shared memory en incidentes accionables.
- **Efectos secundarios**: invoca callbacks (impactos e incidentes), bloquea el
  hilo durante los `sleep`s.

### `_dispatch_incident(incident, game_time)`
- **Qué hace**: puente entre el detector y los consumidores.
- **Algoritmo/pasos**:
  1. Si `not self._accidents_enabled`: retorna inmediatamente (delay gate).
  2. `race_time = incident.game_time if incident.game_time > 0 else game_time`.
  3. Construye `ImpactEvent(magnitude=_severity_magnitude(incident),
     slot_id=incident.driver_id, timestamp=time.time(), race_time=race_time)`.
  4. Invoca cada callback de `_impact_callbacks` (con try/except).
  5. Invoca cada callback de `_incident_callbacks` con el `Incident` completo
     (con try/except).
- **Por qué es imprescindible**: mantiene la interfaz legacy (`ImpactEvent`)
  intacta para UI/auto-replay mientras aporta el modelo rico `Incident`.
- **Efectos secundarios**: dispara callbacks registrados.

### `_severity_magnitude(incident)`
- **Qué hace**: convierte severidad en magnitud escalar.
- **Algoritmo/pasos**: `mapping = {LIGHT: 0.3, MODERATE: 0.5, SEVERE: 0.7, CRITICAL: 1.0}`;
  devuelve `mapping.get(incident.severity, 0.5)` (default 0.5).
- **Por qué es imprescindible**: los handlers legacy solo entienden magnitudes.

### `start()` / `stop()`
- `start()`: `_reader.connect()`, `_running=True`, arranca hilo daemon con `_run_loop`.
- `stop()`: `_running=False`; si el loop está corriendo, `loop.call_soon_threadsafe(self._task.cancel)`
  (o `loop.stop` si no hay tarea); `join(timeout=2)`; `_reader.disconnect()`.

## Constantes / config relevante
- Frecuencia del bucle: `asyncio.sleep(0.1)` → **10 Hz**.
- Mapa de magnitudes por severidad: `LIGHT=0.3`, `MODERATE=0.5`, `SEVERE=0.7`,
  `CRITICAL=1.0`, otro → `0.5`.
- `_accidents_enabled` inicial `True`.
- `join(timeout=2)` en `stop()`.

## Notas para la reescritura
- No usa `requests`; el dato llega por **shared memory** (lectura de bajo nivel que
  abstrae `LMUSharedMemoryReader`), no por red.
- Combina `threading` + `asyncio` en un solo servicio: patrón delicado de
  reproducir. Alternativa: hilo + loop de polling simple sincrónico con
  `time.sleep`.
- `_process_telemetry` y `_process_graphics` son stub vacíos (`pass`): son puntos
  de extensión previstos, no lógica real.
- Modelo legacy: los handlers "de impacto" reciben un `ImpactEvent` artificial
  derivado del incidente (magnitud = severidad mapeada); no existe detección de
  "impacto" independiente en este archivo (se eliminó la heurística `check_impacts()`).

## Advertencias / puntos de riesgo
- `slot_id` del `ImpactEvent` se toma de `incident.driver_id` (campo del modelo
  de incidentes), no de un `slot_id` de telemetría: verificar que `driver_id`
  equivale a slot en el nuevo lenguaje.
- `_last_speed` y `_last_position` se inicializan pero nunca se usan en el flujo
  actual (estado muerto en este servicio).
- Existe un único `IncidentDetector` compartido; su estado interno (cooldowns)
  influye en la detección. El lector de memoria compartida se comparte con
  `HybridDataService` (ver `service_initializer`) para evitar cooldowns duplicados.
- Si `get_realtime_data()` devuelve `None`, el ciclo no hace nada en ese paso pero
  sigue intentando el detector.

→ Volver al [índice](README.md)