# Controlador de replay automático (`services/auto_replay_controller.py`)

## Propósito
Ejecuta secuencias de replay automáticas para incidentes usando el **WebSocket**
de LMU (en vez de REST). Ante un incidente, enfoca el coche A, cambia a cámara de
TV, salta a 5 segundos antes, reproduce 10 s y pausa.

## Rol en el sistema
- Lo consumen quienes detectan incidentes y quieren el flujo vía WebSocket; recibe
  un `IncidentMessage` (`car_a`, `car_b`, `replay_time_ms`).
- Consume `LmuWebSocketClient` para enviar los comandos
  (`{"mType": ..., "msg": {...}}`).
- Se ejecuta bajo demanda como corutina **async** (`trigger_auto_replay_async`),
  dentro del event loop de la aplicación.
- Dependencias: `asyncio`, `json` (a través del envío del cliente), `dataclasses`,
  `loguru`, `LmuWebSocketClient`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `IncidentMessage` (dataclass) | Mensaje de incidente: `car_a`, `car_b`, `replay_time_ms`. |
| `AutoReplayController` | Orquesta la secuencia de replay vía WebSocket. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `AutoReplayController.__init__(ws_client)` | Guarda el cliente WS e `_is_replaying=False`. | `LmuWebSocketClient` | — |
| `is_replaying` (property) | Estado de secuencia en curso. | — | `bool` |
| `trigger_auto_replay_async(incident)` (async) | Ejecuta la secuencia completa. | `IncidentMessage` | `bool` |
| `_send_camera_focus_async(car_id)` (async) | Comando `mType="cam"`, `msg.command="focus"`, `msg.car`. | `int` | — |
| `_send_camera_group_async(group)` (async) | Comando `mType="cam"`, `msg.command="setGroup"`, `msg.group`. | `str` | — |
| `_send_replay_jump_async(time_ms)` (async) | Comando `mType="replay"`, `msg.command="jump"`, `msg.time`. | `int` | — |
| `_send_replay_play_async()` (async) | Comando `mType="replay"`, `msg.command="play"`. | — | — |
| `_send_replay_pause_async()` (async) | Comando `mType="replay"`, `msg.command="pause"`. | — | — |

## Funciones esenciales (explicación detallada)

### `trigger_auto_replay_async(incident)` — secuencia principal
- **Qué hace**: controlador de flujo complete, con protección de reentrada.
- **Algoritmo/pasos**:
  1. Si `_is_replaying` → warning "Already replaying, ignoring" → `False`.
  2. Si `not incident` → warning "Null incident" → `False`.
  3. `_is_replaying = True`.
  4. `logger.info` con CarA, CarB, tiempo.
  5. **a)** `start_ms = max(incident.replay_time_ms - 5000, 0)` (5 s antes, nunca negativo).
  6. **b)** `_send_camera_focus_async(incident.car_a)` → `await asyncio.sleep(0.5)`.
  7. **c)** `_send_camera_group_async("TV")` → `await asyncio.sleep(0.5)`.
  8. **d)** `_send_replay_jump_async(start_ms)` → `await asyncio.sleep(0.5)`.
  9. **e)** `_send_replay_play_async()`.
  10. **f)** `await asyncio.sleep(10)` (10 s de reproducción).
  11. **g)** `_send_replay_pause_async()`.
  12. Devuelve `True`.
  13. Excepción → log error → `False`. `finally`: `_is_replaying = False`.
- **Por qué es imprescindible**: es la única implementación de replay vía WS.
- **Efectos secundarios**: envía 5 comandos WS, espera ~11,5 s en total
  (asíncrono, no bloquea el event loop pero sí retrasa la secuencia).

### Métodos `_send_*_async()` — protocolo WS
- **Qué hace**: construyen el mensaje canal por canal.
- **Algoritmo/pasos**: cada uno crea un `dict` con `mType` y `msg`, y llama a
  `self._ws_client.send(command)`. Nótese que `send()` en `LmuWebSocketClient`
  **entrega `websocket.send(json.dumps(message))`** (serializa el dict).
  - `focus`: `{"mType": "cam", "msg": {"command": "focus", "car": car_id}}`.
  - `setGroup`: `{"mType": "cam", "msg": {"command": "setGroup", "group": group}}`.
  - `jump`: `{"mType": "replay", "msg": {"command": "jump", "time": time_ms}}`.
  - `play`: `{"mType": "replay", "msg": {"command": "play"}}`.
  - `pause`: `{"mType": "replay", "msg": {"command": "pause"}}`.
- **Por qué es imprescindible**: la secuencia depende del protocolo exacto del
  servidor (mismos nombres de comando).
- **Efectos secundarios**: envío por red si `is_connected`.

## Constantes / config relevante
- `start_ms` se calcula como `replay_time_ms - 5000` (margen de 5 s) con `max(..., 0)`.
- `await asyncio.sleep(0.5)` entre comandos; `await asyncio.sleep(10)` de reproducción.
- Canal de cámara usado: `"TV"`.
- Reentrada: `_is_replaying`.

## Notas para la reescritura
- Es 100% async (independiente de hilos). La reescritura debe tener un event loop o
  un modelo de async (C# `async/await`, Rust `tokio`, JS `Promise`).
- El protocolo WS está fijado por LMU: `mType` (`cam`/`replay`) y `msg` con
  `command` (`focus`, `setGroup`, `jump`, `play`, `pause`). Conservar exacto.
- `car_b` se recibe en `IncidentMessage` pero NO se usa en la secuencia (queda
  para futura lógica de cámara entre los dos coches).
- A diferencia de `IncidentReplayController` (REST, síncrono), este es asíncrono y
  no pausa autopilotos.

## Advertencias / puntos de riesgo
- Si el cliente WS no está conectado, `send()` no envía nada (condición
  `is_connected`); la secuencia "tendría éxito" (`True`) sin haber hecho nada.
- La secuencia NO retorna al modo live: pausa el replay al final (no reinicia
  reproducción en vivo). Verificar que es el comportamiento deseado frente al
  controlador REST (que sí regresa a live).
- `car_b` (segundo coche implicado) se ignora en la ejecución.
- No hay reintento por comandos fallidos (no comprueba acuse ni respuesta).

→ Volver al [índice](README.md)