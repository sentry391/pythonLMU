# Rastreador de historial de pilotos (`services/driver_history_tracker.py`)

## Propósito
Calcula y adjunta datos históricos por piloto sobre el terreno: el cambio de
posición respecto a la de salida, las vueltas de *stint* (vueltas desde el último
pit-stop) y el registro del último pit-lap. Es una capa de estado persistente por
`slot_id`.

## Rol en el sistema
- Lo consume quien quiera campos derivados: `DriverStanding.position_change`,
  `DriverStanding.stint_laps`.
- Se llama con `update_standings(standings)` desde el bucle que refresca la
  clasificación (se prevé desde `main.py`/autopilotos; `ServiceInitializer` lo
  crea y lo ofrece en el dict pero no lo cablea dentro de los servicios).
- Se ejecuta bajo demanda (funcióón síncrona sin hilo propio).
- Dependencias: `loguru`, modelo `DriverStanding`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `DriverHistoryTracker` | Mantiene `_driver_histories: Dict[int, DriverHistory]` y actualiza standings. |
| `DriverHistory` | Datos por piloto: `slot_id`, `start_position`, `last_pit_lap`, `was_in_pits`. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `DriverHistoryTracker.__init__()` | Inicializa el dict `_driver_histories`. | — | — |
| `DriverHistoryTracker.update_standings(standings)` | Actualiza cada standing con posición de salida, stint_laps y detección de entrada a pits. | `List[DriverStanding]` | — |
| `DriverHistoryTracker.reset()` | Vacía todo el historial y loguea. | — | — |
| `DriverHistory.__init__(slot_id, start_position, last_pit_lap)` | Estado por piloto (`was_in_pits=False`). | `int, int, int` | — |

## Funciones esenciales (explicación detallada)

### `update_standings(standings)`
- **Qué hace**: actualiza DATOS EFÍMEROS directamente sobre cada `DriverStanding`.
- **Algoritmo/pasos** (por cada `driver` de la lista):
  1. Si `driver.slot_id` no está en `_driver_histories`, crea
     `DriverHistory(slot_id, start_position=driver.position, last_pit_lap=0)`.
     (Se guarda la posición actual como posición inicial del historial.)
  2. **Cambio de posición**: `driver.position_change = history.start_position - driver.position`
     (positivo = ha ganado posiciones).
  3. **Entrada a pits**: `currently_in_pits = driver.pitting`; si entró a pits y
     antes NO estaba (`currently_in_pits and not history.was_in_pits`) →
     `history.last_pit_lap = driver.laps_completed`. Después
     `history.was_in_pits = currently_in_pits`.
  4. **Stint**: `driver.stint_laps = driver.laps_completed - history.last_pit_lap`.
- **Por qué es imprescindible**: sin él, `position_change` y `stint_laps` no se
  rellenan nunca en los standings.
- **Efectos secundarios**: muta los `DriverStanding` que recibe (no devuelve
  copias) y el estado interno del tracker.

### `reset()`
- **Qué hace**: `self._driver_histories.clear()` y log info.
- **Por qué es imprescindible**: permite reiniciar el seguimiento al cambiar de
  sesión/carrera (los `start_position` quedarían obsoletos).

## Constantes / config relevante
- Sin constantes; umbrales implícitos: `last_pit_lap=0` inicial; detección de pits
  por el campo booleano `pitting` del modelo.

## Notas para la reescritura
- Estado es un `dict` claveado por `slot_id`; en otros lenguajes: `HashMap`/`Dictionary`.
- Semántica: `start_position` se fija en el PRIMER standing visto; si un piloto
  entra a la carrera más tarde, su `position_change` se mide desde su entrada.
- El cálculo es O(n) por llamada; sin hilo propio, se invoca desde el bucle de
  clasificación.

## Advertencias / puntos de riesgo
- Si un piloto se retira y vuelve, `_driver_histories` conserva el registro antiguo
  (no se elimina al desaparecer de la lista); hará falta `reset()` manual.
- `position_change` compara contra la posición guardada al PRIMER sighting, no
  contra una parrilla oficial.
- `stint_laps` se calcula con `laps_completed - last_pit_lap`; si `last_pit_lap`
  es mayor que `laps_completed` (cruce por datos), el resultado sería negativo.
- `ServiceInitializer` crea el tracker pero no lo inyecta a `DriverAutopilot`;
  el cableado efectivo lo hace quien llame a `update_standings`.

→ Volver al [índice](README.md)