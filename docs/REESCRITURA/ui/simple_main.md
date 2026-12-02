# Main simple sin PyQt a nivel de módulo (`ui/simple_main.py`)

## Propósito
Una versión mínima/trampolín de `MainWindow` sin imports de PyQt6 a nivel de
módulo. Su objetivo es permitir cargar un ejecutable simple (p. ej. para pruebas
o builds que eviten resolver PyQt6 en import time) y crea una `MainWindow` vacía.

## Rol en el sistema
- Es una alternativa ligera a `main.py`; no se usa desde `main.py` ni desde
  `main_autonomous.py`. Está pensado como *smoke test* o plantilla de arranque.
- Se ejecuta únicamente cuando un proceso externo importe el módulo o cree la
  clase.
- Dependencias: loguru (nivel módulo), PyQt6 (import diferido dentro de las
  funciones).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `MainWindow` | `QMainWindow` vacía de 1400x900 con título "LMU Broadcasting - Python" y `showEvent` con log. |

Funciones de módulo: `get_qapplication()`, `get_main_window_class()`.

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `get_qapplication()` | Importa y devuelve (perezosamente) la clase `QApplication` de PyQt6. | — | Clase `QApplication` |
| `get_main_window_class()` | Importa PyQt6 widgets/core/gui, define la clase `MainWindow` y la devuelve. | — | Clase `MainWindow` |
| `MainWindow.__init__` | Título, geometría `(100, 100, 1400, 900)` y log. | — | — |
| `MainWindow.showEvent` | Log cuando se muestra la ventana. | `event` | — |

## Funciones esenciales (explicación detallada)

### `get_main_window_class()`
- **Qué hace**: construye `MainWindow` en una función para retrasar la importación
  de PyQt6 hasta la llamada.
- **Algoritmo/pasos**: importa `QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
  QSplitter, QFrame, QStatusBar, QMenuBar, QMenu, QMessageBox`, `Qt, QTimer,
  pyqtSignal, pyqtSlot, QObject` y `QColor, QFont, QAction`; define la clase; y la
  devuelve.
- **Efectos secundarios**: al final del módulo se ejecuta
  `MainWindow = get_main_window_class()` (construcción en tiempo de import),
  aunque los imports internos siguen siendo diferidos porque la clase hereda de
  `QMainWindow` que ya se importó en esa llamada.
- **Por qué es imprescindible**: es el único mecanismo de esta variante; sin él
  no existe ventana.

## Constantes / config relevante
- Título: `"LMU Broadcasting - Python"`.
- Geometría: `(100, 100, 1400, 900)` — idéntica a la de `main.py`.

## Notas para la reescritura
- La técnica de *lazy import* persigue que el módulo pueda cargarse sin PyQt6
  disponible (salvo cuando se llama a `get_main_window_class()`). En la práctica
  `MainWindow = get_main_window_class()` se ejecuta al importar, así que PyQt6 sí
  se resuelve en import time salvo que el módulo se use solo con `get_qapplication`.
- No hace absolutamente nada más (sin autopilots, sin servicios): es un esqueleto
  de arranque.

## Advertencias / puntos de riesgo
- Añade `..` a `sys.path` con `insert(0, ...)` — puede ensombrecer paquetes del
  sistema (si bien es un módulo de diagnóstico).
- La ventana creada no arranca servicios; integrarla en producción requeriría el
  código de `main.py`.

→ Volver al [índice](README.md)