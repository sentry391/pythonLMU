# ReplayManager (`incidents/replay_manager.py`)

## Propósito
Máquina de estados que gobierna los **replays automáticos de incidentes**: 
`IDLE -> ENTERING_REPLAY -> SEEKING -> FOCUSING -> FOCUSING_CAMERA -> PLAYING ->
RETURNING_TO_LIVE -> COOLDOWN -> IDLE`. El control real del juego
(toggleReplayMode / setReplayTime / focusDriver / isReplayActive) se delega en un
"replay controller" inyectado (`ReplayController`), lo que lo hace testeable sin
juego vivo. Es un *port* de `broadcast/ReplayManager.h/cpp`.

## Rol en el sistema
- Lo consume quien llama a `tick(delta_time, state)` cada frame (p. ej. el
  framework de servicios) y quien encola incidentes con `queue_incident()`.
- El `ReplayController` real que se inyecta en la app es
  `services/incident_replay_controller` o un adaptador al `LmuClient` REST
  (`POST /rest/replay/toggleactive`, `PUT /rest/watch/replaytime/{time}`,
  `PUT /rest/watch/focus/{slot_id}`).
- Se ejecuta por tick (bucle), sin hilo propio.
- Depende de: `models` (`GameState`, `ReplayConfig`, `ReplayState`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ReplayIncidentEvent` | Evento a reproducir: driver_id, game_time, camera_id (def. 4), driver_name, priority, apply_lead_in. |
| `ReplayController` | Interfaz hacia el control real del juego (implementaciones concretas devuelven `False` por defecto). |
| `ReplayManager` | Máquina de estados del replay automático con cola ordenada por prioridad. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ReplayController.toggle_replay_mode()` | Activa/desactiva modo replay. | | `bool` |
| `ReplayController.is_replay_active()` | ¿Está activo el modo replay? | | `bool` |
| `ReplayController.set_replay_time(target_time)` | Busca en el tiempo del replay. | `target_time: float` | `bool` |
| `ReplayController.focus_driver(driver_id)` | Enfoca a un piloto. | `driver_id: int` | `bool` |
| `ReplayController.apply_camera(camera_id, driver_id)` | Aplica una cámara. | `camera_id: int, driver_id: int` | `bool` |
| `ReplayManager.__init__()` | Inicializa estado internal y cola. | | — |
| `ReplayManager.set_controller(controller)` | Inyecta el controlador del juego. | `controller: ReplayController` | `None` |
| `ReplayManager.set_config(cfg)` | Fija la configuración. | `cfg: ReplayConfig` | `None` |
| `ReplayManager.get_config()` | Devuelve la configuración. | | `ReplayConfig` |
| `ReplayManager.set_state_callback(cb)` | Callback de transición de estado `(old, new)`. | `cb: Callable[[ReplayState, ReplayState], None]` | `None` |
| `ReplayManager.is_replay_active()` | `True` si el estado no es IDLE ni COOLDOWN. | | `bool` |
| `ReplayManager.is_playing_replay()` | `True` si estado == PLAYING. | | `bool` |
| `ReplayManager.get_state()` | Estado actual. | | `ReplayState` |
| `ReplayManager.get_timer()` | Temporizador del estado actual. | | `float` |
| `ReplayManager.get_cooldown_remaining()` | Tiempo de cooldown restante. | | `float` |
| `ReplayManager.get_cooldown_seconds()` | Duración de cooldown configurada. | | `float` |
| `ReplayManager.has_last_manual_replay()` | ¿Existe un replay manual previo? | | `bool` |
| `ReplayManager.get_current_event()` | Evento actual o `None` en IDLE/COOLDOWN. | | `Optional[ReplayIncidentEvent]` |
| `ReplayManager.get_queue()` | Copia de la cola de la cola. | | `List[ReplayIncidentEvent]` |
| `ReplayManager.set_enabled(enabled)` | Activa/desactiva el auto-replay (`config.enabled`). | `enabled: bool` | `None` |
| `ReplayManager.is_enabled()` | ¿Activado? | | `bool` |
| `ReplayManager.get_state_name()` | Nombre legible del estado. | | `str` |
| `ReplayManager.queue_incident(event)` | Encola un incidente ordenado por prioridad. | `event: ReplayIncidentEvent` | `None` |
| `ReplayManager.clear_queue()` | Vacía la cola. | | `None` |
| `ReplayManager.trigger_manual_replay(seconds_back, driver_id=-1, camera_id=4)` | Replay manual hacia atrás desde el tiempo actual. | | `None` |
| `ReplayManager.trigger_incident_replay(driver_id, game_time, camera_id=4)` | Replay directo de un incidente dado. | | `None` |
| `ReplayManager.repeat_last_manual_replay()` | Repite el último replay manual. | | `None` |
| `ReplayManager.abort_replay()` | Aborta el replay actual y entra en COOLDOWN. | | `None` |
| `ReplayManager.tick(delta_time, state)` | Motor por frame de la máquina de estados. | `delta_time: float, state: GameState` | `None` |
| `ReplayManager._set_state(new_state)` | Transición de estado: resetea `_timer`, dispara callback. | `new_state: ReplayState` | `None` |
| `ReplayManager._begin_replay(event)` | Prepara y arranca un replay → ENTERING_REPLAY. | `event: ReplayIncidentEvent` | `None` |
| `ReplayManager._try_toggle_replay()` | Intenta activar modo replay (con reintentos `MAX_REPLAY_RETRIES`). | | `None` |
| `ReplayManager._abort_startup()` | Timeout de arranque → vuelve a live. | | `None` |
| `ReplayManager._return_to_live()` | → estado RETURNING_TO_LIVE. | | `None` |
| `ReplayManager._process_queue()` | Toma el primer evento de la cola y arranca su replay. | | `None` |

## Funciones esenciales (explicación detallada)

### `ReplayManager.tick(delta_time, state)`
- **Qué hace**: avanza la máquina según el estado.
- **Algoritmo/pasos**:
  1. Actualiza `_current_game_time = state.game_time` si > 0.
  2. Si `not config.enabled`: si no está en IDLE llama a `abort_replay()`; return.
  3. **IDLE**: decrementa `_cooldown_timer`; si llega a 0 y hay cola → `_process_queue()`.
  4. **COOLDOWN**: `_cooldown_timer -= delta_time`; si ≤ 0 → `_set_state(IDLE)`.
  5. **ENTERING_REPLAY**: acumula `_timer` y `_startup_timer`; si `_startup_timer > STARTUP_TIMEOUT (12)` → `_abort_startup()`. Si `_timer >= config.delay_seconds (def. 1.0)` → `_try_toggle_replay()`.
  6. **SEEKING**: acumula timers; timeout→abort. Si `_timer >= SEEK_DELAY (0.1)`:
     `manual = not event.apply_lead_in`; `lead_in = 0.0 si manual sino config.offset_seconds (def. 5.0)`;
     `target_time = max(0, event.game_time - lead_in)`;
     `earliest = max(0, current_game_time - config.max_replay_depth (3600))`;
     `target_time = clamp(target_time, earliest, current_game_time)`.
     Llama `controller.set_replay_time(target_time)`; en éxito → FOCUSING; si
     falla → loguea y `_return_to_live()`.
  7. **FOCUSING**: timeout→abort. Si `_timer >= FOCUS_DELAY (0.1)`: si hay
     `driver_id >= 0` llama `focus_driver(driver_id)` → FOCUSING_CAMERA.
  8. **FOCUSING_CAMERA**: timeout→abort. Si `_timer >= CAMERA_SWITCH_DELAY (0.15)`:
     `apply_camera(camera_id, driver_id)`, resetea `_focus_refresh_timer` → PLAYING.
  9. **PLAYING**: acumula `_timer`; refrescos periódicos:
     - `_focus_refresh_timer` cada `FOCUS_REFRESH_INTERVAL (1.0)` → `focus_driver`.
     - `_camera_refresh_timer` cada `CAMERA_REFRESH_INTERVAL (2.0)` → `apply_camera`.
     - `_replay_verify_timer` cada `REPLAY_VERIFY_INTERVAL (2.0)`: si
       `controller.is_replay_active()` es falso → `_return_to_live()` y return.
     - Si `_timer >= config.duration_seconds (def. 10.0)` → `_return_to_live()`.
  10. **RETURNING_TO_LIVE**: si `_timer >= RETURN_TO_LIVE_DELAY (0.5)`:
      - sin controller → cooldown y COOLDOWN.
      - `not controller.is_replay_active()` → cooldown y COOLDOWN (ya está en live).
      - `controller.toggle_replay_mode()` con éxito → cooldown y COOLDOWN.
      - si falla → `_return_to_live_retry_count += 1`; reintenta hasta
        `MAX_RETURN_RETRIES (3)` (reseteando `_timer`) y si se agotan fuerza
        cooldown + COOLDOWN.

### `ReplayManager.queue_incident(event)`
- **Qué hace**: encola un incidente para replay automático.
- **Algoritmo/pasos**:
  1. Deduplica: si ya está en cola o es el evento actual con el mismo `driver_id`
     y `abs(game_time diff) < 0.5` → no hacer nada.
  2. Inserta en orden de prioridad descendente (mayor primero).
  3. Recorta a `config.max_queue_size (def. 5)` (descarta el de menor prioridad).

### `ReplayManager.tick` retries / `_try_toggle_replay()`
- Si el controller existe y `is_replay_active()` → directamente SEEKING.
- Si `toggle_replay_mode()` devuelve True y `is_replay_active()` → SEEKING.
- Si no, reintenta hasta `MAX_REPLAY_RETRIES (3)` (reseteando `_timer`) y luego
  aborta hacia live.

### `ReplayManager.trigger_manual_replay(seconds_back, driver_id=-1, camera_id=4)`
- Si no está en IDLE aborta; construye evento con
  `game_time = max(0, current_game_time - seconds_back)`, `apply_lead_in = False`
  (sin adelanto) y llama `_begin_replay(event)`. Guarda `_last_manual_event`.

### `ReplayManager.Abort / cooldown`
- `abort_replay()`: si estaba en PLAYING/FOCUSING/FOCUSING_CAMERA/SEEKING y el
  controller está activo, llama `toggle_replay_mode()`; limpia evento, resetea
  reintentos y fija `_cooldown_timer = config.cooldown_seconds (def. 12)` →
  COOLDOWN.

- **Por qué es imprescindible**: es el cerebro que orquesta cuándo y cómo se
  reproduce un incidente automáticamente, con reintentos y verificación de que el
  juego está realmente en replay.
- **Efectos secundarios**: cambia el estado interno y notifica al
  `_state_callback`; hace llamadas REST/websocket (según el controller) en cada
  fase.

## Constantes / config relevante
- Módulo: `STARTUP_TIMEOUT = 12.0`, `SEEK_DELAY = 0.1`, `FOCUS_DELAY = 0.1`,
  `CAMERA_SWITCH_DELAY = 0.15`, `RETURN_TO_LIVE_DELAY = 0.5`,
  `FOCUS_REFRESH_INTERVAL = 1.0`, `CAMERA_REFRESH_INTERVAL = 2.0`,
  `REPLAY_VERIFY_INTERVAL = 2.0`, `MAX_REPLAY_RETRIES = 3`, `MAX_RETURN_RETRIES = 3`.
- `ReplayConfig` (de `models.py`): `enabled=True`, `auto_replay_enabled=True`,
  `cooldown_seconds=12.0`, `delay_seconds=1.0`, `duration_seconds=10.0`,
  `offset_seconds=5.0`, `max_queue_size=5`, `max_replay_depth=3600.0`.
- `ReplayIncidentEvent.camera_id` por defecto `4` (cámara de circuito).
- Dedup de cola: ventana temporal `0.5` s.

## Notas para la reescritura
- Solo stdlib (`logging`, `collections.deque`, `dataclasses`, `typing`) y
  `models`.
- El patrón controlador-inyectado permite en otros lenguajes usar interfaces
  (C#/Java) o traits (Rust) para desacoplar la máquina de estados de REST.
- Es una máquina de estados finita con temporizadores por estado: ideal para un
  `enum` + tabla de transiciones.

## Advertencias / puntos de riesgo
- `get_queue()` devuelve `list(self._queue)` (copia), pero los eventos son
  referencias al mismo objeto.
- `trigger_manual_replay`/`trigger_incident_replay` llaman a `_begin_replay`
  directamente (sin cola) y abortan el estado actual.
- En `RETURNING_TO_LIVE`, si el controller desaparece (None) pasa directamente a
  COOLDOWN sin intentar volver a live.
- `_timer` se resetea en `_set_state`; `_startup_timer` solo se resetea al entrar
  en PLAYING/RETURNING_TO_LIVE/COOLDOWN/IDLE.
- Si `config.max_replay_depth` fuese menor que el lead_in, `target_time` quedaría
  pegado a `earliest`.

→ Volver al [índice](README.md)