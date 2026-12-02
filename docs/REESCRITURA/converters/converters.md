# Conversores de datos para UI (`converters/__init__.py`)

## Propósito
Paquete de utilidades de conversión/formateo orientado a la UI: formatear tiempos
y gaps, convertir clases de coche / tipos de incidente / estados / booleanos /
gaps a colores y pesos de fuente. Expone singletons por conveniencia además de las
clases.

## Rol en el sistema
- Utilidades consumibles desde cualquier componente Qt (tablas, overlays,
  dialogs). En el código actual `main.py` hace su propio formateo inline, así que
  estos conversores actúan como librería de soporte.
- Se ejecutan bajo demanda, sin estado compartido (clases `@staticmethod` /
  `@classmethod`).
- Dependencias: PyQt6 (`QColor` de `QtGui`, `QVariant` de `QtCore`), `typing`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `NumericConverters` | Formateo numérico: tiempo de vuelta, gaps, deltas. |
| `CarClassToBrushConverter` | Clase de coche → `QColor` (tabla `COLORS`). |
| `IncidentTypeToBrushConverter` | Tipo de incidente → `QColor`. |
| `PitStateToBrushConverter` | Estado de boxes → `QColor`. |
| `GapToColorConverter` | Gap en segundos → color de proximidad. |
| `FinishStatusToBrushConverter` | Estado de finalización → `QColor`. |
| `BoolToBrushConverter` | Booleano → `QColor` (colores configurables). |
| `BoolToFontWeightConverter` | Booleano → peso de fuente (700/400). |
| `StringEmptyToVisibilityConverter` | String → visibilidad (no vacío). |

Singletons de módulo: `numeric_converters`, `car_class_converter`,
`incident_type_converter`, `pit_state_converter`, `gap_converter`,
`finish_status_converter`, `bool_to_brush_converter`,
`bool_to_font_weight_converter`, `string_empty_converter`.

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `NumericConverters.format_lap_time` | `MM:SS.fff` (o `--:--.---` si `<= 0`). | `seconds` (float) | `str` |
| `NumericConverters.format_gap` | Gap con signo: `Leader`, `-`, `+s.s`, `+m:ss.s`. | `seconds` (float), `is_leader=False` | `str` |
| `NumericConverters.format_delta` | Delta: `=`, `+d.fff`, `-d.fff`. | `delta` (float) | `str` |
| `CarClassToBrushConverter.convert` | Clase → color. | `car_class` (str) | `QColor` |
| `IncidentTypeToBrushConverter.convert` | Incidente → color. | `incident_type` (str) | `QColor` |
| `PitStateToBrushConverter.convert` | Boxes → naranja/transparente. | `is_pitting` (bool) | `QColor` |
| `GapToColorConverter.convert` | Gap → color por umbrales. | `gap` (float) | `QColor` |
| `FinishStatusToBrushConverter.convert` | Estado final → color. | `status` (str) | `QColor` |
| `BoolToBrushConverter.convert` | Bool → color. | `value`, `true_color="#32CD32"`, `false_color="#888888"` | `QColor` |
| `BoolToFontWeightConverter.convert` | Bool → peso fuente. | `value` | `int` (700/400) |
| `StringEmptyToVisibilityConverter.convert` | String → visible si no vacío. | `text` (str) | `bool` |

## Funciones esenciales (explicación detallada)

### `NumericConverters.format_lap_time`
- **Algoritmo/pasos**: si `seconds <= 0` → `"--:--.---"`; si no,
  `minutes = int(seconds // 60)`, `secs = seconds % 60` y devuelve
  `f"{minutes}:{secs:06.3f}"` (p. ej. `1:25.123`).
- **Nota**: es el mismo formato que aplican inline `main.py`, `focused.py` y
  `banner.py` — candidato a centralización en la reescritura.

### `NumericConverters.format_gap`
- **Algoritmo/pasos**: si `is_leader` → `"Leader"`; si `seconds <= 0` → `"-"`;
  si `< 60` → `"+{seconds:.1f}s"`; si no `+m:ss.s` (`f"{minutes}:{secs:04.1f}"`).

### `GapToColorConverter.convert`
- **Algoritmo/pasos** (umbrales de proximidad):
  - `gap <= 0` → transparente.
  - `gap < 1.0` → `#FF4444` (rojo, muy cerca).
  - `gap < 3.0` → `#FFA500` (naranja, cerca).
  - `gap < 10.0` → `#FFD700` (amarillo, moderado).
  - resto → `#32CD32` (verde, cómodo).

### Tablas de color
| Clase | Hex |
|---|---|
| `CarClassToBrushConverter.COLORS` | `Hypercar #FFD700`, `LMP2_ELMS #8A2BE2`, `LMP2 #00BFFF`, `LMP3 #32CD32`, `GTE #FF4500`, `GT3 #FF6347`; default `#FFFFFF`. |
| `IncidentTypeToBrushConverter.COLORS` | `Accident #FF4444`, `DNF #888888`, `PenaltyWarning #FFA500`, `OffTrack #FFD700`, `Spin #FF69B4`, `Contact #FF8C00`; default `#FFFFFF`. |
| `FinishStatusToBrushConverter.COLORS` | `Finished #32CD32`, `DNF #888888`, `DNQ #FF6347`, `DQ #FF0000`, `Accident #FF4444`; vacío → transparente, default `#FFFFFF`. |
| `PitStateToBrushConverter` | `True → #FFA500`, `False → #00000000`. |

## Constantes / config relevante
- Pesos de fuente de `BoolToFontWeightConverter`: `700` (bold) / `400` (normal).
- Umbrales de `GapToColorConverter`: `1.0`, `3.0`, `10.0` segundos.
- `QVariant` se importa en el módulo pero no se usa en el código actual.

## Notas para la reescritura
- Dependencias: PyQt6 (`QColor`, `QVariant`). Las clases de color devuelven
  `QColor`; en una reescritura basta con devolver strings HEX.
- Los conversores son puros (sin estado); trivial de portar a funciones libres.
- Los singletons de módulo se crean una sola vez al importar.

## Advertencias / puntos de riesgo
- Los nombres dicen "Brush" pero devuelven `QColor` (no `QBrush`) — nomenclatura
  heredada.
- Hay DOS paletas de color de clase en el sistema: esta (`CarClassToBrushConverter`)
  y la de `overlays/standings.py` + `overlays_web/app.js` (que difieren, p. ej.
  Hypercar `#FFD700` aquí vs `#ec4899` en overlays). Al reescribir, unificar en
  una única fuente de verdad.
- `StringEmptyToVisibilityConverter.convert` devuelve `True` para strings no
  vacías (ignora `None` sin validar).

→ Volver al [índice](README.md)