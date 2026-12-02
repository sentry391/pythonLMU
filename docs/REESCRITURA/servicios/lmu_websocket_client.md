# Cliente WebSocket de LMU (`services/lmu_websocket_client.py`)

## Propósito
Cliente WebSocket (asíncrono) que recibe datos en tiempo real de LMU en el puerto
`6398`. Permite registrar callbacks por tipo de mensaje (`sessionInfo`,
`standings`) y un callback genérico para cualquier mensaje.

## Rol en el sistema
- Lo consume `AutoReplayController` (envía comandos de replay/cámara por el
  WebSocket) y cualquier componente que necesite datos push en tiempo real.
- Se ejecuta en el bucle de eventos `asyncio` de la aplicación (usa tareas
  asíncronas, incluidas tareas de fondo para reintento de conexión).
- Depende de: `websockets` (biblioteca), `asyncio`, `json`, `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `LmuWebSocketClient` | Gestiona conexión, reconexión, recepción de mensajes, despacho a callbacks y envío de comandos. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `LmuWebSocketClient.__init__(uri="ws://localhost:6398")` | Configura la URI, `_websocket=None`, `_running=False`, `_callbacks={}` y cola `asyncio.Queue`. | `uri` (str) | — |
| `is_connected` (property) | Indica si la conexión está abierta según versiones de `websockets` (v11 usa `close_code`, v10 `closed`, antiguas `open`). | — | `bool` |
| `connect()` (async) | Conecta al servidor con `ping_interval=30`, `ping_timeout=10`, `close_timeout=5`; activa `_running`. | — | `bool` |
| `disconnect()` (async) | Pone `_running=False`, cierra el socket y lo pone a `None`. | — | — |
| `on_message(callback)` | Registra callback genérico (recibe el mensaje JSON crudo como `str`). | `callback: Callable[[str], None]` | — |
| `on_session_info(callback)` | Registra callback para tipo `sessionInfo` (recibe `data['body']`). | `callback: Callable[[Dict], None]` | — |
| `on_standings(callback)` | Registra callback para tipo `standings` (recibe `data['body']`). | `callback: Callable[[list], None]` | — |
| `start_listening()` (async) | Conecta si no lo está y lanza el bucle de escucha; si no puede, lanza reintento en segundo plano. | — | — |
| `_background_connect()` (async) | Reintenta la conexión hasta 10 veces con espera de 2 s entre intentos. | — | — |
| `_listen_loop()` (async) | Bucle principal: recibe mensajes y los despacha; reconecta si se cierra la conexión; ante error genérico espera 1 s. | — | — |
| `_handle_message(message)` (async) | Desmonta JSON y despacha por tipo a los callbacks. | `message` (str) | — |
| `send(message)` (async) | Envía un dict como JSON si hay conexión. | `message: Dict[str, Any]` | — |
| `send_command(command, **kwargs)` (async) | Envía `{"type": command, **kwargs}`. | `command` (str), `**kwargs` | — |

## Funciones esenciales (explicación detallada)

### `connect()` / `_background_connect()` / `_listen_loop()`
- **Qué hace**: gestionan el ciclo de vida de la conexión.
- **Algoritmo/pasos**:
  - `connect()`: `websockets.connect(uri, ping_interval=30, ping_timeout=10,
    close_timeout=5)`; en éxito activa `_running=True` y devuelve `True`; en error
    loguea warning y devuelve `False`.
  - `_background_connect()`: bucle `for attempt in range(10)` → `await asyncio.sleep(2)`,
    intenta `connect()`; al primer éxito entra en `_listen_loop()` y termina.
    Tras 10 intentos fallidos loguea warning "Max reconnection attempts reached".
  - `_listen_loop()`: `while self._running and self.is_connected:` recibe mensajes
    con `recv()`, despacha con `_handle_message`. Ante `websockets.ConnectionClosed`
    espera 2 s y reconecta. Ante cualquier otra excepción loguea error y espera 1 s.
- **Por qué es imprescindible**: sin reconexión, cualquier caída del juego/de la
  telemetría deja al cliente muerto permanentemente.
- **Efectos secundarios**: crea tareas asíncronas (`asyncio.create_task`), consume
  la cola del event loop, no bloquea otros corutinas mientras espera.

### `_handle_message(message)`
- **Qué hace**: convierte el mensaje a dict y lo ruta a los callbacks.
- **Algoritmo/pasos**:
  1. `json.loads(message)`; si falla, loguea warning con los primeros 100 caracteres.
  2. Lee `data.get('type')`:
     - `'sessionInfo'` → callback registrado en `_callbacks['session_info']` con `data.get('body', {})`.
     - `'standings'` → callback en `_callbacks['standings']` con `data.get('body', [])`.
     - `'standingsHistory'` → se entrega solo al callback genérico `message` (no tiene callback propio).
  3. Después, SIEMPRE que exista callback `'message'`, lo invoca con el mensaje crudo.
     (Nótese: los mensajes `sessionInfo`/`standings` disparan tanto su callback
     específico como el genérico.)
- **Por qué es imprescindible**: es el único punto que convierte bytes en
  estructura de datos y conecta con la lógica de la aplicación.
- **Efectos secundarios**: no altera estado interno (solo invoca callbacks).

### `send()` / `send_command()`
- **¿Qué hace**: envía comandos al servidor.
- **Algoritmo/pasos**: `send()` serializa con `json.dumps` si `is_connected`;
  `send_command()` constuye `{"type": command, **kwargs}` y delega en `send()`.

## Constantes / config relevante
- URI por defecto `ws://localhost:6398`.
- `ping_interval=30`, `ping_timeout=10`, `close_timeout=5` (ms/segundos de `websockets.connect`).
- Máximo de 10 reintentos, espera de 2 s entre ellos.
- Tipos de mensaje reconocidos: `sessionInfo`, `standings`, `standingsHistory`.

## Notas para la reescritura
- Dependencia crítica: biblioteca `websockets` (asyncio). La propiedad
  `is_connected` tiene lógica condicional por versión de la biblioteca
  (`close_code` / `closed` / `open`) — particularidad frágil a replicar.
- Es 100% asíncrono (`async def`): el nuevo lenguaje debe tener un runtime de
  corutinas (C# `async`/`await`, `tokio` en Rust, `Promise` en JS).
- La cola `_message_queue` se crea pero NO se usa en la implementación actual.

## Advertencias / puntos de riesgo
- Los callbacks específicos de `sessionInfo` y `standings` reciben `body`, pero el
  callback genérico recibe el JSON completo ya parseado como `str` (es decir, el
  mismo `message`); la doble entrega debe reproducirse si el comportamiento se
  quiere idéntico.
- `standingsHistory` NO tiene callback propio en `_callbacks` (se entrega solo al
  genérico).
- `_background_connect()` se lanza pero su `_listen_loop()` solo se ejecuta si la
  reconexión es exitosa; si `connect()` falla las 10 veces no queda reintento
  posterior.

→ Volver al [índice](README.md)