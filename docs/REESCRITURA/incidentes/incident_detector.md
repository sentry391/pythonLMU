# IncidentDetector (`incidents/incident_detector.py`)

## Propósito
Orquestador maestro de la detección de incidentes. Es la única puerta de entrada
al motor: activa el pipeline solo cuando la fase del juego es bandera verde
(`GameState.game_phase == 5`), resetea todo el estado en la transición, alimenta
los 9 detectores con cada frame, agrupa los hallazgos y los pasa por el
clasificador. Es un *port* del `broadcast/IncidentDetector.h/cpp` original de C++.

## Rol en el sistema
- Lo consume quien tenga el `GameState` por frame de telemetría
  (`GameState.game_phase`, `GameState.drivers`, `GameState.slot_resets`); se
  invoca vía `analyze(state)`.
- El resto del módulo `incidents` genera un único incidente público conceptual:
  `ACCIDENT` (ver `classifier.py`).
- No tiene hilo propio: se ejecuta bajo demanda por cada frame de shared memory.
- Depende de: `config` (como `C`), `CarHistory`/`Snapshot`,
  `IncidentClassifier`, los 9 detectores, `MultiCarDetector`,
  `IncidentScoreEngine`, `GameState`/`Incident`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `IncidentDetector` | Máquina de estado de fase + bucle de detección + pipeline completo. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `IncidentDetector.__init__()` | Crea historia por coche, instancia clasificador, score engine y multi-car, y registra los 9 detectores. | — | — |
| `IncidentDetector.set_min_incident_interval(seconds)` | Fija el intervalo mínimo entre detecciones por coche (usado internamente por `SuddenStopDetector`, que se crea con `min_interval` propio, no con este setter). | `seconds: float` | `None` |
| `IncidentDetector.get_min_incident_interval()` | Devuelve el intervalo mínimo actual (`_min_interval`, inicial 5.0). | | `float` |
| `IncidentDetector.add_detector(detector)` | Añade un detector adicional a la lista. | `detector` | `None` |
| `IncidentDetector._reset_detection_state()` | Limpia historias, resetea todos los detectores y el clasificador y reinicia el contador de IDs. | | `None` |
| `IncidentDetector.analyze(state)` | Función principal por frame: gate de bandera verde, reseteos por cambio de slot, ejecuta detectores, clasifica, agrupa multi-coche, asigna prioridad de replay e IDs. | `state: GameState` | `List[Incident]` |

## Funciones esenciales (explicación detallada)

### `IncidentDetector.analyze(state)`
- **Qué hace**: procesa un frame completo y devuelve los incidentes emitidos.
- **Algoritmo/pasos**:
  1. Guarda `self._game_time = state.game_time`.
  2. Detecta la transición a verde: `entered_green` es verdadero si la fase
     anterior no era verde y la actual sí (`_last_phase != C.GREEN_FLAG_PHASE and phase == C.GREEN_FLAG_PHASE`, con `GREEN_FLAG_PHASE = 5`).
  3. Primer frame (`_first_call`): si no se está en verde, guarda la fase,
     loguea `DISABLED - Session not green` y devuelve `[]`.
  4. Si entró en verde: llama a `_reset_detection_state()` (limpiar todo),
     marca `_grace_frame = True` y loguea `ENABLED - Green flag` y el reseteo.
  5. Si se salió de verde (antes estaba en verde y ahora no): guarda la fase,
     loguea `DISABLED - Green flag lost` y devuelve `[]`.
  6. Si la fase actual no es verde devuelve `[]`. En verde guarda `_last_phase`.
  7. Para cada `slot_id` en `state.slot_resets`: borra la historia del slot,
     resetea el clasificador para ese driver y todos los detectores con
     `reset_driver(slot_id)`.
  8. Consume `_grace_frame` (lo pone a `False`).
  9. Para cada driver en `state.drivers`:
     - Toma/crea su `CarHistory` en `_history`.
     - Añade un `Snapshot(state.game_time, d.speed, d.position, d.gap_leader)`.
       Si hay más de 20 snapshots, elimina el más antiguo (`pop(0)`).
     - Ejecuta los 9 detectores `det.detect(d.id, d, hist, state)`; si alguno
       devuelve un incidente lo añade a `raw`.
     - Actualiza los campos `last_*` de la historia (posición, gaps, velocidad,
       vueltas, distancia de pista, status, penalizaciones, banderas).
  10. **Frame de gracia**: si `grace_frame` es verdadero devuelve `[]` SIN pasar
      por el clasificador. El frame de gracia siembra referencias e histéresis de
      los detectores pero no toca el clasificador (evita suprimir un accidente
      real en el primer frame de carrera, p. ej. un accidente en la curva 1).
  11. `incidents = self._classifier.process(raw, state)`.
  12. `incidents = self._multi_car.group(incidents)`.
  13. Para cada incidente calcula `inc.replay_priority = IncidentScoreEngine.severity_to_priority(inc.type, inc.severity, bool(inc.involved_drivers))`.
  14. Ordena por `game_time`.
  15. Asigna IDs secuenciales `_next_id` e incrementa.
  16. Devuelve la lista de incidentes finales.
- **Por qué es imprescindible**: es el único punto que encadena detección →
  clasificación → agrupación → scoring. Sin él el pipeline no existe.
- **Efectos secundarios**: el estado interno (`_history`, historias de
  detectores) muta frame a frame; loguea transiciones de fase a `info`; resetea
  toda la memoria en cada entrada a bandera verde.

### `IncidentDetector.__init__()`
- **Qué hace**: construye el detector y registra la lista de detectores en orden.
- **Algoritmo/pasos**:
  1. Inicializa `_history` (dict vacío `int -> CarHistory`), `_detectors = []`,
     `_min_interval = 5.0`, `_next_id = 1`, `_game_time = 0.0`,
     `_last_phase = -1`, `_first_call = True`, `_grace_frame = False`.
  2. Crea el clasificador, el score engine y el `MultiCarDetector`.
  3. Registra los detectores en este orden:
     `ImpactDetector, ContactDetector, SurfaceDetector, SuddenStopDetector,
     SpinDetector, DamageDetector, StoppedDetector, MechanicalDetector,
     WheelLockDetector`.
- **Por qué es imprescindible**: sin la lista de detectores `analyze` no detecta
  nada.
- **Efectos secundarios**: ninguno además de la creación de objetos.

## Constantes / config relevante
- `C.GREEN_FLAG_PHASE = 5` (fase que abre el motor).
- Ventana de snapshots por coche: 20.
- `_min_interval` inicial: `5.0` (ver `SuddenStopDetector`, que recibe su propio
  `min_interval` por constructor).

## Notas para la reescritura
- Solo dependencias del paquete `incidents` y `logging` de la stdlib; no usa
  librerías externas.
- El orden de los detectores importa para la semántica (el pipeline de detección
  es lineal por cursor).
- El *frame de gracia* es un detalle de diseño sutil: los detectores reciben el
  frame (siembran estado) pero el clasificador no (no emite).

## Advertencias / puntos de riesgo
- Límite duro de 20 snapshots por coche (`len(hist.snapshots) > 20`).
- El reseteo completo en la transición a verde es destructivo: no hay persistencia
  de historias entre sesiones.
- `_grace_frame` solo marca el frame inmediatamente posterior a la entrada en
  verde; cualquier otra fase con `entered_green` falso mantiene estado.
- Los IDs de incidente se reasignan a partir de 1 en cada reset (`_next_id = 1`).

→ Volver al [índice](README.md)