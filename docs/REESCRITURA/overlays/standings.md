# Overlay de clasificación / timing tower (`overlays/standings.py`)

## Propósito
Ventana flotante "Timing Tower" estilo WEC: muestra la parrilla completa con
positions y colores por clase, gaps (líder y siguiente), mejor vuelta y vueltas.
Renderiza las filas como HTML enriquecido (`Qlabel` con `RichText`) dentro de un
`QScrollArea`, con cabecera de columnas y pie con datos de sesión.

## Rol en el sistema
- Lo crea y controla `main.py` (`_toggle_standings_overlay`); recibe
  `set_race_data(race_data)` y `_update_overlays` llama
  `update_standings(standings)` cuando es visible.
- Se ejecuta en hilo principal Qt: `QTimer` propio de 1000 ms que consulta a
  `race_data` y se auto-refresca.
- Dependencias: PyQt6 (`QWidget, QLabel, QVBoxLayout, QHBoxLayout, QScrollArea,
  QFrame, Qt, QTimer`), loguru, `models.driver_standing.DriverStanding`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `StandingsOverlayWindow` | Overlay Qt de la torre de tiempos con render HTML por fila. |

Constante de módulo: `CLASS_COLORS` (mapa clase→hex).

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `StandingsOverlayWindow.__init__` | Flags de ventana, geometría `(20, 150, 520, 700)`, UI y timer. | `parent=None` | — |
| `mousePressEvent` / `mouseMoveEvent` / `mouseReleaseEvent` | Arrastre de ventana. | `event` | — |
| `set_race_data` | Inyecta la fuente de datos. | `race_data` | — |
| `closeEvent` | Detiene el timer. | `event` | — |
| `_start_update_timer` | Crea `QTimer` de 1000 ms → `_update_standings`. | — | — |
| `_update_standings` | Si hay `race_data`, llama `update_standings` + `update_footer`. | — | — |
| `_setup_ui` | Cabecera (título + LIVE), columna de headers, scroll con el label HTML de filas y pie. | — | — |
| `_build_row_html` | Genera el HTML de una fila (placa de posición, badge de clase, piloto+equipo, gaps, best, laps). | `standing`, `index` | `str` (HTML) |
| `update_standings` | Compone HTML de todas las filas + leyenda de clases y lo aplica al label. | `standings` (List[DriverStanding]) | — |
| `update_footer` | Pie con sesión: tipo, pista, vuelta máxima, players y FCY. | `standings=None` | — |

## Funciones esenciales (explicación detallada)

### `_build_row_html`
- **Qué hace**: convierte un `DriverStanding` en una fila HTML de tabla 7 columnas
  (POS, CLS, DRIVER, GAP L, GAP N, BEST, LAPS).
- **Algoritmo/pasos**:
  - Posición: P1 → fondo `#FFD700` texto negro; P2 → `#C0C0C0`; P3 → `#CD7F32`
    texto blanco; resto transparente (`#AAAAAA`).
  - Clase: `cls_short = car_class[:6]`; color de `CLASS_COLORS` (fallback
    `#888888`).
  - Piloto truncado a 20 chars; equipo a 18 (subtítulo gris `#666666`).
  - `gap_leader`: si es `"Leader"` → `"LAP"` rojo `#FF4444`, si no `#FFAA66`.
  - `gap_next`: `#00BFFF` si existe, `#444444` para `"-"`.
  - Best: `#BA55D3` si hay tiempo, `#444444` si no.
  - Fondo alternado: `rgba(255,255,255,0.02)` en filas pares.
- **Por qué es imprescindible**: es el núcleo del render; cualquier cambio de
  formato pasa por aquí.

### `update_standings`
- **Algoritmo/pasos**: concatena `_build_row_html` por cada standing dentro de un
  wrapper, añade la leyenda de 5 clases (Hyper, LMP2, LMP3, GT3, GTE) y aplica el
  resultado con `label.setText(html)`.
- **Efectos secundarios**: no hay estado persistente; es render puro. Nota: si
  los datos no cambian, Qt igual re-renderiza (no usa fingerprint).

### `update_footer`
- **Algoritmo/pasos**: lee `get_session_info()`; partes `[TIPO, PISTA, "NL"/LAP n]`,
  `"jugadores/max"` si hay max, `"FCY:x"` si no es `NONE`; une con `"  │  "`.

## Constantes / config relevante
- `CLASS_COLORS`: `Hypercar/#ec4899`, `LMP2_ELMS` y `LMP2` `#34a853`, `LMP3`
  `#fb923c`, `GTE` `#f97316`, `GT3` `#00bfff`.
- Geometría `(20, 150, 520, 700)`; timer de refresco `1000 ms`.
- Truncamientos: piloto `20`, equipo `18`, `cls_short = 6`.

## Notas para la reescritura
- El render HTML embebido en `QLabel` es un truco Qt; en web equivale
  directamente a `overlays_web/standings.html` (consumiendo `/api/standings` y
  `/api/session`).
- La lógica de colores (pos 1/2/3, clase) está duplicada en `CLASS_COLORS` (Qt) y
  en `overlays_web/app.js`/`style.css` — candidata a fuente única de verdad.
- `_update_standings` consulta en cada tick; en la reescritura se puede cachear
  con un fingerprint como hace `main.py`.

## Advertencias / puntos de riesgo
- `Qlabel RichText` con tablas muy grandes puede ser lento (whole grid) — de ahí
  el `QScrollArea`.
- La columna de headers y las filas usan anchos fijos (`36/32/136/60/60/76/34`)
  que deben cuadrar con el HTML generado.
- No se maneja el caso "sin datos" más allá del label inicial "No hay datos".

→ Volver al [índice](README.md)