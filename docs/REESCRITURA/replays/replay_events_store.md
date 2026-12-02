# ReplayEventsStore (`replays/replay_events_store.py`)

## Propósito
Almacén en memoria de los eventos de replay publicados, accesible por el servidor
de overlays para mostrarlos en pantalla. Guarda los N últimos eventos (default
100) y permite consultarlos filtrados por tipo con límite.

## Rol en el sistema
- Lo consume/consulta el servidor de overlays (`OverlayServerService`) y, en
  general, cualquier componente que quiera exponer "eventos de replay" vía HTTP.
- Lo alimenta quien quiera publicar un evento de replay (métodos `add_event`).
- Se ejecuta de forma pasiva; no tiene hilos.
- Depende de: stdlib (`typing`, `dataclasses`, `datetime`), `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ReplayEventData` | Dataclass de un evento: `event_id`, `timestamp`, `event_type`, `slot_id`, `driver_name`, `description`, `data` (dict). |
| `ReplayEventsStore` | Lista ordenada de eventos (más reciente primero) con tamaño máx. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ReplayEventsStore.__init__(max_events=100)` | Crea la lista y fija el límite. | `max_events: int` | — |
| `ReplayEventsStore.add_event(event)` | Inserta al frente y recorta a `max_events`. | `event: ReplayEventData` | `None` |
| `ReplayEventsStore.get_events(event_type=None, limit=20)` | Devuelve dicts planos (event_id, timestamp ISO, type, slot_id, driver_name, description + `**e.data`), filtrado por tipo y límite. | `event_type: str = None, limit: int = 20` | `List[Dict[str, Any]]` |
| `ReplayEventsStore.clear()` | Vacía la lista y loguea. | | `None` |
| `ReplayEventsStore.get_last_event()` | Evento más reciente o `None`. | | `ReplayEventData` |

## Funciones esenciales (explicación detallada)

### `ReplayEventsStore.add_event(event)`
- `self._events.insert(0, event)`. Si `len(_events) > self._max_events`, trunca
  `self._events = self._events[:self._max_events]` (descarta los más antiguos).
- **Por qué es imprescindible**: alimenta el buffer que consume el overlay.

### `ReplayEventsStore.get_events(event_type=None, limit=20)`
- Filtra por `event.event_type == event_type` si se pasa; toma los primeros
  `limit` (más recientes) y los serializa a dict con `**e.data` aplanado.
- **Por qué es imprescindible**: es la API que usa el overlay server para
  responder a los clientes web.

## Constantes / config relevante
- `max_events` por defecto: `100`.
- `limit` por defecto en `get_events`: `20`.

## Notas para la reescritura
- Solo stdlib + `loguru`. Sin dependencias de frameworks.
- En otros lenguajes: un `VecDeque`/`collections.deque` con límite o un array
  circular; el campo `data` hace el evento extensible (struct + mapa).

## Advertencias / puntos de riesgo
- `insert(0, ...)` es O(n) en Python (lista); con 100 eventos es irrelevante,
  pero un `deque` sería más idiomático.
- `get_events` aplanaría `e.data` **sobrescribiendo** las claves primarias si
  `data` contuviera `event_id`, `timestamp`, `type`, `slot_id`, `driver_name` o
  `description` (por el `**e.data`).
- No hay persistencia: todo se pierde al reiniciar.

→ Volver al [índice](README.md)