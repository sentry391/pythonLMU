# EventBus (`core/event_bus.py`)

## Propósito
Sistema centralizado de eventos (patrón pub/sub singleton) que permite que los
componentes de broadcasting se comuniquen sin dependencias directas entre ellos.
Define el catálogo completo de eventos del sistema (`EventType`), el objeto evento
(`Event`) y el bus singleton (`EventBus`), además de funciones de conveniencia.

## Rol en el sistema
- **Qué lo consume**: prácticamente todos los módulos del sistema (autopilot,
  learning, incidentes, telemetría) para publicar y suscribirse a eventos.
- **Qué consume él**: nada de otros módulos; solo usa `threading`, `uuid`,
  `dataclasses`, `enum`, `datetime` y `logging`.
- **Cuándo se ejecuta**: bajo demanda; cada llamada a `publish`/`subscribe` opera
  de forma síncrona (los callbacks síncronos se ejecutan en el hilo llamante, los
  `async` se lanzan con `asyncio.create_task`).
- **Dependencias**: ninguna externa (solo stdlib de Python).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `EventType` | Enum con todos los tipos de eventos soportados (39 valores) |
| `Event` | Dataclass que representa un evento publicado (datos, origen, marca de tiempo, ID) |
| `EventBus` | Singleton: registra listeners, publica eventos, guarda historial y estadísticas |

## Inventario completo de funciones

### `EventType` (Enum)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `EventType.<NOMBRE>` | 39 valores de evento (ver lista en sección de eventos) | — | miembro del enum |

### `Event` (dataclass)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `Event.__post_init__` | Si `event_id` vacío, genera `"{tipo}_{uuid4().hex[:8]}"` | — | — |
| `Event.to_dict` | Convierte el evento a dict serializable | — | `Dict[str, Any]` |
| `Event.__repr__` | Representación de depuración | — | `str` |

### `EventBus` (singleton)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `EventBus.__new__` | Implementa singleton con doble comprobación bajo `threading.Lock` | — | instancia única |
| `EventBus.__init__` | Inicializa dicts de listeners, historial y locks (solo primera vez) | — | — |
| `EventBus.subscribe` | Suscribe un callback síncrono a un tipo de evento | `event_type: EventType, callback: Callable` | — |
| `EventBus.subscribe_once` | Suscribe un callback que se ejecuta una sola vez | `event_type: EventType, callback: Callable` | — |
| `EventBus.subscribe_async` | Suscribe un callback async (corrutina) | `event_type: EventType, callback: Callable` | — |
| `EventBus.unsubscribe` | Elimina un callback de un tipo de evento | `event_type: EventType, callback: Callable` | — |
| `EventBus.publish` | Publica un evento: crea `Event`, guarda historial, invoca listeners | `event_type, data=None, source=""` | — |
| `EventBus.publish_sync` | Publica y recoge los resultados de los listeners en una lista | `event_type, data=None, source=""` | `List[Any]` |
| `EventBus.clear` | Vacía todos los listeners y el historial | — | — |
| `EventBus.enable` | Activa el procesamiento de eventos | — | — |
| `EventBus.disable` | Desactiva el procesamiento (ignora publicaciones) | — | — |
| `EventBus.get_listener_count` | Nº de listeners de un tipo o total del sistema | `event_type: Optional[EventType] = None` | `int` |
| `EventBus.get_event_history` | Devuelve los últimos N eventos | `limit: int = 50` | `List[Event]` |
| `EventBus.has_listeners` | Comprueba si un tipo tiene listeners | `event_type: EventType` | `bool` |
| `EventBus.get_stats` | Estadísticas del bus en un dict | — | `Dict[str, Any]` |

### Funciones de módulo (conveniencia)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `subscribe` | Atajo a `EventBus().subscribe` | `event_type, callback` | — |
| `publish` | Atajo a `EventBus().publish` | `event_type, data=None, source=""` | — |
| `unsubscribe` | Atajo a `EventBus().unsubscribe` | `event_type, callback` | — |

## Funciones esenciales (explicación detallada)

### `EventBus.__new__` — patrón singleton
- **Qué hace**: garantiza que solo exista una instancia de `EventBus` en el proceso.
- **Algoritmo/pasos**: comprueba `cls._instance`; si es `None`, adquiere `cls._lock`
  (un `threading.Lock` de clase), vuelve a comprobar (doble-checked locking) y crea
  la instancia marcando `_initialized = False`.
- **Por qué es imprescindible**: todos los componentes deben compartir el mismo bus
  para comunicarse; una instancia por componente rompería el patrón.
- **Efectos secundarios**: ninguno más allá de crear la instancia.

### `EventBus.publish` — publicación de eventos
- **Qué hace**: crea un `Event`, lo añade al historial y ejecuta los listeners
  registrados para ese tipo.
- **Algoritmo/pasos**:
  1. Si `_enabled` es `False`, retorna sin hacer nada.
  2. Crea `Event(event_type, data, source)` (genera `event_id` si falta).
  3. Bajo `_listeners_lock`: añade al `_event_history`, y si supera `_max_history`
     (100) elimina el más antiguo (`pop(0)`).
  4. Invoca en orden los `_listeners[event_type]`; cada excepción se captura y se
     registra con `logger.error` sin propagarse.
  5. Ejecuta los `_once_listeners` (sobre una copia) y los elimina tras ejecutarlos.
  6. Copia los `_async_listeners` bajo el lock y los ejecuta FUERA del lock:
     si `asyncio.iscoroutinefunction(callback)` → `asyncio.create_task(callback(event))`,
     si no, se llama directamente.
- **Por qué es imprescindible**: es el punto único de distribución de eventos; sin él
  no hay comunicación entre módulos.
- **Efectos secundarios**: escribe en `_event_history`, ejecuta callbacks (posibles
  efectos en el negocio), lanza corrutinas al loop asyncio global.

### `EventBus.publish_sync` — publicación con resultados
- **Qué hace**: igual que `publish` pero recolecta el valor de retorno de cada
  listener síncrono.
- **Algoritmo/pasos**: si está deshabilitado retorna `[]`. Copia los listeners bajo
  lock, los invoca uno a uno acumulando resultados; ante excepción añade `None`.
  No usa historial ni listeners once/async.
- **Por qué es imprescindible**: permite a un componente obtener respuestas directas
  (p. ej. peticiones de decisión al learning engine).
- **Efectos secundarios**: ningún estado interno se modifica (no toca historial).

### `EventBus.subscribe` / `subscribe_once` / `subscribe_async` — registro
- **Qué hace**: registran callbacks en el dict correspondiente evitando duplicados.
- **Algoritmo/pasos**: bajo `_listeners_lock`, si `callback not in lista`, se añade.
- **Por qué es imprescindible**: sin suscripción no hay recepción de eventos.
- **Efectos secundarios**: solo escritura en el dict interno.

## Constantes / config relevante
| Constante | Valor | Significado |
|---|---|---|
| `EventBus._max_history` | `100` | Tope del historial de eventos retenidos en memoria |
| `EventBus._enabled` | `True` inicial | Si es `False`, `publish`/`publish_sync` no hacen nada |
| `Event._id` generado | `{value}_{uuid4().hex[:8]}` | Identificador único de evento |

### Nombres de eventos soportados (39)
| Grupo | Valores de `EventType` |
|---|---|
| Focus | `FOCUS_CHANGED`, `FOCUS_REQUESTED` |
| Incidentes | `INCIDENT_DETECTED`, `INCIDENT_CLEARED` |
| Carrera | `OVERTAKE`, `IMMINENT_OVERTAKE`, `BATTLE_STARTED`, `BATTLE_ENDED`, `PIT_STOP`, `LEADER_CHANGED` |
| Datos | `CARS_UPDATED`, `STANDINGS_UPDATED`, `SESSION_UPDATED` |
| Penalizaciones | `PENALTY_CHANGED`, `CUTS_CHANGED`, `FUEL_LOW`, `ACCIDENT_DETECTED` |
| Autopilot | `DRIVER_AUTOPILOT_STARTED`, `DRIVER_AUTOPILOT_STOPPED`, `CAMERA_AUTOPILOT_STARTED`, `CAMERA_AUTOPILOT_STOPPED` |
| Aprendizaje | `DECISION_RECORDED`, `MODEL_TRAINED`, `FEEDBACK_RECEIVED` |
| Sistema | `SYSTEM_STARTING`, `SYSTEM_STOPPING`, `ERROR_OCCURRED` |

Todos los valores string son snake_case (p. ej. `"focus_changed"`, `"overtake"`).

## Notas para la reescritura
- Solo Stdlib de Python en este módulo (`threading`, `enum`, `dataclasses`,
  `datetime`, `uuid`, `logging`, `typing`); se reescribe fácilmente en cualquier
  lenguaje con un mapa `event_type -> list[callback]` + un `ReentrantLock`.
- Los listeners async requieren tener un loop asyncio en ejecución; si no existe,
  `asyncio.create_task` lanzará error (se captura como excepción).
- El orden de invocación de listeners es el orden de registro (listas insertadas).
- El singleton usa doble comprobación con `threading.Lock` de clase (equivalente a
  `synchronized` en Java o a un `Once`/`std::once_flag` en C++).
- En un lenguaje con hilos, `_listeners_lock` debe ser reentrante (RLock) porque
  `get_listener_count`/`get_stats` se llaman desde `publish` bajo el mismo lock.

## Advertencias / puntos de riesgo
- `_once_listeners` se elimina tras la ejecución: si un once-listener no está en la
  lista (ya fue eliminado), el `finally` lo comprueba antes de borrar.
- Los callbacks son bloqueantes: un listener lento retrasa a todos los demás del
  mismo tipo (y a los autores de `publish` en el mismo hilo).
- El historial solo guarda las últimas 100 publicaciones; las antiguas se pierden
  (`pop(0)` es O(n), en un lenguaje distinto conviene una cola circular o deque).
- `get_event_history` no copia los objetos: los eventos devueltos son referencias
  mutables compartidas.

→ Volver al [índice](README.md)