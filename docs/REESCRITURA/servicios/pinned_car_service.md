# Servicio de coche fijado (`services/pinned_car_service.py`)

## Propósito
Gestiona el concepto de "coche anclado" (pinned car): un coche que debe mantenerse
siempre en el foco de la cámara. Mantiene el estado del coche anclado (slot,
nombre y dorsal) y notifica a la UI cuando se ancla/desancla.

## Rol en el sistema
- Lo consume la UI (botones de pin/unpin) y los autopilotos
  (`DriverAutopilot`/`CameraAutopilot` reciben `PinnedCarService` como dependencia).
- No consume nada externo; es una clase de estado simple con callbacks.
- Se ejecuta bajo demanda (las llamadas se disparan desde el hilo de la UI).
- Dependencias: `loguru`; `typing` para las anotaciones.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `PinnedCarService` | Estado (slot/name/dorsal) + eventos `car_pinned` / `car_unpinned`. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `PinnedCarService.__init__()` | Inicializa `_pinned_car_id=None`, `_pinned_driver_name=""`, `_pinned_dorsal=""` y las listas de callbacks. | — | — |
| `pinned_car_id` (property) | Slot anclado actual o `None`. | — | `Optional[int]` |
| `pinned_driver_name` (property) | Nombre del piloto anclado. | — | `str` |
| `pinned_dorsal` (property) | Dorsal del coche anclado. | — | `str` |
| `is_pinned` (property) | `True` si hay un coche anclado (`_pinned_car_id is not None`). | — | `bool` |
| `on_car_pinned(callback)` | Registra callback de anclaje: recibe `(slot_id, driver_name, dorsal)`. | `Callable[[int, str, str], None]` | — |
| `on_car_unpinned(callback)` | Registra callback de desanclaje: sin argumentos. | `Callable[[], None]` | — |
| `pin(slot_id, driver_name, dorsal)` | Ancla el coche y notifica. | `int, str, str` | `bool` (`False` si ya estaba anclado el mismo slot) |
| `unpin()` | Desancla y notifica. | — | `bool` (`False` si no había nada anclado) |
| `toggle_pin(slot_id, driver_name, dorsal)` | Alterna anclado/desanclado. | `int, str, str` | `bool` (`True` = quedó anclado; `False` = quedó desanclado) |
| `get_pinned_info()` | Devuelve la tupla actual. | — | `Optional[Tuple[int, str, str]]` (`None` si `_pinned_car_id` es falsy) |

## Funciones esenciales (explicación detallada)

### `pin(slot_id, driver_name, dorsal)`
- **Qué hace**: fija el coche anclado.
- **Algoritmo/pasos**:
  1. Si `slot_id == self._pinned_car_id` → **`False`** (ya anclado, no re-notifica).
  2. Guardo los tres valores, log info con `#{slot_id} ({dorsal}) - {driver_name}`.
  3. Invoca cada callback de `_car_pinned_callbacks` con `(slot_id, driver_name, dorsal)`
     dentro de try/except (error → log).
  4. Devuelve `True`.
- **Por qué es imprescindible**: es la única vía para fijar el "always-focus".
- **Efectos secundarios**: dispara `on_car_pinned`.

### `unpin()`
- **Qué hace**: libera el coche anclado.
- **Algoritmo/pasos**:
  1. Si `_pinned_car_id is None` → `False`.
  2. Guarda `old_id`, limpia los tres campos, log info, invoca los callbacks
     `_car_unpinned_callbacks` (sin args) con try/except y devuelve `True`.
- **Efectos secundarios**: dispara `on_car_unpinned`.

### `toggle_pin(...)`
- **Qué hace**: decidor de anclar/desanclar.
- **Algoritmo/pasos**: si `_pinned_car_id == slot_id` → `unpin()` y devuelve `False`;
  si no → `pin(...)` y devuelve `True`.

## Constantes / config relevante
- Sin constantes de configuración.

## Notas para la reescritura
- Clase trivial de estado + eventos (patrón observable mínimo).
- En otros lenguajes: equivalente a un `StateManager<T>` con eventos
  (C# `event`, Go `chan`/callbacks, TS listeners).
- `get_pinned_info()` usa `if self._pinned_car_id:` — es decir, devuelve `None`
  si el id es `0` (falsy). Mantener esa semántica.

## Advertencias / puntos de riesgo
- `pin()` ignora el anclaje repetido del mismo slot (`False`), pero no comprueba si
  el slot existe realmente; la UI debe validar.
- Sin thread safety: si varios hilos llaman `pin`/`unpin` a la vez, hay condición
  de carrera en las listas y el estado (en la práctica la UI es single-thread).
- Los callbacks se ejecutan sincrónicamente en el hilo del emisor.

→ Volver al [índice](README.md)