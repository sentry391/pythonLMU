# FocusSignalEmitter (`core/focus_signal_emitter.py`)

## Propósito
Emisor de señales Qt para notificar cambios de foco (piloto enfocado) usando el
patrón de signals/slots de PyQt6. Expone una instancia singleton global para que
cualquier componente emita o escuche el cambio de piloto enfocado.

## Rol en el sistema
- **Qué lo consume**: los componentes de la UI/overlay y lógica que necesitan saber
  qué piloto está enfocado (p. ej. mostrar el nombre en pantalla).
- **Qué consume él**: solo `PyQt6.QtCore` (`pyqtSignal`, `QObject`).
- **Cuándo se ejecuta**: bajo demanda; el cambio de foco emite la signal
  `focus_changed` y los listeners Qt reaccionan en el hilo del event loop.
- **Dependencias importantes**: PyQt6 (indispensable; es la única dependencia).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `FocusSignalEmitter` | Subclase de `QObject` con la signal `focus_changed` |
| `focus_signal_emitter` | Instancia singleton a nivel de módulo |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `FocusSignalEmitter.focus_changed` | Signal PyQt6 que emite `str` (nombre del piloto) | — | — |

No hay métodos definidos: solo la signal de clase y la instancia módulo global
`focus_signal_emitter`.

## Funciones esenciales (explicación detallada)
- **Signal `focus_changed`**: definida como atributo de clase
  `focus_changed = pyqtSignal(str)`. Los consumidores la conectan con
  `.connect(callback)` y el sistema la emite con `.emit(nombre_piloto)`.
  - **Por qué es imprescindible**: es el único mecanismo de notificación de cambio
    de foco del sistema basado en Qt.
  - **Efectos secundarios**: ejecuta los slots conectados en el event loop de Qt
    (thread-safety gestionada por Qt si se emite desde otro hilo).
- **Singleton `focus_signal_emitter`**: instancia única creada en la importación del
  módulo; los componentes lo importan directamente para conectarse/emitir.
  - **Por qué es imprescindible**: sin él no habría punto común de conexión.

## Constantes / config relevante
| Constante | Valor | Significado |
|---|---|---|
| `focus_signal_emitter` | instancia única de `FocusSignalEmitter()` | Singleton del módulo |
| Tipo de la señal | `str` | Transporta el nombre del piloto enfocado |

## Notas para la reescritura
- Dependencia **exclusiva de PyQt6**: en otro lenguaje no hay equivalente directo;
  conviene reemplazar por el bus de eventos (`EventBus` con `FOCUS_CHANGED`) o por
  un patrón observer/Listener simple con `(event_name, payload)`.
- La instancia singleton se crea en el momento del import (como `event_bus.py` usa
  el patrón `__new__`, aquí es más simple: un objeto a nivel de módulo).
- En un sistema no-Qt, la señal `str` (nombre del piloto) debería mapearse al
  payload del evento `FOCUS_CHANGED` del `EventBus` si se unifica.

## Advertencias / puntos de riesgo
- Módulo trivially pequeño: no hay lógica, solo definición de signal + singleton.
- Si PyQt6 no está instalado, el `import` del módulo falla en cascada en quien lo
  importe (no hay try/except de fallback).
- La señal emite el **nombre** del piloto (string), no el `slot_id`; consumidores
  que necesiten el ID deben resolverlo aparte.

→ Volver al [índice](README.md)