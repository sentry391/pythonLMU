# Overlay de banner lower-third (`overlays/banner.py`)

## Propósito
Ventana flotante transparente tipo *lower third* de emisión: muestra un mensaje de
gran tamaño con una barra de acento de color, indicador LIVE/REPLAY, y una barra
inferior con información de sesión (tipo de sesión, circuito, vuelta, FCY,
jugadores, tiempo transcurrido y restante). Rota automáticamente mensajes
pre-construidos (líder, batallas, top-3 por clase, penalizaciones, boxes, mejores
vueltas, estadísticas).

## Rol en el sistema
- Lo crea y controla `main.py` (`_toggle_banner_overlay`); recibe
  `set_data_sources(race_data, driver_autopilot)` y `set_shared_memory(reader)`.
- Se ejecuta en el hilo principal Qt: `QTimer` de 1000 ms para rotación + timers
  de prioridad (single-shot).
- Dependencias: PyQt6 (`QWidget, QLabel, QVBoxLayout, QHBoxLayout, QFrame,
  QSizePolicy, Qt, QTimer`), loguru, `models.race_car.RaceCar`,
  `models.incident.Incident`, lector de memoria compartida inyectado.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `BannerOverlayWindow` | Overlay Qt de banner con rotación de mensajes, prioridad (incidentes/advertencias) e info de sesión. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `BannerOverlayWindow.__init__` | Flags de ventana flotante/translúcida, geometría `(60, 40, 980, 160)`, estado de rotación y prioridad, UI y timer. | `parent=None` | — |
| `set_data_sources` | Inyecta `race_data` y `driver_autopilot`. | `race_data`, `driver_autopilot` | — |
| `set_shared_memory` | Inyecta el lector central de memoria compartida. | `reader` | — |
| `set_replay_mode` | Cambia el indicador LIVE/REPLAY y su estilo (rojo/verde). | `is_replay` (bool) | — |
| `_start_rotation_timer` | Crea el `QTimer` de 1000 ms (rotación) y el single-shot de prioridad. | — | — |
| `mousePressEvent` / `mouseMoveEvent` / `mouseReleaseEvent` | Arrastre de la ventana. | `event` | — |
| `_setup_ui` | Construye el layout: contenedor con gradiente, barra de acento, cabecera (tipo + LIVE), separadores, mensaje principal, barra inferior (sesión, ELAPSED, REMAINING). | — | — |
| `_on_rotation_tick` | Motor de rotación: controla prioridad, cola de prioridad, intervalo normal y `_update_session_info()`. | — | — |
| `_update_session_info` | Actualiza info de sesión (tipo, pista, vuelta máxima, FCY, jugadores, tiempos). | — | — |
| `_show_next_rotating_message` | Escoge mensaje por `_rotation_index` (ciclo) y lo muestra. | — | — |
| `_generate_leader_message` | Mensaje del líder con gap al 2º. | `cars`, `leader` | `dict`/`None` |
| `_generate_battle_message` | Mensaje de batalla (gap < 1.5 s entre adyacentes). | — | `dict` |
| `_generate_top3_class_message` | Posiciones top-3 por clase (orden Hypercar/LMP2_ELMS/LMP2/LMP3/GT3/GTE). | `cars` | `dict` |
| `_generate_personal_best_lap_message` | Mejor vuelta del jugador (si lo detecta vía shared memory) o mejor vuelta general. | `cars` | `dict` |
| `_generate_penalty_message` | Alerta de penalizaciones pendientes (vía scoring de shared memory o datos). | — | `dict`/`None` |
| `_generate_pit_message` | Mensaje de coches en boxes. | `cars` | `dict` |
| `_generate_best_lap_message` | Vuelta más rápida global. | `cars` | `dict` |
| `_generate_stats_message` | Estadísticas: vuelta del líder, coches en pista y en boxes. | `cars`, `leader` | `dict` |
| `_show_message` | Aplica título, mensaje y color (tipo + acento). | `title`, `message`, `color` | — |
| `set_banner_type` / `set_message` / `set_session_info` / `set_times` | Setters sueltos para texto del banner. | — | — |
| `show_incident` | Banner ALERT (8 s) con tipo y piloto. | `incident` | — |
| `show_overtake` | Banner OVERTAKE (5 s). | `overtaking`, `overtaken`, `position` | — |
| `show_battle` | Banner BATALLA (6 s). | `driver1`, `driver2`, `gap` | — |
| `update_car` | Banner FOCO con datos de un `RaceCar` (5 s). | `car` | — |
| `update_focused_driver` | Banner FOCUS simple (3 s). | `driver_name` | — |
| `_show_timed` | Muestra el banner como prioridad N segundos. | `seconds` (int) | — |
| `_on_priority_timeout` | Resetea `_showing_priority = False`. | — | — |
| `hideEvent` / `showEvent` / `closeEvent` | Arranque/parada de timers. | `event` | — |

## Funciones esenciales (explicación detallada)

### `_on_rotation_tick`
- **Qué hace**: decide qué mostrar cada segundo.
- **Algoritmo/pasos**:
  1. Si `_showing_priority` → no hace nada (banner bloqueado por evento
     prioritario).
  2. Si hay cola `_priority_queue` y pasaron ≥ 3000 ms → saca mensaje y lo
     muestra (``title/message/color``).
  3. Si no hay cola y pasaron ≥ `_rotation_interval` (4000 ms) → `_show_next_rotating_message()`.
  4. Siempre llama `_update_session_info()`.
- **Por qué es imprescindible**: la rotación automática de mensajes es la función
  principal del banner.
- **Efectos secundarios**: escribe en labels Qt y consulta shared memory.

### `_update_session_info`
- **Qué hace**: rellena la barra inferior y detecta modo replay.
- **Algoritmo/pasos**: lee `get_latest_session_info()` y `get_latest_race_data()`;
  si hay shared memory conectada lee `get_graphics_data()['gameState']` y marca
  **replay si `game_phase == 6`** (`set_replay_mode`); calcula la vuelta máxima;
  compone `TIPO | CIRCUITO | LAP N | FCY:x | a/bp`; formatea ELAPSED/REMAINING a
  `HH:MM:SS` (o `---` si no hay restante).
- **Por qué es imprescindible**: da contexto continuo a la emisión.

### `_generate_leader_message`
- **Algoritmo/pasos**: filtra coches en pista y no en boxes; ordena por
  `time_behind_leader`; toma líder y 2º; gap = `second.time_behind_leader -
  leader.time_behind_leader` (si hay 2º en pista). Mensaje:
  `#slot driver | clase | P<pos_clase>( +gap s)`.

### `_generate_battle_message`
- **Algoritmo/pasos**: ordena por posición; busca el par adyacente con menor gap
  `0 < gap < 1.5` (usa `time_behind_next` del segundo). Si lo encuentra:
  `A vs B (gap s)` con color `#FF6B35`; si no, mensaje "No hay batallas activas".

### `_show_timed` y modo prioridad
- **Qué hace**: convierte cualquier mensaje en prioridad temporal.
- **Algoritmo/pasos**: `show()`; `_showing_priority = True`; reinicia el timer
  single-shot con `seconds * 1000`. Al expirar, `_on_priority_timeout` resetea el
  flag y vuelve la rotación normal.
- **Por qué es imprescindible**: garantiza que incidentes/advertencias no sean
  tapados por la rotación en 4 segundos.

## Constantes / config relevante
- Geometría inicial `(60, 40, 980, 160)`.
- `_rotation_interval = 4000` ms; tick de rotación `1000` ms.
- Cola de prioridad: cadencia mínima `3000` ms.
- Duración de prioridad: incidente `8`, overtake `5`, batalla `6`, update_car `5`,
  focus `3` segundos.
- Indicador LIVE: verde `#00FF66`; REPLAY: rojo `#FF4444`.
- Umbral de batalla: `gap < 1.5` s.
- `game_phase == 6` ⇒ modo replay (shared memory).

## Notas para la reescritura
- Dependencias: PyQt6, loguru; la inyección del lector de memoria compartida
  (`set_shared_memory`) evita duplicar conexiones.
- En una reescritura web, este overlay equivale a `overlays_web/banner.html`
  (consumiendo `/api/events` y `/api/session`).
- El arrastre (mouse) es comportamiento típico de overlays Qt; en web se omite.

## Advertencias / puntos de riesgo
- El timer de rotación SOLO arranca al `showEvent` y se detiene en `hideEvent`/
  `closeEvent` para no consumir CPU oculto.
- `_priority_queue` se drena con temporización `>= 3000 ms`; si el mensaje no es
  un `dict` con `title/message/color` revienta (uso interno del propio módulo).
- `_on_focus_changed` de `main.py` emite `"BANNER:nombre"` que aquí solo se
  muestra con `update_focused_driver` — el banner vive en el mismo proceso.
- Los formatos de tiempo `m:ss.fff` se repiten en varios generadores; mantenerlos
  consistentes en la reescritura mediante un helper común.

→ Volver al [índice](README.md)