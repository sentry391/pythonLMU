# Inicializador de servicios (`services/service_initializer.py`)

## Propósito
Centraliza la creación de todos los servicios de la aplicación en un único punto
(`main.py` no construye dependencias a mano). Crea los servicios en el orden
correcto según sus dependencias y devuelve un `dict` con todas las instancias.

## Rol en el sistema
- Lo consume `main.py` (punto de entrada de la aplicación) llamando a
  `ServiceInitializer.create_services()` o a la función conveniencia `init_services()`.
- Se ejecuta una sola vez, al arranque, de forma síncrona (no tiene hilo propio).
- Depende de: `LmuClient`, `RaceDataService`, `TelemetryDataService`,
  `PinnedCarService`, `DriverHistoryTracker`, `HybridDataService`,
  `OverlayServerService`, `SettingsService`, `ReplayEventsStore`,
  `LMUSharedMemoryReader`, `DriverAutopilot`, `CameraAutopilot`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ServiceInitializer` | Fábrica estática de servicios: `create_services()` y `create_autopilots()`. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ServiceInitializer.create_services()` | Crea todos los servicios y sus dependencias en orden. | — (estático) | `dict` con claves: `client`, `race_data`, `telemetry`, `pinned_car`, `history_tracker`, `hybrid_data`, `replay_events`, `overlay_server`, `settings` |
| `ServiceInitializer.create_autopilots(client, race_data, pinned_car, driver_history=None, use_ml=True)` | Crea los dos autopilotos (piloto y cámara). | `client` (LmuClient), `race_data` (RaceDataService), `pinned_car` (PinnedCarService), `driver_history` (DriverHistoryTracker opcional), `use_ml` (bool) | `tuple` `(driver_autopilot, camera_autopilot)` |
| `init_services()` | Función de conveniencia de nivel módulo. | — | Igual que `create_services()` |

## Funciones esenciales (explicación detallada)

### `ServiceInitializer.create_services()`
- **Qué hace**: instancia y cablea todos los servicios.
- **Algoritmo/pasos**:
  1. Lee `os.getenv("LMU_API_URL", "http://localhost:6397")` para la URL base de LMU.
  2. Crea `LmuClient(base_url=api_url)`.
  3. Crea `RaceDataService(client)` (depende del cliente REST).
  4. Crea UN solo `LMUSharedMemoryReader()` compartido (comentario del código: cada
     lector tiene su propio estado de *cooldown* de detección de impactos, por lo
     que compartir evita detecciones duplicadas).
  5. Crea `TelemetryDataService(shared_memory_reader=shared_mem_reader)`.
  6. Crea `PinnedCarService()` y `DriverHistoryTracker()` (sin dependencias).
  7. Crea `HybridDataService(race_data, shared_memory_reader=shared_mem_reader)`.
  8. Crea `ReplayEventsStore()` y `OverlayServerService(8081, replay_events, client)`.
  9. Crea `SettingsService()` y llama a `settings.load()` (carga `config/settings.json`).
  10. Devuelve el `dict` con todos los servicios.
- **Por qué es imprescindible**: sin él la aplicación no arranca; es el único
  punto que garantiza que todos los servicios compartan la misma instancia de
  `LmuClient` y del lector de memoria compartida.
- **Efectos secundarios**: cualquier error se registra con `logger.error` y se
  relanza como `RuntimeError("Service initialization failed: ...")` (se envuelve
  el mensaje original).

### `ServiceInitializer.create_autopilots(...)`
- **Qué hace**: construye el par de autopilotos.
- **Algoritmo/pasos**:
  1. La IP importa `DriverAutopilot` y `CameraAutopilot` dentro de la función
     (import diferido / perezoso).
  2. `use_ml = use_ml and os.getenv("LMU_USE_ML", "true").lower() == "true"` — el ML
     está activado por defecto (variable de entorno `LMU_USE_ML`, valor por defecto `"true"`).
  3. Crea `DriverAutopilot(client, race_data, pinned_car, interval=10, use_enhanced=True, learning_enabled=use_ml)`.
  4. Crea `CameraAutopilot(client, race_data, driver_autopilot, switch_interval=15, learning_enabled=use_ml)`.
- **Por qué es imprescindible**: sin los autopilotos no existe dirección de cámara
  ni pilotaje automático.
- **Efectos secundarios**: registra en log la creación con `logger.info`.

## Constantes / config relevante
- Variable de entorno `LMU_API_URL` (default `"http://localhost:6397"`).
- Variable de entorno `LMU_USE_ML` (default `"true"`).
- `interval=10` del `DriverAutopilot`.
- `switch_interval=15` del `CameraAutopilot`.
- Puerto del servidor de overlays fijado a `8081`.

## Notas para la reescritura
- Dependencias de bibliotecas: `loguru` (logging), `requests` (indirecta vía
  `LmuClient`). No usa bibliotecas de ML directamente aquí.
- Uso del patrón *fábrica estática*; en otros lenguajes se podría usar un
  contenedor de inyección de dependencias (DI).
- La instancia única de `LMUSharedMemoryReader` compartida entre
  `TelemetryDataService` y `HybridDataService` es un detalle crítico de diseño:
  si en el nuevo lenguaje se crearan dos lectores, la detección de impactos
  duplicaría eventos por cooldowns independientes.

## Advertencias / puntos de riesgo
- Si una excepción ocurre a mitad de la creación, no hay limpieza (no se cierran
  servicios ya creados); simplemente se propaga `RuntimeError`.
- Los autopilotos se crean con import diferido dentro de la función; el módulo
  `autopilot.*` debe existir o fallará en tiempo de ejecución, no al importar.
- `driver_history` se acepta como parámetro pero no se pasa a ningún autopiloto
  en la implementación actual.
- La creación es síncrona; `main.py` es quien debe arrancar (`start()`) los
  servicios con bucles.

→ Volver al [índice](README.md)