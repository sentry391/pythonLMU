# Diálogo de estadísticas (`ui/dialogs.py`)

## Propósito
`StatsDialog` es un `QDialog` que muestra en tres pestañas las estadísticas de
aprendizaje del driver autopilot, del camera autopilot y del event bus. Se usa
desde `main.py` (botón `Stats`, menú `View` y atajo `Ctrl+L`) y se auto-refresca
cada 2 segundos mientras está abierto.

## Rol en el sistema
- Lo consume: `MainWindow._show_learning_stats()` (crea el diálogo con los dos
  autopilotos y ejecuta `dialog.exec()` modal).
- Se ejecuta bajo demanda, en el hilo principal de Qt, con un `QTimer` propio.
- Dependencias: PyQt6 (`QDialog`, `QTabWidget`, `QPlainTextEdit`,
  `QDialogButtonBox`, `QMessageBox`), loguru, y lecturas de `core.event_bus.EventBus`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `StatsDialog` | Diálogo modal de estadísticas con pestañas Driver / Camera / Event Bus. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `StatsDialog.__init__` | Guarda referencias a los autopilotos, construye UI y refresca por primera vez. | `driver_autopilot`, `camera_autopilot`, `parent=None` | — |
| `StatsDialog.setup_ui` | Crea el `QTabWidget` con 3 pestañas (cada una con `QPlainTextEdit` solo lectura, fuente `Courier New` 10), `QDialogButtonBox` (Ok + Reset) y `QTimer` de refresco de 2000 ms. | — | — |
| `StatsDialog.closeEvent` | Marca `_closed=True` y detiene el timer. | `event` | — |
| `StatsDialog.refresh_stats` | Si no está cerrado, refresca las 3 pestañas; captura excepciones con `logger.exception`. | — | — |
| `StatsDialog.refresh_driver_stats` | Muestra stats del driver AP (o mensaje si no tiene `get_learning_stats`). | — | — |
| `StatsDialog.refresh_camera_stats` | Muestra stats del camera AP. | — | — |
| `StatsDialog.refresh_event_stats` | Muestra stats e historia del `EventBus`. | — | — |
| `StatsDialog.reset_learning` | Confirma con `QMessageBox` y llama `reset_learning()` en ambos autopilotos; refresca. | — | — |

## Funciones esenciales (explicación detallada)

### `StatsDialog.refresh_driver_stats`
- **Qué hace**: pinta en la pestaña "Driver Autopilot" el texto formateado
  derivado de `driver_autopilot.get_learning_stats()`.
- **Algoritmo/pasos**: genera cabecera `DRIVER AUTOPILOT STATISTICS` y líneas con
  las claves: `total_decisions`, `ml_decisions`, `fallback_decisions`,
  `early_switches`, `overtakes_captured`, `avg_feedback` (formato `.2f`),
  `learning_enabled`, `is_trained`, `samples` y opcional `camera_samples`.
  Si el autopilot no expone `get_learning_stats`, muestra el mensaje
  "Learning statistics not available for this autopilot version."
- **Por qué es imprescindible**: es la vista principal de salud del aprendizaje.

### `StatsDialog.refresh_camera_stats`
- **Algoritmo/pasos**: igual estructura con cabecera `CAMERA AUTOPILOT
  STATISTICS`, claves: `total_decisions`, `ml_decisions`, `fallback_decisions`,
  `avg_feedback`, `evaluations_done`, `learning_enabled`, `is_trained`,
  `samples`.

### `StatsDialog.refresh_event_stats`
- **Qué hace**: consulta el singleton `EventBus()` (`get_stats()` y
  `get_event_history(10)`).
- **Algoritmo/pasos**: muestra `enabled`, `total_listeners`,
  `event_history_size`, y la tabla `listeners_by_type` ordenada; luego lista los
  últimos 10 eventos en orden reverso: `HH:MM:SS - event_type.value [source]`.
- **Por qué es imprescindible**: diagnostica el sistema de eventos interno.

### `StatsDialog.reset_learning`
- **Qué hace**: permite borrar el aprendizaje desde la UI.
- **Algoritmo/pasos**: pregunta por `QMessageBox.question` (Yes/No, default No);
  si acepta llama `reset_learning()` en el driver y en el camera AP (si lo
  tienen), refresca y muestra `QMessageBox.information`.

## Constantes / config relevante
- Ventana: título `"Learning Statistics"`, tamaño mínimo `600x500`.
- Timer de refresco: `2000 ms`.
- Historico de eventos mostrado: `10`.
- Fuente monospace: `QFont("Courier New", 10)`.

## Notas para la reescritura
- Dependencias: PyQt6, loguru, `core.event_bus.EventBus` (singleton por
  instanciación `EventBus()` - verificar patrón real en `core/event_bus.py`).
- El dialog es modal (`exec()`); en una app web equivaldría a un panel/modal con
  polling cada 2 s.
- El botón Reset y el de `main.py` (`_reset_ml_learning`) son rutas distintas al
  mismo objetivo.

## Advertencias / puntos de riesgo
- `refresh_event_stats` instancia `EventBus()` en cada refresco; depende de que
  `EventBus` sea un singleton o `get_stats`/`get_event_history` estén disponibles.
- `closeEvent` protege `hasattr(self, 'refresh_timer')`, pero `refresh_stats`
  no comprueba el timer, solo `_closed`.
- `QDialogButtonBox` con botón `Reset`: hay que comprobar que el botón exista
  antes de conectar (aquí se usa `button(...).clicked` directo).

→ Volver al [índice](README.md)