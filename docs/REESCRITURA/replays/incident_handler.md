# IncidentHandler (`replays/incident_handler.py`)

## Propósito
Gestiona la detección y **presentación** de incidentes en la UI: recoge los
incidentes emitidos por el autopiloto de piloto (vía callback `on_incident_detected`),
los encola, los muestra en el overlay de incidentes con botón de replay y dispara
los replays. También convierte impactos crudos de telemetría en incidentes.

## Rol en el sistema
- Lo consume `main` (MainWindow): lo crea y lo alimenta desde el flujo de
  telemetría/shared memory vía `handle_impact()`.
- Consume al autopiloto de piloto (`self.main._driver_autopilot.on_incident_detected`) para
  registrar su callback, el `AutoReplayManager` (`self.main._auto_replay_manager`) para
  disparar replay automático, el `ReplayHandler` (`self.main._replay_handler`) para replays
  instantáneos y los overlays (`IncidentsOverlayWindow`, `_banner_overlay`).
- Se ejecuta en el hilo principal de Qt: un `QTimer` a 500 ms vacía la cola.
- Depende de: PyQt6 (`QWidget`, `QHBoxLayout`, `QLabel`, `QPushButton`, `QTimer`),
  `loguru`, `overlays.incidents.IncidentsOverlayWindow`, `models.incident.Incident`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `IncidentHandler` | Gestor de cola de incidentes, UI, y disparo de replays. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `IncidentHandler.__init__(main_window)` | Guarda refs, crea historia y cola (`queue.Queue`), configura el procesador. | `main_window` | — |
| `IncidentHandler._setup_incident_queue_processor()` | Registra el callback `queue_incident` en el driver_autopilot y arranca un `QTimer` de 500 ms. | | `None` |
| `IncidentHandler._process_incident_queue()` | Vacía la cola en el hilo principal: `_on_incident_detected` + auto-replay si procede. | | `None` |
| `IncidentHandler.handle_impact(impact, skip_auto_replay=False)` | Convierte un impact crudo de telemetría en `Incident` y lo encola (thread-safe). | `impact, skip_auto_replay: bool` | `None` |
| `IncidentHandler._on_incident_detected(incident)` | Actualiza el CSV/widget del incidente en el overlay (label + botón R). | `incident` | `None` |
| `IncidentHandler._replay_incident(incident)` | Delega el replay instantáneo al `ReplayHandler`. | `incident` | `None` |
| `IncidentHandler._clear_incidents()` | Limpia historia y overlay. | | `None` |
| `IncidentHandler.get_incident_history()` | Copia de la lista de incidentes. | | `list` |
| `IncidentHandler.get_last_incident()` | Último incidente o `None`. | | `Optional` |

## Funciones esenciales (explicación detallada)

### `IncidentHandler._setup_incident_queue_processor()`
- **Qué hace**: conecta el autopiloto de piloto con la cola de incidentes.
- **Algoritmo/pasos**:
  1. Define `queue_incident(inc)`: `self._incident_queue.put_nowait(inc)`
     (silencioso ante `queue.Full`).
  2. Si el autopiloto tiene `on_incident_detected`:
     - `self.main._driver_autopilot.on_incident_detected(queue_incident)`.
     - Crea `QTimer(self.main)`, conecta `_process_incident_queue` a
       `timeout`, y `start(500)` ms.
- **Por qué es imprescindible**: el autopiloto funciona en otro hilo; sin el
  QTimer la UI no procesaría incidentes de forma segura.

### `IncidentHandler._process_incident_queue()`
- **Qué hace**: drena la cola en el hilo principal.
- **Algoritmo/pasos**:
  1. `while True`: `self._incident_queue.get_nowait()`; ante `queue.Empty` sale.
  2. Llama `_on_incident_detected(incident)`.
  3. Si `incident.incident_type.value in self.REPLAY_WORTHY_TYPES` (solo
     `"Accident"`) **y** no tiene `_skip_auto_replay`:
     - si `self.main._auto_replay_manager` existe y `is_active`, y
       `not is_replay_in_progress` → `on_incident_detected(incident)`.
- **Por qué es imprescindible**: es el filtro final de qué incidentes van al
  auto-replay (solo accidentes, no spins/contactos/gaps/coches parados).
- **Efectos secundarios**: actualiza UI; puede encolar en `AutoReplayManager`.

### `IncidentHandler.handle_impact(impact, skip_auto_replay=False)`
- **Qué hace**: convierte un impacto crudo (de shared memory) en un `Incident`
  de tipo ACCIDENT y lo encola (llamable desde el hilo de telemetría).
- **Algoritmo/pasos**:
  1. `slot_id = getattr(impact, 'slot_id', 0)`.
  2. `car = self.main._race_data.get_car_by_slot(slot_id)` si `slot_id > 0`.
  3. `event_time = getattr(impact, 'race_time', 0.0)`; si ≤ 0 usa
     `session.current_event_time`.
  4. Crea `Incident(incident_type=IncidentType.ACCIDENT, driver_name=...,
     slot_id, car_class=..., description=f"Impacto detectado por telemetría
     (mag {impact.magnitude:.2f})", magnitude, event_time, offset_seconds=3,
     lap, track_position)`. (Los nombres de campos dependen de
     `models/incident.py`.)
  5. Marca `incident._skip_auto_replay = skip_auto_replay` (los impactos ya
     manejados por el replay instantáneo no deben duplicarse en el automático).
  6. `put_nowait`.
- **Por qué es imprescindible**: conecta la detección de impacto del lector de
  memoria compartida con la UI y los replays.
- **Efectos secundarios**: encola; loguea errores con `logger.error`.

### `IncidentHandler._on_incident_detected(incident)`
- **Qué hace**: muestra el incidente en el UI.
- **Algoritmo/pasos**:
  1. `self._incident_history.append(incident)`.
  2. Crea un `QWidget` estilizado (`#1a1a2e`) con un layout horizontal:
     - `info_label`: `"ALERT {type}: {driver} [#{slot}][@t={event_time-offset}s]"`.
     - botón `"R"` verde que conecta `clicked` → `_replay_incident(incident)`.
  3. Asegura `self.main._incidents_overlay` existe y `add_incident_widget`.
  4. Si no es visible, lo muestra y actualiza `_btn_incidents_overlay`.
  5. Si `_banner_overlay.visible` → `show_incident(incident)`.
  6. Log info con tipo/slot/driver/event_time.
- **Por qué es imprescindible**: sin él los incidentes no aparecerían en la
  interfaz de broadcast.
- **Efectos secundarios**: crea widgets Qt, muestra overlays, toca botones.

### `IncidentHandler._replay_incident(incident)`
- Usa `self.main._replay_handler._replay_incident(incident)`; si no existe lo
  crea (`ReplayHandler(self.main)`). Luego delega.

## Constantes / config relevante
- `REPLAY_WORTHY_TYPES = {"Accident"}`: solo accidentes reales (impacto físico).
- QTimer de cola: `500` ms.
- `offset_seconds=3` para impactos crudos (evento en `event_time - 3`).

## Notas para la reescritura
- Biblioteca clave: **PyQt6** (widgets y QTimer). La cola es `queue.Queue` estándar.
- Cruce de hilos: el hilo de telemetría solo hace `put_nowait`; todo el UI se
  procesa en el hilo principal vía QTimer. En otros lenguajes usar un
  `dispatcher`/event-loop del framework.
- Depende del modelo `models/incident.py` (campo `type_str` para mostrar "Accident").

## Advertencias / puntos de riesgo
- `queue.Queue` sin límite: ante picos de incidentes la cola puede crecer sin
  control (solo `queue.Full` se captura si el Queue tuviera maxsize, pero aquí
  no se pasa).
- El callback del autopiloto se conecta solo si `hasattr(...,
  'on_incident_detected')`; si no, `_incident_timer` queda `None`.
- `incident.incident_type.value in REPLAY_WORTHY_TYPES` compara el valor del
  enum contra el string "Accident" (asume `models/incident.py` usa strings como
  valores de enum).
- El botón del overlay usa un lambda con `inc=incident` (captura correcta).
- El marco accede a atributos internos de `main` (`_incidents_overlay`,
  `_banner_overlay`, `_race_data`, `_client`) — acoplamiento fuerte con
  `main_window`.

→ Volver al [índice](README.md)