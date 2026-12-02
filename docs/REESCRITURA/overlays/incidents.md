# Overlay de incidentes (`overlays/incidents.py`)

## Propósito
Ventana flotante que lista los incidentes detectados durante la emisión. No genera
los incidentes por sí misma: recibe widgets ya construidos (`add_incident_widget`)
y los ordena insertando los nuevos arriba, con botón "Clear" para vaciarla.

## Rol en el sistema
- Lo crea y controla `main.py` (`_toggle_incidents_overlay`). Los widgets se
  añaden desde el pipeline de incidentes de `replays/incident_handler.py` (que
  `main.py` conecta con `_incident_handler.handle_impact`).
- Se ejecuta en el hilo principal Qt (event-driven, sin timer propio).
- Dependencias: solo PyQt6 (`QWidget, QLabel, QPushButton, QVBoxLayout,
  QHBoxLayout, QScrollArea, QFrame, Qt`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `IncidentsOverlayWindow` | Ventana de incidentes con lista vertical y botón Clear. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `IncidentsOverlayWindow.__init__` | Flags de ventana, geometría `(100, 300, 480, 400)`, UI. | `parent=None` | — |
| `mousePressEvent` / `mouseMoveEvent` / `mouseReleaseEvent` | Arrastre. | `event` | — |
| `_setup_ui` | Contenedor oscuro, cabecera "INCIDENTS" + botón Clear, `QScrollArea` con layout vertical de widgets (con `addStretch` al final). | — | — |
| `_on_clear` | Conectado al botón Clear → `clear_incidents`. | — | — |
| `clear_incidents` | Elimina todos los widgets excepto el stretch final. | — | — |
| `add_incident_widget` | Inserta un widget al principio de la lista. | `widget` | — |

## Funciones esenciales (explicación detallada)

### `add_incident_widget`
- **Qué hace**: añade un widget de incidente en la parte superior.
- **Algoritmo/pasos**: `self._incidents_container_layout.insertWidget(0, widget)`.
  El `addStretch()` (siempre al final del layout) mantiene los incidentes arriba y
  el scroll en su sitio.
- **Por qué es imprescindible**: es la única vía de entrada de datos del overlay.

### `clear_incidents`
- **Qué hace**: vacía la lista.
- **Algoritmo/pasos**: mientras `count() > 1`, saca el item 0 y llama
  `widget.deleteLater()`; conserva el stretch final.
- **Por qué es imprescindible**: permite limpiar el histórico visual sin recrear
  la ventana.
- **Nota**: esta ventana NO guarda su propio histórico; la fuente de datos real es
  `incident_handler._incident_history` (ver `main.py`).

## Constantes / config relevante
- Geometría `(100, 300, 480, 400)`.
- Estilo: contenedor `#1a1a2e` con borde `#333355`, título rojo `#FF4444`.
- `_incidents_container_layout.addStretch()` como último elemento invariante.

## Notas para la reescritura
- Es el overlay Qt más simple: sin timers, sin fuentes de datos propias. En una
  versión web equivaldría a una lista que consume `/api/events` con los mismos
  colores por tipo (Accident `#DC143C`, Spin `#FF6B35`, OffTrack `#FFAA00`).
- La construcción de cada widget de incidente vive fuera de este módulo (en
  `incident_handler`); aquí solo se insertan widgets arbitrarios.

## Advertencias / puntos de riesgo
- `clear_incidents` asume que el último item es el stretch (índice `count()-1`);
  si se añadieran elementos tras el stretch, se borraría mal.
- Depende de que `incident_handler` llame a `add_incident_widget`; sin esa
  conexión externa la ventana queda vacía.

→ Volver al [índice](README.md)