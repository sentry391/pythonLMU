# Overlay de estadísticas de aprendizaje (`overlays/learning.py`)

## Propósito
Panel flotante compacto que muestra en vivo las métricas de aprendizaje ML de
ambos autopilotos (driver y cámara). Es la versión Qt ligera del `StatsDialog`;
`main.py` lo puede abrir manualmente o auto-activarlo al arrancar el WebSocket
cuando el ML está disponible.

## Rol en el sistema
- Lo crea y controla `main.py` (`_toggle_learning_overlay` y auto-activación en
  `_init_websocket` cuando `ML_AVAILABLE and self._use_ml`); recibe
  `set_autopilots(driver_autopilot, camera_autopilot)`.
- Se refresca desde fuera con `refresh()` (lo llama `MainWindow._update_overlays`
  en cada tick de 500 ms si el overlay es visible); no tiene timer propio.
- Dependencias: PyQt6 (`QWidget, QLabel, QVBoxLayout, QHBoxLayout, QGridLayout,
  QFrame, Qt`), loguru.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `LearningStatsOverlayWindow` | Overlay Qt de estadísticas de aprendizaje en vivo. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `LearningStatsOverlayWindow.__init__` | Flags de ventana, geometría `(100, 350, 400, 280)`, UI sin autopilots. | `parent=None` | — |
| `mousePressEvent` / `mouseMoveEvent` / `mouseReleaseEvent` | Arrastre. | `event` | — |
| `set_autopilots` | Guarda los autopilotos y llama `_update_stats`. | `driver_autopilot`, `camera_autopilot` | — |
| `_setup_ui` | Grid: título "ML LEARNING" con indicador LIVE, barra de color, sección DRIVER (Decisions/ML/Fallback/Overtakes) y CAMERA (Decisions/ML/Fallback/Avg Feedback), pie "AUTONOMOUS MODE ACTIVE". | — | — |
| `_create_stat_label` | Crea un par (etiqueta gris, valor blanco monospace). | `label_text`, `value_text` | `tuple (label, value)` |
| `_update_stats` | Lee `get_learning_stats()` de ambos autopilots y rellena los labels. | — | — |
| `refresh` | Alias de `_update_stats`. | — | — |

## Funciones esenciales (explicación detallada)

### `_update_stats`
- **Qué hace**: vuelca las estadísticas en los widgets.
- **Algoritmo/pasos**: si falta algún autopilot → return. Driver
  (`driver_stats.get`, con defaults `0`): `total_decisions`, `ml_decisions`,
  `fallback_decisions`, `overtakes_captured`. Camera: `total_decisions`,
  `ml_decisions`, `fallback_decisions`, `avg_feedback` (formato `.2f`). Al
  completar, activa el indicador LIVE en verde `#00FF00`. Cualquier excepción se
  loguea con `logger.error`.
- **Por qué es imprescindible**: sin él no hay monitorización visual del
  aprendizaje.
- **Efectos secundarios**: es llamado por `MainWindow._update_overlays`; cuando
  la ventana no es visible no se invoca (guard en main.py).

## Constantes / config relevante
- Geometría `(100, 350, 400, 280)`.
- Estilo: fondo `#1a1a2e`, título verde `#00FF00`, DRIVER dorado `#FFD700`,
  CAMERA `#00BFFF`, valores blancos Consolas.
- El refresco externo viene de `main.py` (tick de 500 ms).

## Notas para la reescritura
- Dependencias mínimas: PyQt6, loguru, y lectura de `get_learning_stats()` de
  ambas clases de autopilot.
- Al contrario que `StatsDialog`, este overlay NO tiene timer interno: depende 100%
  del llamador externo (diferencia importante al portar).
- Estructuralmente es un dashboard; en web se reemplazaría por un overlay con
  polling de un endpoint de stats (no existe hoy en `/api/*`).

## Advertencias / puntos de riesgo
- `refresh()` no comprueba visibilidad; el guard lo pone `MainWindow`.
- Iguala el formato de stats (nombres de clave) al de `get_learning_stats` de los
  autopilots: si cambian las claves, el dashboard muestra `0`s silenciosamente.

→ Volver al [índice](README.md)