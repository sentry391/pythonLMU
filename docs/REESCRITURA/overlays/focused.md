# Overlay del coche enfocado (`overlays/focused.py`)

## Propósito
Panel flotante estilo broadcasting que muestra la información del coche/piloto que
tiene el foco actual: dorsal grande, nombre, posición, clase (con color), vueltas,
mejor/última vuelta, gaps (líder y siguiente) y aviso de penalización. Se
auto-actualiza cada 500 ms consultando el foco del cliente.

## Rol en el sistema
- Lo crea y controla `main.py` (`_toggle_focused_overlay`); recibe
  `set_data_sources(race_data, client)`.
- Se ejecuta en hilo principal Qt con `QTimer` de 500 ms que consulta
  `client.get_current_focused()`; solo re-renderiza si cambia el slot enfocado.
- Dependencias: PyQt6 (`QWidget, QLabel, QVBoxLayout, QHBoxLayout, QFrame,
  Qt, QTimer`), loguru, `models.race_car.RaceCar`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `FocusedCarOverlayWindow` | Overlay Qt con datos del coche enfocado. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `FocusedCarOverlayWindow.__init__` | Flags de ventana, geometría `(100, 200, 860, 70)`, estado de foco, UI y timer. | `parent=None` | — |
| `mousePressEvent` / `mouseMoveEvent` / `mouseReleaseEvent` | Arrastre de ventana. | `event` | — |
| `set_data_sources` | Inyecta `race_data` y `client`. | `race_data`, `client` | — |
| `_start_update_timer` | Crea `QTimer` de 500 ms → `_update_from_client`. | — | — |
| `_update_from_client` | Consulta foco y si cambia busca el coche y llama `update_car`. | — | — |
| `closeEvent` | Detiene el timer. | `event` | — |
| `update_focused_car` | Alias de `update_car`. | `car` | — |
| `_setup_ui` | Layout: acento, dorsal, columna piloto (nombre, pos+clase), columnas de datos (LAP/BEST/LAST/GAP L/GAP N), indicador PENALTY oculto. | — | — |
| `_create_data_column` | Crea una columna etiqueta+valor centrada. | `label_text`, `value_text`, `min_width` | `dict {layout,label,value}` |
| `_add_spacer` | Espaciador horizontal. | `layout`, `width` | — |
| `_add_vsep` | Separador vertical. | `layout` | — |
| `update_car` | Rellena todos los valores con los datos del coche. | `car` (RaceCar) | — |
| `_update_class_color` | Aplica color de clase al badge. | `class_str` | — |

## Funciones esenciales (explicación detallada)

### `_update_from_client`
- **Qué hace**: motor de actualización.
- **Algoritmo/pasos**: obtiene `focused_slot = client.get_current_focused()`. Si
  es `None` o igual a `_last_focused_slot` → return. Si cambió, lo guarda, busca
  en `race_data.get_latest_race_data()` el coche con ese `slot_id` y llama
  `update_car(car)`.
- **Por qué es imprescindible**: mantiene el panel sincronizado con el foco sin
  re-renderizar constantemente.
- **Efectos secundarios**: consume `client` en el tick (500 ms).

### `update_car`
- **Qué hace**: renderiza un coche en el panel.
- **Algoritmo/pasos**:
  - Dorsal: `getattr(car, 'dorsal', str(car.slot_id))` → `#<dorsal>`.
  - Posición: si hay `position_in_class > 0` → `P<pos_clase> | #<pos>`, si no
    `P<pos>` o `--`.
  - Clase: badge con `car_class.value` si existe, si no `car_class_raw`;
    color por `_update_class_color` (substring match: hyper→`#ec4899`,
    lmp2→`#34a853`, lmp3→`#fb923c`, gt3→`#00bfff`, gte→`#f97316`, otro→`#666666`).
  - Vueltas: `laps_completed`.
  - Best: formato `m:ss.fff` morado `#BA55D3` si `best_lap_time > 0`; si no
    `--:--.---` gris.
  - Last: `m:ss.fff` si `last_lap_time > 0`.
  - Gap líder: `"+s.s"` (s<60) o `"+m:ss.s"`; si `gap_l == 0` → `"LEAD"`.
  - Gap siguiente: `"+s.s"` o `"---"`.
  - Penalización: si `penalties > 0` → label `"Nx PEN"` visible; si no oculto.
- **Por qué es imprescindible**: define todos los datos que ve el operador.

## Constantes / config relevante
- Geometría `(100, 200, 860, 70)`; timer `500 ms`.
- Colores de clase (mismos que en otros overlays): Hypercar `#ec4899`, LMP2
  `#34a853`, LMP3 `#fb923c`, GT3 `#00bfff`, GTE `#f97316`, default `#666666`.
- Anchos mínimos de columnas de datos: LAP `60`, BEST/LAST `90`, GAP L/N `70`.

## Notas para la reescritura
- Dependencias: PyQt6, loguru. Equivalente web: `overlays_web/focused.html`
  (consumiendo `/api/focused`).
- La lógica de formato de tiempo `m:ss.fff` y gaps está duplicada aquí y en
  overlays web (`fmtLap`/`fmtGap`) — centralizar en un helper común.
- `_update_class_color` usa coincidencia por substring (case-insensitive), no
  exacta: cubre variantes como `LMP2_ELMS` (contiene `lmp2`).

## Advertencias / puntos de riesgo
- `update_car` escribe en estilos de widgets individuales (`setStyleSheet`) en
  lugar de usar el tema global — si se reescribe, revisar consistencia visual.
- El indicador PENALTY se fuerza con `visible=False` en `tick` de la versión web;
  en Qt depende de `car.penalties`.
- Si no cambia el slot enfocado, no se refrescan tiempos (p. ej. mejor vuelta
  mejorada con el mismo foco no se refleja en vivo).

→ Volver al [índice](README.md)