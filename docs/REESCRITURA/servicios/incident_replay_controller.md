# Controlador de replays de incidentes (`services/incident_replay_controller.py`)

## Propósito
Ejecuta secuencias de replay automáticas para incidentes usando la **API REST** de
LMU. Cuando se detecta un incidente, pausa los autopilotos, activa el modo replay,
salta a 3 s antes del incidente, enfoca el coche implicado, espera 10 s y vuelve a
modo live.

## Rol en el sistema
- Lo consumen quienes detectan incidentes (incident engine / UI): le pasan un
  `IncidentData` (o un modelo `Incident` vía `create_incident_from_incident_model`).
- Consume `LmuClient` (REST: `is_replay_active`, `toggle_replay_active`,
  `set_replay_time`, `focus_driver`) y, opcionalmente, los autopilotos
  (`DriverAutopilot`, `CameraAutopilot`) para pausarlos/reaunarlos.
- Se ejecuta bajo demanda, de forma **síncrona y bloqueante** (usa `time.sleep`),
  invocado desde el hilo que detecta el incidente.
- Dependencias: `asyncio` (importado, sin uso real), `time`, `dataclasses`,
  `loguru`, `LmuClient`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `IncidentData` (dataclass) | Datos mínimos del incidente: `timestamp`, `car_id`, `slot_id`, `car_class`, `driver_name`. |
| `IncidentReplayController` | Orquesta la secuencia de replay vía REST. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `IncidentReplayController.__init__(lmu_client, driver_autopilot=None, camera_autopilot=None)` | Guarda referencias y `_is_replaying=False`. | `LmuClient, optional, optional` | — |
| `is_replaying` (property) | Estado de secuencia en curso. | — | `bool` |
| `start_replay(incident)` | Ejecuta la secuencia completa. | `IncidentData` | `bool` |
| `_step1_pause_autopilots()` | Pausa autopilotos (`._active = False`). | — | — |
| `_step1_resume_autopilots()` | Reanuda autopilotos (según su estado previo). | — | — |
| `_step2_check_and_toggle_replay()` | Comprueba el modo y activa replay si hace falta. | — | `bool` (`True` si ya estaba en replay) |
| `_step5_jump_to_time(timestamp)` | Salta a `timestamp - 3` segundos. | `float` | — |
| `_step6_focus_car(slot_id)` | Enfoca el coche del slot. | `int` | — |
| `_step7_wait_replay(seconds)` | Espera bloqueante. | `int` | — |
| `_step8_return_to_live(was_in_replay)` | Vuelve a modo live. | `bool` | — |
| `_step9_verify_live_mode()` | Verifica que se salió del replay. | — | — |
| `create_incident_from_incident_model(incident_model)` (módulo) | Convierte un modelo de incidente a `IncidentData`. | `Incident` | `Optional[IncidentData]` |

## Funciones esenciales (explicación detallada)

### `start_replay(incident)` — secuencia principal
- **Qué hace**: todo el viaje réplica→live, con protección de reentrada.
- **Algoritmo/pasos**:
  1. Si `_is_replaying` → warning "Replay already in progress" → `False`.
  2. Si `not incident` → warning → `False`.
  3. `_is_replaying = True`.
  4. `logger.info` con coche/hora.
  5. `_step1_pause_autopilots()`.
  6. `was_in_replay = _step2_check_and_toggle_replay()`.
  7. `_step5_jump_to_time(incident.timestamp)`.
  8. `_step6_focus_car(incident.slot_id)`.
  9. `_step7_wait_replay(10)`.
  10. `_step8_return_to_live(was_in_replay)`.
  11. `_step9_verify_live_mode()`.
  12. Devuelve `True`.
  13. Excepción → log error → `False`. `finally`: `_is_replaying = False` y
      `_step1_resume_autopilots()`.
- **Por qué es imprescindible**: es el controlador completo del replay automático.
- **Efectos secundarios**: llama a los métodos REST del cliente, pausa/reanuda
  autopilotos mutando su atributo `_active`, y bloquea el hilo ~11 s con sleeps.

### `_step1_pause_autopilots()` / `_step1_resume_autopilots()`
- **Qué hace**: congelan la dirección autónoma.
- **Algoritmo/pasos (pausa)**:
  - Si `driver_autopilot` existe y tiene atributo `_active`: guarda el estado en
    `_driver_autopilot_was_active` (con fallback de `getattr(self, ...)`),
    y si estaba activo pone `self._driver_autopilot._active = False`.
  - Ídem con `camera_autopilot` → `_camera_autopilot_was_active`.
- **Algoritmo/pasos (resume)**: si existía y `was_active` era `True`, restaura
  `._active = True`.
- **Por qué es imprescindible**: sin pausar, los autopilotos seguirían moviendo la
  cámara durante el replay y se pisotearían entre sí.
- **Efectos secundarios**: muta `._active` de los autopilotos directamente (acceso
  a atributo "privado").

### `_step2_check_and_toggle_replay()`
- **Qué hace**: elige el modo correcto.
- **Algoritmo/pasos**:
  - `is_active = client.is_replay_active()`; si `True` → log y devuelve `True`.
  - Si `False` → `client.toggle_replay_active()`; si falla → log error; devuelve `False`.
- **Por qué es imprescindible**: recordar si ya estábamos en replay es lo que
  permite revertir después.

### `_step5_jump_to_time(timestamp)`
- **Algoritmo**: `target_time = max(timestamp - 3.0, 0.0)` (salta a 3 s ANTES del
  incidente, nunca negativo); `client.set_replay_time(target_time)`; si falla → log
  error. Nótese el salto de numeración del código (no hay pasos 3, 4).

### `_step7_wait_replay(seconds)` / `_step8_return_to_live(was_in_replay)` / `_step9_verify_live_mode()`
- `wait`: `time.sleep(seconds)` bloqueante (10 s en `start_replay`).
- `return_to_live`: si `was_in_replay` → "Was already in replay, toggling back";
  si no → "Returning to live mode". AMBOS ramas llaman `client.toggle_replay_active()`.
- `verify`: `is_replay_active()`; si aún activo → warning "Still in replay mode";
  si no → info "Confirmed: back in live mode".

### `create_incident_from_incident_model(incident_model)` (función de módulo)
- **Qué hace**: adaptador de modelos.
- **Algoritmo/pasos**:
  1. `timestamp = 0.0`; si el modelo tiene `timestamp` no nulo: si es datetime-like
     (`hasattr(timestamp, 'timestamp')`) lo convierte con `.timestamp()`, si no,
     `float(...)`.
  2. Si el modelo tiene `track_position`: busca `_session_info` en el modelo y si
     existe usa `session_info.current_event_time - incident_model.track_position`
     como timestamp (el momento del incidente en el tiempo de la carrera).
  3. Construye `IncidentData(timestamp, car_id=getattr(slot_id,0), slot_id=...,
     car_class=getattr(...,'') , driver_name=getattr(...,''))`.
  4. Excepción → log error → `None`.
- **Por qué es imprescindible**: es la interfaz entre el incident engine y este
  controlador.

## Constantes / config relevante
- Margen de retroceso del replay: `3.0` s.
- Duración de espera del replay: `10` s.
- Umbral de reentrada: `_is_replaying`.

## Notas para la reescritura
- **Sincronía y bloqueo**: `time.sleep` detiene el hilo ~11 s por secuencia. En una
  reescritura con event loop (async), convertir `_step7_wait_replay` en
  `await asyncio.sleep` y la secuencia entera en corutina evitaría bloquear la UI.
- No usa `asyncio` realmente pese a importarlo.
- Los nombres `_step1_*`, `_step2_*`, `_step5_*`... reflejan restos de una
  refactorización de un esquema de pasos previo (faltan pasos 3 y 4).
- En otros lenguajes: `Task` con una máquina de estados secuencial.

## Advertencias / puntos de riesgo
- **Acceso al atributo "privado" `._active`** de los autopilotos: frágil si esos
  atributos se renombran. Además, para que la pausa funcione, los autopilotos
  deben tener el atributo `_active`; si no, `hasattr` lo detecta y se salta.
- `_step8_return_to_live` llama `toggle_replay_active()` en las dos ramas (toggle),
  de modo que si NO estábamos en replay, el toggle de "volver a live" en realidad
  PRIMERO lo pone en replay (porque `_step2` ya lo activó) y este segundo toggle lo
  desactiva: funciona por el doble toggle, pero es frágil (depende del orden).
- Si `set_replay_time` falla, la secuencia continúa igualmente (solo loguea error).
- `create_incident_from_incident_model` usa `getattr(incident_model, '_session_info', None)`
  (atributo privado del modelo de incidentes).
- La secuencia completa es bloqueante; `start_replay` no es reentrante
  (`_is_replaying`), pero llamadas con `incident=False` (0/falsa) se descartan.

→ Volver al [índice](README.md)