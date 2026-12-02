# AutoReplayManager (`replays/auto_replay_manager.py`)

## Propósito
Dispara automáticamente el replay del último incidente cuando el "accident auto
focus" está activado. Encadena incidentes en cola FIFO (máx. 5) y los reproduce
en secuencia, respetando cooldown, retardo y duración configurables. Está
diseñado para no bloquear la UI (desbloquea con locks y usa QTimer/threading
según haya o no interfaz).

## Rol en el sistema
- Lo consume `IncidentHandler._process_incident_queue()` (le pasa incidentes vía
  `on_incident_detected`) y `main_window` (métodos públicos de configuración).
- Consume un `replay_callback` (normalmente el `ReplayHandler._replay_incident`
  o el `IncidentReplayController`) que se ejecuta al reproducir.
- Se ejecuta en el hilo principal con sincronización vía `threading.Lock`
  (llamable desde el hilo de telemetría vía incident_handler).
- Depende de: stdlib (`time`, `threading`, `queue`), PyQt6 (`QTimer`), `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `AutoReplayManager` | Cola FIFO + cooldown + programación del callback de replay. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `AutoReplayManager.__init__(main_window=None)` | Estado inicial y cola (`queue.Queue(maxsize=5)`). | | — |
| `AutoReplayManager.is_enabled` (property) | ¿Auto-replay habilitado? | | `bool` |
| `AutoReplayManager.is_active` (property) | `_enabled and _accident_focus_enabled`. | | `bool` |
| `AutoReplayManager.is_replay_in_progress` (property) | ¿Replay en curso? | | `bool` |
| `AutoReplayManager.enable()` | `_enabled = True`. | | `None` |
| `AutoReplayManager.disable()` | `_enabled = False` y `_cancel_pending()`. | | `None` |
| `AutoReplayManager.set_accident_focus_enabled(enabled)` | Activa/desactiva el accident auto focus; al desactivar cancela pendientes. | `enabled: bool` | `None` |
| `AutoReplayManager.set_replay_duration(duration)` | Clampa duración a [5, 30] s. | `duration: int` | `None` |
| `AutoReplayManager.set_cooldown(cooldown)` | Clampa cooldown a [5, 60] s. | `cooldown: int` | `None` |
| `AutoReplayManager.set_delay(delay)` | Clampa retardo a [1, 10] s. | `delay: int` | `None` |
| `AutoReplayManager.set_replay_callback(callback)` | Fija el callback que reproduce. | `callback: Callable` | `None` |
| `AutoReplayManager.on_incident_detected(incident)` | Encola incidente si está activo; si no hay replay en curso procesa la cola. | `incident: Any` | `None` |
| `AutoReplayManager._process_queue()` | Comprueba activo/cooldown fuera del lock; toma incidente; programa ejecución. | | `None` |
| `AutoReplayManager._execute_queued_replay(incident)` | Marca en progreso, llama callback, desmarca y procesa el siguiente. | `incident: Any` | `None` |
| `AutoReplayManager._execute_replay(incident)` | *Legacy*: redirige a `_execute_queued_replay`. | `incident: Any` | `None` |
| `AutoReplayManager._cancel_pending()` | Detiene QTimer, limpia cola. | | `None` |
| `AutoReplayManager.force_trigger(incident)` | Dispara el callback inmediatamente (salta cooldown). | `incident: Any` | `None` |
| `AutoReplayManager.get_status()` | Dict de estado (`enabled`, `accident_focus`, `active`, `cooldown_remaining`, `queue_size`, `replay_in_progress`, `replay_duration`, `delay`). | | `dict` |
| `AutoReplayManager.stop()` | `_enabled = False` y `_cancel_pending()`. | | `None` |

## Funciones esenciales (explicación detallada)

### `AutoReplayManager.on_incident_detected(incident)`
- **Qué hace**: recibe un incidente y, si el auto-replay está activo, lo encola.
- **Algoritmo/pasos**:
  1. Si `not self.is_active` → return (no encola).
  2. `self._incident_queue.put_nowait(incident)` (maxsize 5); si `queue.Full` →
     `logger.warning` y descarta.
  3. Si no hay replay en curso → `self._process_queue()`.

### `AutoReplayManager._process_queue()`
- **Qué hace**: decide y programa el siguiente replay.
- **Algoritmo/pasos**:
  1. Comprobaciones **síncronas sin lock** (evita deadlock): si no `is_active` →
     return; si `_replay_in_progress` → return.
  2. **Cooldown**: `now = time.time()`; `cooldown_remaining = self._cooldown - (now - self._last_replay_time)`.
     - Si quedan segundos → reintenta: `QTimer.singleShot(1000, _process_queue)`
       si hay `_main`, si no `threading.Timer(1.0, _process_queue)` daemon. Return.
  3. Con `self._lock`: re-verifica `is_active` y `_replay_in_progress`; toma el
     incidente con `get_nowait()` (si `queue.Empty` → return).
  4. **Fuera del lock** programa la ejecución:
     - Con UI: `self._qtimer = QTimer(_main)` single-shot con
       `delay_ms = int(self._delay_before_replay * 1000)` (def. 1 s) → `_execute_queued_replay(incident)`.
     - Sin UI (headless): `threading.Timer(self._delay_before_replay, _execute_queued_replay, args=[incident])` daemon.
- **Por qué es imprescindible**: sincroniza la cola con el cooldown sin bloquear
  la UI.

### `AutoReplayManager._execute_queued_replay(incident)`
- **Algoritmo/pasos**:
  1. Con `self._lock`: si no `is_active` → return; `_replay_in_progress = True`;
     **actualiza `_last_replay_time = time.time()` ANTES del callback** (evita
     cooldown atascado si el callback falla).
  2. Fuera del lock: si hay callback, lo llama (`self._replay_callback(incident)`);
     errores → `logger.error`.
  3. Con `self._lock`: `_replay_in_progress = False`.
  4. `self._process_queue()` (siguiente incidente).

### `AutoReplayManager.force_trigger(incident)`
- Llama `self._replay_callback(incident)` y marca `_last_replay_time = time.time()`.

### `AutoReplayManager._cancel_pending()`
- Detiene `_qtimer` (`stop()` y a `None`); drena la cola con `get_nowait()`
  (ignora `queue.Empty`).

## Constantes / config relevante
- Valores por defecto en `__init__`: `_replay_duration = 10`, `_cooldown = 12`,
  `_delay_before_replay = 1`.
- Clamps: duración `[5, 30]`, cooldown `[5, 60]`, delay `[1, 10]`.
- `queue.Queue(maxsize=5)`.
- Reintento de cooldown: `QTimer.singleShot(1000, ...)` o `threading.Timer(1.0, ...)`.

## Notas para la reescritura
- PyQt6 QTimer + `threading.Timer` + `threading.Lock`: en otros lenguajes usar un
  timer del event-loop del framework y semáforos/colas del runtime.
- Patrón "double-check" con lock + check fuera del lock para evitar deadlocks con
  la UI.
- `get_status()` expone la información al overlay/UI.

## Advertencias / puntos de riesgo
- `_last_replay_time` se actualiza **incluso si el callback lanza excepción**
  (diseño deliberado para no atascar el cooldown), así que un callback fallido
  "consume" el slot de cooldown.
- La cola usa `maxsize=5` y descarta silenciosamente los nuevos incidentes si
  está llena.
- `_qtimer.deleteLater()` se llama al reprogramar, pero el timer viejo podría
  dispararse antes de ser eliminado si el timing coincide.
- `set_replay_duration`/`set_cooldown`/`set_delay` no afectan a replays ya
  programados.
- El lock se mantiene solo en operaciones cortas; el callback se ejecuta fuera
  del lock (permite que llegue otro incidente durante la reproducción).

→ Volver al [índice](README.md)