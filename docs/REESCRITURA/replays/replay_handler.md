# ReplayHandler (`replays/replay_handler.py`)

## Propósito
Gestiona toda la funcionalidad de replay (instantáneo, de prueba y de incidente),
separando los replays de la UI principal. Orquesta secuencias en pasos mediante
`QTimer.singleShot`: activar modo replay, buscar tiempo, enfocar piloto, cambiar
cámara, esperar, y volver a live. Es la implementación que invoca el `LmuClient`
REST real de LMU.

## Rol en el sistema
- Lo consume `MainWindow` (`self.main`) y `IncidentHandler` (`_replay_incident`).
- Consume `self.main._client` (`LmuClient`) mediante llamadas REST, y los
  autopilotos de piloto/cámara para pausarlos/reanudarlos durante el replay.
- Se ejecuta en el hilo principal de Qt; usa `ReplaySignals` (pyqtSignal) para
  despachar llamadas al hilo principal desde otros hilos.
- Depende de: PyQt6 (`QTimer`, `QObject`, `pyqtSignal`), `loguru`,
  `LmuClient` (REST), `RaceDataService`, autopilotos.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ReplaySignals(QObject)` | Puente Qt seguro: señal que ejecuta `func()` en el hilo principal. |
| `ReplayHandler` | Secuencias de replay por pasos (instantáneo, test, incidente). |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ReplaySignals.signal` | Señal `pyqtSignal(object)` para invocar una función en hilo principal. | — | — |
| `ReplaySignals._handle_call(func)` | Ejecuta `func()` y loguea errores. | `func` | `None` |
| `ReplayHandler.__init__(main_window)` | Guarda el main, timers, states dict para instant/test/incident. | `main_window` | — |
| `ReplayHandler._dispatch_to_main_thread(func, delay_ms=0)` | Despacha `func` al hilo principal (con o sin retardo). | `func: Callable, delay_ms: int` | `None` |
| `ReplayHandler.__del__()` | Llama `_limpiar_todos_temporizadores`. | | `None` |
| `ReplayHandler._restart_autopilots(driver_ap_was_active, camera_ap_was_active)` | Reanuda los autopilotos si estaban activos antes del replay. | `bool, bool` | `None` |
| `ReplayHandler._limpiar_todos_temporizadores()` | Detiene `_impact_replay_focus_timer`, `_test_replay_focus_timer`, `_replay_focus_timer` y los pone a `None`. | | `None` |
| `ReplayHandler._stop_impact_replay_timer()` | Detiene timer de foco del replay instantáneo. | | `None` |
| `ReplayHandler._stop_test_replay_timer()` | Detiene timer de foco del test. | | `None` |
| `ReplayHandler._stop_incident_replay_timer()` | Detiene timer de foco del replay de incidente. | | `None` |
| `ReplayHandler._refresh_focus_during_replay(slot_id, driver_name)` | Refuerza el foco cada segundo comprobando que el coche siga en pista. | `slot_id: int, driver_name: str` | `None` |
| `ReplayHandler._validar_config_replay(target_time, slot_id, replay_type="unknown")` | Valida target_time ≥ 0, slot_id ≥ 0 y avisa si `target_time > MAX_REPLAY_SECONDS`. | `float, int, str` | `bool` |
| `ReplayHandler._volver_a_live_en_error(driver_ap_was_active, camera_ap_was_active, mensaje="Error")` | Recuperación: limpia timers, sale de replay si activo, reanuda autopilotos, muestra mensaje. | `bool, bool, str` | `None` |
| `ReplayHandler._trigger_instant_replay(impact)` | Replay instantáneo tras un impacto (método público, llamado desde main_window). | `impact` | `None` |
| `ReplayHandler._replay_step2_instant(target_time, slot_id, driver_name, driver_ap_was_active, camera_ap_was_active, offset_seconds)` | Paso 2: verifica replay activo, set_replay_time, focus y arranca timer de refuerzo. | | `None` |
| `ReplayHandler._replay_step3_instant(slot_id, driver_ap_was_active, camera_ap_was_active)` | Paso 3: cambia a cámara `"CIRCUITO"` y espera `REPLAY_DURATION_MS`. | | `None` |
| `ReplayHandler._replay_step4_instant(driver_ap_was_active, camera_ap_was_active)` | Paso 4: detiene timer y vuelve a live (toggle). | | `None` |
| `ReplayHandler._replay_step5_instant()` | Paso 5: verifica que se volvió a live y muestra mensaje. | | `None` |
| `ReplayHandler._test_instant_replay(seconds, slot_id=None)` | Replay de prueba N segundos hacia atrás (público). | `seconds: int, slot_id: Optional[int]` | `None` |
| `ReplayHandler._test_replay_step2(seconds, target_time, slot_id, focus_msg, driver_ap_was_active, camera_ap_was_active)` | Paso 2 del test: set_replay_time, focus, timer de refuerzo, espera. | | `None` |
| `ReplayHandler._test_replay_step3(driver_ap_was_active, camera_ap_was_active, slot_id=None)` | Paso 3 del test: toggle a live y reanuda autopilotos. | | `None` |
| `ReplayHandler._preparar_replay_incidente(incident)` | Prepara dict de config para replay de incidente (para autopilotos, offsets, tiempos). | `incident` | `dict` |
| `ReplayHandler._validar_y_ajustar_tiempo_replay(event_time, offset, additional)` | Valida/adjusta el tiempo objetivo del replay. | `float, int, int` | `float` |
| `ReplayHandler._ejecutar_replay_con_foco(slot_id, target_time, config)` | Ejecuta el replay enfocado (set time, focus, timer, cámara). | `slot_id: int, target_time: float, config: dict` | `None` |
| `ReplayHandler._replay_incident(incident)` | Replay de un incidente de la UI (público). | `incident` | `None` |
| `ReplayHandler._incident_replay_step3(driver_ap_was_active, camera_ap_was_active, driver_name)` | Vuelve a live tras replay de incidente. | | `None` |
| `ReplayHandler._incident_replay_step4(driver_ap_was_active, camera_ap_was_active, driver_name)` | Verifica live, reinicia autopilotos y limpia. | | `None` |

## Funciones esenciales (explicación detallada)

### `ReplayHandler._trigger_instant_replay(impact)` — replay instantáneo por impacto
- **Qué hace**: arranca el replay instantáneo de un impacto (no bloqueante).
- **Algoritmo/pasos**:
  1. `race_time = impact.race_time`; si ≤ 0 usa `session.current_event_time`
     (default 60 si no hay sesión).
  2. `offset_seconds = impact.offset_seconds` (default `DEFAULT_OFFSET_SECONDS = 3`);
     `additional_offset = self.main._replay_offset_spin.value()` (spinbox de UI),
     clampado a `MAX_ADDITIONAL_OFFSET = 60`.
  3. `target_time = max(0, race_time - offset_seconds - additional_offset)`.
  4. Guarda si los autopilotos estaban activos y los **detiene**.
  5. Muestra alerta en `_status_bar` con `@t={target_time:.0f}s`.
  6. Valida con `_validar_config_replay`; si falla → `_volver_a_live_en_error(...)`.
  7. `self.main._client.toggle_replay_active()` (POST `/rest/replay/toggleactive`).
  8. `QTimer.singleShot(REPLAY_ACTIVATION_DELAY_MS = 500, -> _replay_step2_instant(...))`.

### `ReplayHandler._replay_step2_instant(...)`
- Verifica `client.is_replay_active()` (GET `/rest/replay/isActive`); si no lo
  está, reanuda autopilotos y sale.
- `client.set_replay_time(target_time)` (PUT `/rest/watch/replaytime/{time}`).
- Si `slot_id > 0`: `client.focus_driver(slot_id)` (PUT `/rest/watch/focus/{slot_id}`)
  y crea `_impact_replay_focus_timer` con `FOCUS_REFRESH_INTERVAL_MS = 1000` que
  llama a `_refresh_focus_during_replay` cada segundo.
- `QTimer.singleShot(CAMERA_SWITCH_DELAY_MS = 300, -> _replay_step3_instant)`.

### `ReplayHandler._replay_step3_instant(...)`
- `client.change_camera("CIRCUITO")` (mapeo a cámara 4 via `PUT /rest/watch/focus/{cam}/{slot}/{cycle}`).
- `QTimer.singleShot(REPLAY_DURATION_MS = 10000, -> _replay_step4_instant)`.
  **El replay dura 10 s.**

### `ReplayHandler._replay_step4_instant(...)`
- Detiene el timer de foco; `client.toggle_replay_active()`; espera
  500 ms y llama `_replay_step5_instant`.

### `ReplayHandler._replay_step5_instant()`
- Comprueba `is_replay_active()` (debe ser falso) y muestra "Back to live".
- Nota: `_restart_autopilots` NO se llama en esta ruta (los autopilotos se
  reanudan... ver advertencias).

### `ReplayHandler._test_instant_replay(seconds, slot_id=None)`
- Valida `seconds > 0` y `<= MAX_REPLAY_SECONDS (300)`; `slot_id >= 0`.
- `target_time = max(0, current_time - seconds)`; detiene autopilotos;
  `toggle_replay_active()`; espera 500 ms → `_test_replay_step2`.
- Paso 2: verifica activo, `set_replay_time`, enfoca y arranca timer de foco
  1 s; espera `REPLAY_DURATION_MS` → paso 3.
- Paso 3: `toggle_replay_active()` a live, reanuda autopilotos, "Test complete".

### `ReplayHandler._replay_incident(incident)` — replay desde la UI
- **Algoritmo/pasos**:
  1. Si `incident` no tiene `slot_id` → error y sale.
  2. `config = self._preparar_replay_incidente(incident)`:
     - Copia `slot_id`, `driver_name`, `event_time`, `incident_offset` (def. 3),
       `additional_offset` (spinbox UI), y si los autopilotos estaban activos;
       **detiene** ambos autopilotos.
  3. `target_time = self._validar_y_ajustar_tiempo_replay(event_time, incident_offset, additional)`:
     `target_time = max(0, event_time - offset - additional)`; clamp de
     `additional` a 60; si `target_time > current_time` lo ajusta a
     `max(0, current_time - DEFAULT_OFFSET_SECONDS)`.
  4. Comprueba si el slot existe en `_race_data` (solo aviso).
  5. Si no está en modo replay → `toggle_replay_active()`; en ambos casos llama
     `_ejecutar_replay_con_foco` tras `REPLAY_ACTIVATION_DELAY_MS (500)`.
  6. `_ejecutar_replay_con_foco`: verifica `is_replay_active()`; `set_replay_time`;
     `focus_driver(slot)` + `_replay_focus_timer` de 1 s; `change_camera("CIRCUITO", slot_id)`;
     espera `REPLAY_DURATION_MS (10000)` → `_incident_replay_step3`.
  7. `_incident_replay_step3`: `toggle_replay_active()` → live; espera 500 ms →
     `_incident_replay_step4`.
  8. `_incident_replay_step4`: si sigue activo, fuerza otro toggle; reanuda
     autopilotos; `_stop_incident_replay_timer()`; "Replay complete - back to live".

### `ReplayHandler._refresh_focus_during_replay(slot_id, driver_name)`
- Si `slot_id <= 0` sale; busca el coche en `_race_data`; si `None` o
  `car.disconnected` → salta (no enfocar); si no `self.main._client.focus_driver(slot_id)`.

### `ReplayHandler._dispatch_to_main_thread(func, delay_ms=0)`
- Con delay: `QTimer.singleShot(delay_ms, lambda: self._replay_signals.signal.emit(func))`;
  sin delay: emite directo. La señal PyQt ejecuta `func()` en el hilo del objeto
  (principal).

## Constantes / config relevante
- `REPLAY_DURATION_MS = 10000` (10 s de duración).
- `FOCUS_REFRESH_INTERVAL_MS = 1000` (refuerzo de foco).
- `CAMERA_SWITCH_DELAY_MS = 300`.
- `REPLAY_ACTIVATION_DELAY_MS = 500` (espera tras cada toggle).
- `MAX_ADDITIONAL_OFFSET = 60`, `DEFAULT_OFFSET_SECONDS = 3`, `MAX_REPLAY_SECONDS = 300`.

## Llamadas REST/LMU usadas (vía `LmuClient`)
- `POST /rest/replay/toggleactive` — `toggle_replay_active()`.
- `GET /rest/replay/isActive` — `is_replay_active()`.
- `PUT /rest/watch/replaytime/{seconds}` — `set_replay_time()`.
- `PUT /rest/watch/focus/{slot_id}` — `focus_driver()`.
- `PUT /rest/watch/focus/{camera}/{slot_id}/{cycle}` — `change_camera("CIRCUITO", ...)` (cámara 4 = CIRCUITO/TRACKING; mapeo en `CAMERA_MAPPING`).
- `GET /rest/watch/sessioninfo` — `get_session_info()` (para `current_event_time`).
- Base URL: `http://localhost:6397`, timeout de 5 s, sesión `requests.Session` con `Accept: application/json`.

## Flujo completo de timings
1. Toggle replay → espera 500 ms.
2. set_replay_time + focus → cambia cámara a los 300 ms.
3. Reproduce 10 s (foco reforzado cada 1 s).
4. Toggle a live → espera 500 ms → verifica y reanuda autopilotos.

## Notas para la reescritura
- Biblioteca clave: **PyQt6** (QTimer.singleShot encadena la máquina de pasos).
  En otros frameworks usar `async/await` con `Task.Delay`.
- El `LmuClient` usa `requests`; la única fuente de verdad del estado replay es la
  API REST (`is_replay_active`).
- El estado se guarda en dicts `_replay_states['instant'|'test'|'incident']`
  (definidos pero apenas usados; la info se pasa por parámetros en los pasos).
- `ReplaySignals` es la forma segura de volver al hilo principal.

## Advertencias / puntos de riesgo
- En `_replay_step4_instant`/`_replay_step5_instant` NO se llama a
  `_restart_autopilots` después de volver a live (los autopilotos quedan
  detenidos salvo que otro código los reanude).
- `_volver_a_live_en_error` solo sale de replay si `is_replay_active()` es True.
- La ruta de incidente (`_replay_incident`) sí reanuda autopilotos en paso 4.
- `_replay_states` (dict de estados) se crea pero no se utiliza en las
  secuencias: la información viaja en lambdas/params. Riesgo de desincronización.
- `change_camera("CIRCUITO")` en instantáneo no pasa `slot_id` (usa default 1),
  mientras que en el incidente sí (`change_camera("CIRCUITO", slot_id)`).
- Todos los timings son en milisegundos hardcode a constantes de clase; un error
  al llamar `toggle_replay_active` no se reintenta en esta clase (a diferencia del
  `ReplayManager` de `incidents/`).

→ Volver al [índice](README.md)