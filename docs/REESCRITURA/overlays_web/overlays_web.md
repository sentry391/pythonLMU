# Overlays Web (`overlays_web/`)

## Propósito
Conjunto de páginas estáticas HTML/CSS/JS servidas por `OverlayServerService`
(puerto 8081) para usar como *OBS Browser Source* o en un navegador. Cada página
pollingea los endpoints `/api/*` y se auto-renderiza. Son el equivalente web de
los overlays Qt (`overlays/standings.py`, `focused.py`, `banner.py`).

## Rol en el sistema
- Lo sirve `services/overlay_server_service.py`: archivos estáticos (sin path
  traversal) + API JSON con rate limiting (30 req/s) y caché de 0.5 s.
- Los datos los rellena `main.py` en cada tick (`_push_overlay_server_data`):
  `update_standings`, `update_session`, `update_focused_car`, `update_events`.
- Se ejecuta en el navegador/OBS; no hay lógica de negocio en el cliente.
- Dependencias: ninguna biblioteca; solo fetch/JS nativo. MIME servidos: html,
  css, js, json, svg, png, ico.

## Archivos y roles
| Archivo | Rol |
|---|---|
| `index.html` | Dashboard/índice: enlaces a las 3 páginas + health check. |
| `standings.html` | Timing tower web (clasificación completa). |
| `focused.html` | Panel del coche enfocado. |
| `banner.html` | Lower-third: último incidente + líder/sesión. |
| `app.js` | Helpers compartidos: `api`, formateo de tiempo, colores/clases, `patch`. |
| `style.css` | Estilos compartidos y por página (fondo transparente para OBS). |

## Endpoints consumidos
| Página | Endpoint | Uso |
|---|---|---|
| `index.html` | `/health` (texto "OK") y `/api/standings` | Salud del servidor y nº de coches. |
| `standings.html` | `/api/standings`, `/api/session` | Filas + pie de sesión. |
| `focused.html` | `/api/focused` | Datos del coche con foco. |
| `banner.html` | `/api/events`, `/api/session`, `/api/standings` | Último incidente, tiempos, líder. |

Todos los archivos cargan `/app.js` y `/style.css`.

## Funciones JS de `app.js`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `api(path)` | `fetch('/api/'+path + '?_=' + Date.now())`; si no `res.ok` → `null`; devuelve JSON (o `null` ante error). | `path` | objeto/array JSON o `null` |
| `fmtElapsed(sec)` | `HH:MM:SS` con `padStart(2,'0')`. | `sec` | string |
| `fmtRemaining(sec)` | `"---"` si no es > 0, si no `fmtElapsed`. | `sec` | string |
| `clsColor(cls)` | Color por clase (mayúsculas). | `cls` | hex string |
| `clsShort(cls)` | `(cls||"?").slice(0,6).toUpperCase()`. | `cls` | string |
| `patch(selector, html)` | Actualiza `innerHTML` de un id SOLO si cambió (evita re-render). | `selector`, `html` | — |

### Constantes JS
- `CLASS_ORDER = ["Hypercar","LMP2_ELMS","LMP2","LMP3","GT3","GTE"]`.
- `CLASS_COLORS`: `HYPERCAR`/`HYPERCAR_ELMS` `#ec4899`, `LMP2_ELMS`/`LMP2`
  `#34a853`, `LMP3` `#fb923c`, `GTE` `#f97316`, `GT3` `#00bfff`.
- Fallback de color: `#666666`.

## Formato de datos JSON (API)
Fuente de formato: `main.py._push_overlay_server_data`.

### `/api/standings` — array de objetos
```json
[{
  "slot_id": 1, "position": 1, "position_in_class": 1,
  "car_number": "7", "driver_name": "Nombre",
  "car_class": "Hypercar", "class_color": "#ec4899",
  "team_name": "Team", "laps_completed": 12,
  "gap_leader": "+1.234", "gap_next": "Leader",
  "best_lap": "1:25.123", "last_lap": "1:26.000",
  "lap_delta": "+0.300", "pit_state": "OnTrack",
  "speed": "250.5", "tire_front": "Soft",
  "status": "Running"
}]
```
Campos formateados (strings) salvo `slot_id`/`position`/`position_in_class`/
`laps_completed`. `gap_next` puede ser `"Leader"`.

### `/api/session` — objeto único
```json
{
  "session_type": "RACE", "track_name": "Monza",
  "yellow_flag": "NONE", "num_players": 24, "max_players": 50,
  "elapsed": 3600.5, "remaining": 5400.0
}
```
`elapsed`/`remaining` en segundos (floats).

### `/api/focused` — objeto único
```json
{
  "slot_id": 5, "driver_name": "Piloto", "car_class": "GT3",
  "dorsal": "51", "position": 3, "position_in_class": 1,
  "laps_completed": 10, "best_lap_time": 85.123, "last_lap_time": 86.0,
  "time_behind_leader": 5.4, "time_behind_next": 0.8,
  "speed": 240.5, "pitting": false
}
```
Tiempos en segundos (numéricos). `car_class` sin formato (raw).

### `/api/events` — array de objetos (últimos 20 incidentes)
```json
[{
  "type": "Accident", "driver_name": "Piloto", "slot_id": 5,
  "car_class": "GT3", "description": "Impacto...", "time": "12:34:56"
}]
```
`time` es `formatted_time` del incidente. `type` = `incident_type.value`.

## Páginas en detalle

### `index.html`
- Dashboard con 3 enlaces (`/standings.html`, `/focused.html`, `/banner.html`).
- `tick()` cada 2000 ms: fetch `/health` + `api("standings")`; pinta el punto de
  salud (`#00FF66` OK / `#ff3838` KO) y texto con nº de coches.

### `standings.html`
- `tick()` cada 1000 ms: `api("standings")` y `api("session")`.
- Por fila: badge de posición (`pos-1` dorado / `pos-2` plata / `pos-3` bronce),
  badge de clase con `clsColor`, driver + equipo, `gap_leader` (clase `gap-lead`),
  `gap_next`, `best_lap` (morado si existe), `laps_completed`.
- Pie: `SESSION_TYPE | TRACK | ELAPSED HH:MM:SS | a/b | N LAP | FCY:x`.
- Si `standings` es `null` → pie "SIN CONEXIÓN".

### `focused.html`
- `tick()` cada 500 ms: `api("focused")`.
- Si no hay foco: "Esperando foco...".
- Rellena dorsal, nombre, clase (chip con color), posición (`P<pos_clase> | #<pos>`),
  LAP, BEST (`fmtLap`), LAST (`fmtLap`), GAP L, GAP N (`fmtGap`), velocidad
  (`Math.round`). Formateo: `fmtLap` → `m:ss.fff`; `fmtGap` → `+s.s` o `+m:ss.fff`.

### `banner.html`
- `tick()` cada 1000 ms: `api("events")`, `api("session")`, `api("standings")`.
- Lógica de prioridad:
  - Si `events[0]` cambia (`lastEvents` como clave serializada) → muestra
    `ALERT <TIPO>` con color por tipo (Accident `#DC143C`, Spin `#FF6B35`,
    OffTrack `#FFAA00`, resto `#FFD700`), mensaje `driver (class)` y
    `description`. Lo muestra durante 8 s.
  - Si no hay evento y pasaron ≥ 8 s desde el último → banner informativo
    "LÍDER" con `standings[0]` y pie de sesión.
  - `bannerTime`: `ELAPSED hh:mm:ss | REMAINING ---`.

## Notas para la reescritura
- Dependencias: ninguna biblioteca frontend (vanilla JS). El servidor es
  `http.server` estándar de Python en un hilo.
- Cache-control del servidor: `no-cache` + `Access-Control-Allow-Origin: *`.
- `patch()` evita churn de DOM; en frameworks reactivos sería innecesario.
- `clsColor`/`clsShort` están duplicados en lógica dentro de overlays Qt
  (misma paleta); si se reescribe, unificar la paleta en una sola fuente.

## Advertencias / puntos de riesgo
- Todos los fetch llevan `?_=<Date.now()>` para romper caché del navegador.
- `fmtRemaining` devuelve `"---"` si `remaining` no es > 0 (no usa `fmtElapsed`).
- `focused.html` muestra PENALTY siempre oculto (campo de datos no provisto por
  `/api/focused`).
- El servidor HTTP limita a 30 req/s por IP (los 500 ms/1 s de polling caben con
  holgura, pero múltiples OBS + navegadores simultáneos pueden acercarse al
  límite).
- `banner.html` solo considera `events[0]` (el más reciente según `main.py`, que
  envía el orden original de `_incident_history` con `[-20:]`).

→ Volver al [índice](README.md)