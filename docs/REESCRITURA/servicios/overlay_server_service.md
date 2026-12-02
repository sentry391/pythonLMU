# Servidor de overlays (`services/overlay_server_service.py`)

## Propósito
Levanta un servidor HTTP (`http.server.HTTPServer`) en el puerto **8081** que
sirve a la web de overlays (HTML/CSS/JS desde `src/overlays_web`) y expone
endpoints JSON `/api/...` con los datos de carrera, sesión, coche enfocado y
eventos. Incluye limitación de peticiones por IP (rate limiting) y una caché con
TTL para reducir carga.

## Rol en el sistema
- Lo consume el navegador (overlays): GET `/health`, `/api/standings`,
  `/api/session`, `/api/focused`, `/api/events` y ficheros estáticos.
- Lo alimenta el código de la aplicación vía `update_standings/update_session/
  update_focused_car/update_events`.
- Se ejecuta en un `threading.Thread` daemon con `serve_forever`.
- Dependencias: `asyncio` (importado, apenas usado), `http.server` (`HTTPServer`,
  `BaseHTTPRequestHandler`), `posixpath`, `urllib.parse.unquote`, `json`,
  `collections.defaultdict`, `time`, `os`, `loguru`, `ReplayEventsStore`,
  `LmuClient`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `OverlayRequestHandler` (`BaseHTTPRequestHandler`) | Maneja GET, rate limiting, caché y servido de estáticos. |
| `OverlayServerService` | Gestiona el ciclo de vida del servidor y los datos publicados. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `OverlayRequestHandler._is_rate_limited(client_ip)` (classmethod) | Decide si la IP superó el límite de peticiones/s. | `str` | `bool` |
| `OverlayRequestHandler._get_cached(key)` (classmethod) | Devuelve respuesta cacheada si el TTL no expiró. | `str` | `Optional[Dict]` |
| `OverlayRequestHandler._set_cached(key, data)` (classmethod) | Guarda respuesta cacheada con timestamp. | `str, Dict` | — |
| `OverlayRequestHandler.invalidate_cache(key=None)` (classmethod) | Invalida una clave o toda la caché. | `Optional[str]` | — |
| `OverlayRequestHandler.do_GET()` | Punto de entrada de GET: rate limit, rutas `/health`, `/api/*`, estáticos. | — | — |
| `OverlayRequestHandler._serve_static(path)` | Sirve ficheros del directorio web con anti path-traversal. | `str` | — |
| `OverlayRequestHandler._send_json(data)` | Envía JSON 200 con CORS `*`. | `Dict` | — |
| `OverlayRequestHandler._send_text(text, status)` | Envía respuesta de texto. | `str, int` | — |
| `OverlayRequestHandler.log_message(format, *args)` | Suprime el log por defecto. | estándar | — |
| `OverlayServerService.__init__(port=8081, events_store=None, client=None, web_dir=None)` | Configura puerto, dependencias opcionales, directorio web (default `src/overlays_web`) y los 4 búferes de datos. | `int, Optional[ReplayEventsStore], Optional[LmuClient], Optional[str]` | — |
| `OverlayServerService.start()` | Crea `HTTPServer(('0.0.0.0', port), handler)` y arranca el hilo daemon. | — | — |
| `OverlayServerService.stop()` | `shutdown()` del servidor. | — | — |
| `OverlayServerService.update_standings(data)` | Publica standings e invalida caché. | `dict` | — |
| `OverlayServerService.update_session(data)` | Publica sesión e invalida caché. | `dict` | — |
| `OverlayServerService.update_focused_car(data)` | Publica coche enfocado e invalida caché. | `dict` | — |
| `OverlayServerService.update_events(data)` | Publica eventos e invalida caché. | `list` | — |
| `OverlayServerService.get_cache_stats()` | Estadísticas del rate limit/caché. | — | `dict` |
| `OverlayServerService.port` (property) | Puerto configurado. | — | `int` |
| `OverlayServerService.is_running` (property) | `True` si `_server` no es `None`. | — | `bool` |

## Funciones esenciales (explicación detallada)

### `do_GET()` — rutas y rate limiting
- **Qué hace**: responde a todas las peticiones GET.
- **Algoritmo/pasos**:
  1. `client_ip = self.client_address[0]`; si `_is_rate_limited(ip)` →
     **429** con `Retry-After: 1`, texto "Rate limit exceeded. Max 30 requests per second."
  2. `path = self.path.split('?')[0]` (descarta query string).
  3. `/health` → `_send_text("OK", 200)`.
  4. Si `path.startswith('/api/')`:
     - `cache_key = f"{client_ip}:{path}"`; si `_get_cached(key)` no es `None` → `_send_json(cached)`.
     - Como ya consulta cached data según la ruta:
       - `/api/standings` → `self.server.standings_data`
       - `/api/session` → `self.server.session_data`
       - `/api/focused` → `self.server.focused_car_data`
       - `/api/events` → `self.server.events_data`
       - cualquier otra ruta `/api/*` → **404** "Not Found".
     - Si `data is not None` → `_set_cached(keys, data)`; responde `_send_json(data or {})`.
  5. Si no era `/api/`, sirve estáticos: `_serve_static(unquote(path))`.
- **Por qué es imprescindible**: es la superficie de entrada de toda la web.

### `_is_rate_limited(client_ip)` — limitador de 30 peticiones/s por IP
- **Qué hace**: mantiene un `defaultdict(list)` con marcas de tiempo por IP.
- **Algoritmo/pasos**:
  1. `now = time()`; `window = 1.0`.
  2. Filtra la lista de la IP dejando solo `now - t < 1.0`.
  3. Si `len(lista) >= 30` (`_rate_limit_per_second`) → `True`.
  4. Si no: añade `now` y devuelve `False`.
- **Por qué es imprescindible**: evita que una web recargada manualmente aplaste
  al servicio.

### Caché (`_get_cached` / `_set_cached` / `invalidate_cache`)
- **Algoritmo**: `_cache` es `Dict[key, (data, timestamp)]`; TTL `_cache_ttl = 0.5 s`.
  `_get_cached` devuelve `data` si `time()-timestamp < 0.5`, borrando en caso
  contrario. `invalidate_cache(key=None)` borra una clave o toda la caché.
- **Por qué es imprescindible**: amortigua el coste de que decenas de navegadores
  sondeen `/api/*` a alta frecuencia.

### `_serve_static(path)` — servido de estáticos safe
- **Qué hace**: sirve ficheros del `web_dir` del servidor.
- **Algoritmo/pasos**:
  1. `web_dir = self.server.web_dir`; si no existe → 404.
  2. Raíz `/` → `index.html`.
  3. `relative = path.lstrip('/').replace('\\','/')`; `safe = posixpath.normpath(relative)`;
     si `safe == '.'` → `index.html`.
  4. **Anti path-traversal**: si `safe.startswith('..')` o `'..' in safe.split('/')` → **403**.
  5. `file_path = os.path.normpath(os.path.join(web_dir, safe.replace('/', os.sep)))`;
     si no es fichero → 404.
  6. MIME por extensión: `.html`, `.css`, `.js`, `.json`, `.svg`, `.png`, `.ico`
     (default `application/octet-stream`).
  7. Responde 200 con `Cache-Control: no-cache` y `Access-Control-Allow-Origin: *`.
- **Por qué es imprescindible**: la web de overlays se sirve desde aquí.

### `start()` / `stop()`
- `start()`: crea `HTTPServer(('0.0.0.0', port), OverlayRequestHandler)`; adjunta al
  servidor los datos (`standings_data`, `session_data`, `focused_car_data`,
  `events_data`, `web_dir`) como ATRIBUTOS del objeto servidor (acceso `self.server.x`);
  arranca `threading.Thread(target=self._server.serve_forever, daemon=True)`.
- `stop()`: `self._server.shutdown()`, `_server = None`.

### Métodos `update_*`
- Cada uno reasigna el búfer local Y el atributo del servidor si existe, y llama
  a `OverlayRequestHandler.invalidate_cache()` (limpiar TODA la caché en cada
  actualización de datos).

## Constantes / config relevante
- `_rate_limit_per_second = 30`; ventana `1.0` s.
- `_cache_ttl = 0.5` s.
- Puertos: 8081 por defecto.
- Host: `0.0.0.0`.
- MIME table: `.html`→`text/html; charset=utf-8`, `.css`→`text/css; charset=utf-8`,
  `.js`→`text/javascript; charset=utf-8`, `.json`→`application/json`,
  `.svg`→`image/svg+xml`, `.png`→`image/png`, `.ico`→`image/x-icon`.
- Directorio web por defecto: `os.path.join(dirname(__file__), '..', 'overlays_web')`.

## Notas para la reescritura
- Dependencias: `http.server` (biblioteca estándar de Python) → en otros lenguajes
  `HttpListener` (C#), `http` (Go), `Express`/`Fastify` (Node).
- El acceso `self.server.<attr>` obliga a reutilizar el patrón de módulos de
  atributos del objeto `HTTPServer`: en la reescritura usar un store explícito.
- El MIME y los headers CORS deben mantenerse; los overlays dependen de CORS `*`.
- El anti path-traversal (`normpath` + comprobación `..`) es imprescindible al
  reescribir el servido de estáticos.
- `asyncio` se importa pero no se usa en este módulo.

## Advertencias / puntos de riesgo
- **Caché global compartida** por todas las instancias de la clase
  (`_cache`/`_rate_limit_store` son atributos de clase): si en tests se crean
  varios servidores comparten estado.
- Cada `update_*` invalida TODA la caché (no solo la clave afectada).
- El rate limit se aplica a TODAS las rutas, incluido `/health` y estáticos
  (el check es lo primero en `do_GET`).
- `_send_json` limpia a `{}` si el dato es `None` (`data or {}`), con lo que un
  cliente no puede distinguir "sin datos" de "datos vacíos".
- `stop()` no hace `join()` del hilo ni cierra sockets pendientes (llama solo
  `shutdown`).
- `get_cache_stats` devuelve tamaños, no valores útiles de rendimiento.

→ Volver al [índice](README.md)