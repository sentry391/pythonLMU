# Tema profesional (`themes/professional_theme.py`)

## Propósito
Genera la hoja de estilos global (QSS) y estilos puntuales de PyQt6 para toda la
aplicación. Define 3 paletas de color (dark, classic, f1) y métodos de clase que
devolvían CSS para botones, tarjetas, tablas, checkboxes, inputs, labels e
indicadores de estado.

## Rol en el sistema
- Lo consume `main.py`: `ProfessionalTheme.create_global_stylesheet(theme_name)`
  donde `theme_name = os.getenv("LMU_THEME", "dark")`; el QSS se aplica con
  `app.setStyleSheet(...)` a toda la app.
- Se ejecuta una sola vez al arranque (construcción de la string QSS).
- Dependencias: PyQt6 (`QColor` de `QtGui`, `Qt` de `QtCore`). No usa widgets.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ProfessionalTheme` | Fábrica de estilos: paletas + generadores de QSS (clases de método). |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ProfessionalTheme.__init__` | Resuelve la paleta por nombre y la convierte a HEX. | `name='dark'` | — |
| `ProfessionalTheme.create_global_stylesheet` | QSS global completo de la app. | `theme_name='dark'` | `str` (QSS) |
| `ProfessionalTheme.create_button_style` | Estilo para un botón. | `button_type='default'`, `checked=False` | `str` |
| `ProfessionalTheme.create_card_style` | Estilo de tarjeta/panel. | `corner_radius=12`, `border_color=None` | `str` |
| `ProfessionalTheme.create_header_style` | Estilo de cabecera (`QGroupBox`). | — | `str` |
| `ProfessionalTheme.create_table_style` | Estilo de tabla. | — | `str` |
| `ProfessionalTheme.create_checkbox_style` | Estilo de checkbox. | — | `str` |
| `ProfessionalTheme.create_input_style` | Estilo de combobox/lineedit. | — | `str` |
| `ProfessionalTheme.create_label_style` | Estilo de label. | `text_color='white'`, `font_size=12`, `bold=False` | `str` |
| `ProfessionalTheme.create_status_indicator_style` | Indicador de estado (conectado/desconectado). | `connected=True` | `str` |

## Constantes / config relevante
### Paletas (dict de `QColor`)
| Clave | dark | classic | f1 |
|---|---|---|---|
| `primary` | `#1a1a2e` | `#003366` | `#000000` |
| `secondary` | `#16213e` | `#005b96` | `#1a1a1a` |
| `accent` | `#e94560` | `#ff6600` | `#e10600` |
| `success` | `#00d97e` | `#009933` | `#00ff00` |
| `warning` | `#ff9f1c` | `#ff9900` | `#ffcc00` |
| `danger` | `#ff3838` | `#cc0000` | `#ff0000` |
| `info` | `#00d2d3` | `#6699cc` | `#00ccff` |

- `PALETTES = {'dark':..., 'classic':..., 'f1':...}`; `__init__` usa `name()` para
  convertir `QColor` a HEX (`#rrggbb`).
- Selección del tema: variable de entorno `LMU_THEME` (default `"dark"`).

### `create_global_stylesheet` — bloques QSS
QMainWindow/QWidget (fondo primary, fuente Barlow Condensed 12 bold), QFrame
(cards `secondary` + radio 8), `#filter_frame`/`#candidates_frame` transparentes,
QGroupBox (título acento), QPushButton (+ hover/pressed/checked/disabled, y
variantes `#btn_feedback_good`/`#btn_feedback_bad`), QTableWidget + QHeaderView
(selección acento), QCheckBox (filtro de clases), QComboBox (+ flecha custom en
CSS), QLabel (+ `#title_label`, `#candidates_label`), QStatusBar, scrollbars
(vertical/horizontal con `::add-line`/`::sub-line` anuladas), QSplitter::handle,
QSpinBox (flechas custom), QMenuBar/QMenu, QToolTip.

## Funciones esenciales (explicación detallada)

### `create_global_stylesheet(theme_name)`
- **Qué hace**: construye la hoja global interpolando los colores de la paleta.
- **Algoritmo/pasos**: `theme = cls(theme_name)`; desempaca `p` (HEX) en
  variables; devuelve un `f"""..."""` QSS con los bloques listados. Usa sufijos
  de alpha en HEX (p. ej. `{accent}40`, `{accent}80`, `{accent}30`) que en QSS
  significan transparencia (color HEX de 8 dígitos `#RRGGBBAA`).
- **Por qué es imprescindible**: es el único punto que da identidad visual
  completa a la app (fuente, colores, estados).
- **Efectos secundarios**: ninguno (solo string); se aplica en `main()`.

### `create_button_style(button_type, checked)`
- **Algoritmo/pasos**: elige color base según `button_type` (`success`→`#00d97e`,
  `danger`→`#ff3838`, `primary`→accent, resto→secondary). Si `checked`, fondo con
  alpha `30` y borde de color; si no, estilo neutro con hover.
- **Por qué es imprescindible**: los toggles de la UI (DAP/CAP/ML...) dependen del
  estado `:checked` para mostrarse activos.

## Notas para la reescritura
- Dependencias: PyQt6 únicamente (`QColor`, `Qt`). El QSS es casi CSS; portar a
  otros toolkits (Qt/C++, C#) requiere traducir selectores `QWidget#objectName`.
- La paleta `f1` coincide con colores de F1 TV (negro + rojo `#e10600`).
- `Qt` se importa pero no se usa directamente en el código actual (solo `QColor`).

## Advertencias / puntos de riesgo
- Uso de color HEX de 8 dígitos (`accent40`) — algunos toolkits no lo soportan;
  verificar soporte de alpha en QSS del destino.
- `create_button_style`/`create_card_style`/etc. usan SIEMPRE la paleta `dark`
  (ignoran `self.name`); solo `create_global_stylesheet` respeta la paleta elegida.
- Los objectNames (`#btn_feedback_good`, `#btn_feedback_bad`, `#title_label`,
  `#candidates_label`) deben existir en los widgets o el QSS se ignora.
- Tipografía: "Barlow Condensed" no se empaqueta; si falta, Qt cae a las
  alternativas ("Segoe UI", Arial).

→ Volver al [índice](README.md)