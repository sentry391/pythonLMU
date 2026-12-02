# Ventana principal con interfaz gráfica (`main.py`)

## Propósito
Punto de entrada principal de LMU Broadcasting con interfaz PyQt6. Crea todos los
servicios (vía `ServiceInitializer`), los dos autopilotos con aprendizaje ML, la
ventana de control profesional, overlays Qt y el servidor HTTP de overlays web.
Orquesta la actualización periódica de la UI, la retroalimentación ML, la
detección de incidentes y el cierre ordenado.

## Rol en el sistema
- Ejecutable (`python main.py`): crea `QApplication`, tema global
  `ProfessionalTheme` y muestra `MainWindow`.
- Consume: `ServiceInitializer`, `ReplayHandler`, `IncidentHandler`,
  `AutoReplayManager`, `DriverAutopilot`, `CameraAutopilot`, `LmuWebSocketClient`,
  `focus_signal_emitter`, `StatsDialog` y las 5 ventanas de overlays
  (`BannerOverlayWindow`, `StandingsOverlayWindow`, `FocusedCarOverlayWindow`,
  `LearningStatsOverlayWindow`, `IncidentsOverlayWindow`).
- Se ejecuta en el hilo principal (event loop Qt). Los servicios con bucles viven
  en hilos propios (`QTimer` de 500 ms para actualizar la UI, hilo daemon para el
  WebSocket).
- Dependencias: PyQt6, loguru, `autopilot.*`, `services.*`, `replays.*`,
  `models.*`, `themes.*`, `ui.*`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `FlowLayout` | `QLayout` personalizado de flujo (salto de línea automático) usado en los grupos de botones del panel de control. |
| `ProfessionalColors` | Contenedor de constantes de color HEX usadas localmente (fondo, éxito, clases Hypercar/LMP2/LMP3/GTE/GT3, etc.). |
| `MainWindow` | Ventana principal: paneles, toggles, atajos, actualizaciones, detección de incidentes y cierre ordenado. |

Clase global `main()` = punto de entrada.

## Inventario completo de funciones

### `MainWindow`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `MainWindow.__init__` | Inicializa servicios, handlers, UI, señales, timer de 500 ms, WebSocket y arranca servicios. | — | — |
| `MainWindow._init_services` | Instancia servicios y autopilotos; prepara overlays y timers de replay. | — | — |
| `MainWindow._setup_ui` | Construye splitter (tabla de posiciones + panel de control), barra de estado REST/SM/WS, menús y atajos. | — | — |
| `MainWindow._update_active_options_banner` | Refresca etiqueta con opciones activas (Driver AP, Camera AP, ML, Random, Replay). | — | — |
| `MainWindow._update_connection_status` | Pinta indicadores REST/SM/WS en la barra de estado. | — | — |
| `MainWindow._create_standings_panel` | Panel izquierdo: filtros de clase + top candidatos + tabla de 16 columnas. | — | `QFrame` |
| `MainWindow._create_control_panel` | Panel derecho con todos los grupos de control (ver sección toggles). | — | `QFrame` |
| `MainWindow._create_menu_bar` | Menú File/View/Help. | — | — |
| `MainWindow._create_shortcuts` | Registra atajos de teclado (`QShortcut`). | — | — |
| `MainWindow._next_camera` | Cicla a la siguiente cámara marcada. | — | — |
| `MainWindow._focus_prev_driver` | Fija foco en piloto anterior en standings (mod). | — | — |
| `MainWindow._focus_next_driver` | Fija foco en piloto siguiente en standings (mod). | — | — |
| `MainWindow._clear_highlights` | Limpia selección de la tabla y resetea mensaje de estado. | — | — |
| `MainWindow._show_learning_stats` | Abre `StatsDialog` modal con estadísticas de aprendizaje. | — | — |
| `MainWindow._show_about` | Muestra cuadro About (versión 2.0.0). | — | — |
| `MainWindow._init_websocket` | Crea event loop asyncio y hilo daemon para `LmuWebSocketClient`; auto-activa overlay de stats si ML disponible. | — | — |
| `MainWindow._connect_signals` | Conecta señales: emisor de foco, pin/unpin de coche, handler de impacto. | — | — |
| `MainWindow._on_impact_detected` | Maneja impacto: notifica a driver AP, dispara replay instantáneo si está activo y reenvía al pipeline de incidentes. | `impact` | — |
| `MainWindow._on_update` | Callback del `QTimer` de 500 ms: standings, candidatos, overlays, estado conexión, push al servidor web. | — | — |
| `MainWindow._update_standings` | Rellena la tabla desde `get_latest_standings()` con filtros de clase y *fingerprint* anti-rerender. | — | — |
| `MainWindow._update_candidates` | Muestra top 5 candidatos con score. | — | — |
| `MainWindow._update_overlays` | Actualiza overlays Qt (standings y learning) si son visibles. | — | — |
| `MainWindow._push_overlay_server_data` | Envía JSON al servidor HTTP: standings (lista de dicts), session, focused car, events (últimos 20 incidentes). | — | — |
| `MainWindow._toggle_driver_ap` | Inicia/para driver autopilot (texto ON/OFF). | — | — |
| `MainWindow._toggle_camera_ap` | Inicia/para camera autopilot (texto ON/OFF). | — | — |
| `MainWindow._toggle_random_mode` | Alterna `driver_autopilot.toggle_random_mode()` y colorea botón. | — | — |
| `MainWindow._on_mode_changed` | Mapea texto a `AutopilotMode` (Balanced/LeaderOnly/MaxAction/WholeGrid) y llama `set_mode`. | `mode_text` | — |
| `MainWindow._toggle_ml_mode` | Habilita/deshabilita aprendizaje en ambos autopilotos (estado basado en `is_learning_enabled`). | — | — |
| `MainWindow._toggle_lstm_mode` | Activa/desactiva `driver_autopilot._lstm_enabled`. | — | — |
| `MainWindow._toggle_lock_focus` | PIN: fija (`pinned_car.pin`) o libera (`pinned_car.unpin`) el foco. | — | — |
| `MainWindow._reset_ml_learning` | Confirma y borra aprendizaje de ambos autopilotos y del predictor LSTM. | — | — |
| `MainWindow._add_feedback` | Registra feedback Good/Bad en ambos autopilotos; en Bad con éxito salta al 2º mejor candidato. | `is_good` (bool) | — |
| `MainWindow._switch_to_next_best_candidate` | PIN temporal al siguiente candidato tras feedback negativo (3 s). | — | — |
| `MainWindow._on_camera_button_clicked` | Selección manual de cámara (exclusivo, uncheck del resto). | `camera`, `checked` | — |
| `MainWindow._on_standings_double_click` | Doble clic en fila fija foco en ese coche. | — | — |
| `MainWindow._on_focus_changed` | Slot: gestión de prefijo `"BANNER:"` para delegar al overlay de banner. | `driver_name` (str) | — |
| `MainWindow._on_car_pinned` | Mensaje de estado LOCK. | `slot_id`, `driver_name`, `dorsal` | — |
| `MainWindow._on_car_unpinned` | Mensaje de estado. | — | — |
| `MainWindow._open_lmu_control_panel` | Abre `client.overlay_control_url` en navegador. | — | — |
| `MainWindow._open_lmu_overlay_display` | Abre `client.overlay_display_url` en navegador. | — | — |
| `MainWindow._toggle_banner_overlay` | Crea/muestra/oculta y desregistra callback del banner. | — | — |
| `MainWindow._toggle_standings_overlay` | Crea con `set_race_data` y muestra/oculta overlay de standings. | — | — |
| `MainWindow._toggle_focused_overlay` | Crea con `set_data_sources` y muestra/oculta overlay de foco. | — | — |
| `MainWindow._toggle_learning_overlay` | Crea con `set_autopilots` y muestra/oculta overlay de stats ML. | — | — |
| `MainWindow._toggle_incidents_overlay` | Abre/cierra ventana de incidentes. | — | — |
| `MainWindow._clear_incidents` | Llama `_incident_handler._clear_incidents()`. | — | — |
| `MainWindow._test_instant_replay` | Diálogo de prueba de replay (segundos atrás + slot); para autopilotos, `toggle_replay_active()` y secuencia de 3 pasos. | — | — |
| `MainWindow._test_replay_step2` | Activa replay, fija tiempo y refuerza foco cada 1 s; 10 s de espera. | `seconds`, `target_time`, `slot_id`, `focus_msg`, `driver_ap_was_active`, `camera_ap_was_active` | — |
| `MainWindow._test_replay_step3` | Vuelve a live (`toggle_replay_active()`) y reinicia autopilotos. | `driver_ap_was_active`, `camera_ap_was_active`, `slot_id=None` | — |
| `MainWindow._replay_incident` | Callback del manager de replay: delega en `_incident_handler._replay_incident`. | `incident` | — |
| `MainWindow._refresh_focus_during_replay` | Refuerza foco en slot dado cada tick. | `slot_id`, `driver_name` | — |
| `MainWindow._restart_autopilots` | Reinicia driver/camera AP si estaban activos. | `driver_ap_was_active`, `camera_ap_was_active` | — |
| `MainWindow._stop_impact_replay_timer` | Detiene el timer de refuerzo de foco por impacto. | — | — |
| `MainWindow._toggle_instant_focus` | Alterna Accident Auto-Focus y `auto_replay_manager.set_accident_focus_enabled`. | — | — |
| `MainWindow.closeEvent` | Parada ordenada completa. | `event` | — |

### Módulo
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `main()` | Crea QApplication, tema global (`LMU_THEME`, default `dark`), MainWindow y ejecuta el loop. | — | — |

## Funciones esenciales (explicación detallada)

### `MainWindow.__init__`
- **Qué hace**: inicializa servicios (antes que handlers), handlers de replay e
  incidentes, UI, señales, timer y conexiones.
- **Algoritmo/pasos**:
  1. `_init_services()`.
  2. `ReplayHandler(self)` y `IncidentHandler(self)`.
  3. Título + geometría `(100, 100, 1400, 900)`.
  4. `_setup_ui()`, `_connect_signals()`.
  5. `QTimer` cada **500 ms** → `_on_update`.
  6. Conexión a `focus_signal_emitter.focus_changed` → `_on_focus_changed`.
  7. Arranca `_client.connect()`, `_race_data.start()`, `_telemetry.start()`.
  8. `_overlay_server.start()` (con `try/except` y warning).
  9. `_init_websocket()` y `_update_connection_status()`.
- **Por qué es imprescindible**: ningún servicio arranca sin él.
- **Efectos secundarios**: conecta REST/Shared Memory; inicia hilo daemon WS; el
  fallo del servidor HTTP de overlays no aborta la app (solo warning).

### `MainWindow._init_services`
- **Qué hace**: construye todos los servicios y autopilotos.
- **Algoritmo/pasos**:
  1. `ServiceInitializer.create_services()` → dict con claves `settings`,
     `client`, `race_data`, `telemetry`, `pinned_car`, `history_tracker`,
     `hybrid_data`, `replay_events`, `overlay_server`.
  2. `use_ml = True`, `use_enhanced = True`.
  3. `DriverAutopilot(client, race_data, pinned_car, interval=10, use_enhanced=True, learning_enabled=True, shared_memory_reader=<lector de hybrid_data si existe>)` — **sin flags de v2** (usa `autopilot.driver_autopilot`, aprendizaje unificado, no V2).
  4. `CameraAutopilot(client, race_data, driver_autopilot, switch_interval=10, learning_enabled=True)` — módulo `autopilot.camera_autopilot`, no V2.
  5. `AutoReplayManager(self)` con callback `self._replay_incident` y `enable()`.
  6. Referencias a 6 overlays (`_banner_overlay`, `_standings_overlay`,
     `_focused_overlay`, `_learning_stats_overlay`, `_incidents_overlay`,
     `_autopilot_status_overlay`) a `None`.
  7. Flags de conexión y 3 timers de foco de replay a `None`.
- **Por qué es imprescindible**: sin autopilotos no hay dirección automática; sin
  `AutoReplayManager` no hay replays.
- **Efectos secundarios**: los autopilotos se crean ya `learning_enabled=True`.

### `MainWindow._on_update` (bucle del timer)
- **Qué hace**: refresco periódico de cara al usuario.
- **Algoritmo/pasos**: `_update_standings()` → `_update_candidates()` →
  `_update_overlays()` → `_update_connection_status()` →
  `_push_overlay_server_data()`. Todo envuelto en `try/except` de `_on_update`.
- **Por qué es imprescindible**: mantiene vivos la tabla, los overlays Qt, los
  indicadores de conexión y los datos JSON del server HTTP.
- **Efectos secundarios**: actualiza estado del servidor HTTP cada tick
  (con invalidación de caché del handler).

### `MainWindow._update_standings`
- **Qué hace**: rellena tabla con los standings filtrados.
- **Algoritmo/pasos**: filtra por checkboxes de clase; calcula *fingerprint* con
  `hash(tuple((id(s), position, laps_completed, last_lap_time_formatted, pit_state)))`;
  si coincide con el anterior **no re-renderiza**; si cambia, rellena 16 columnas:
  Pos, #, Driver, Clase, (C), Gap, Mejor, Última, Δ, V, Cut, Pit, Tire, km/h,
  Team, Stops. Pinta el color de clase solo en las celdas `Pos` y `#`.
- **Por qué es imprescindible**: es la vista principal de la carrera.

### `MainWindow._push_overlay_server_data`
- **Qué hace**: alimenta el servidor HTTP de overlays web.
- **Algoritmo/pasos**: construye y publica:
  - `update_standings`: lista de dicts `slot_id, position, position_in_class,
    car_number, driver_name, car_class, class_color, team_name, laps_completed,
    gap_leader, gap_next, best_lap, last_lap, lap_delta, pit_state, speed,
    tire_front, status` (formateados).
  - `update_session`: `session_type, track_name, yellow_flag, num_players,
    max_players, elapsed, remaining`.
  - `update_focused_car`: `slot_id, driver_name, car_class, dorsal, position,
    position_in_class, laps_completed, best_lap_time, last_lap_time,
    time_behind_leader, time_behind_next, speed, pitting`.
  - `update_events`: últimos `20` incidentes de `_incident_handler._incident_history`
    como `type, driver_name, slot_id, car_class, description, time`.
- **Efectos secundarios**: invalida caché del handler HTTP al actualizar (lo hace
  cada método `update_*`).

### `MainWindow.closeEvent`
- **Qué hace**: apagado ordenado.
- **Algoritmo/pasos**: para timers de foco de replay (3), para
  `_auto_replay_manager`; `_driver_autopilot.stop()`; `_camera_autopilot.stop()`;
  `_race_data.stop()`; `_telemetry.stop()`; `_overlay_server.stop()` (con
  `try/except`); cierra los 5 overlays Qt; para el event loop WS y cierra el
  cliente WS; `event.accept()`.
- **Por qué es imprescindible**: sin ello los hilos de autopilots/servicios
  siguen vivos tras cerrar la ventana.

### `MainWindow._add_feedback` y `_switch_to_next_best_candidate`
- **Qué hace**: feedback manual al ML. `feedback = 1.0` (Good) o `0.0` (Bad).
  Pide `get_current_decision_info()` a cada autopilot; si hay decisión actual
  llama `add_manual_feedback(feedback)`. En Bad con éxito, fija PIN temporal
  (3 s) al siguiente mejor candidato (`_client.focus_driver`).
- **Por qué es imprescindible**: retroalimentación directa que reentrena el ML.

## Toggles disponibles (panel de control)
| Botón/Control | Acción principal |
|---|---|
| `DAP` (`_btn_driver_ap`) | Enciende/apaga Driver Autopilot (texto "Driver Autopilot: ON/OFF"). |
| `CAP` (`_btn_camera_ap`) | Enciende/apaga Camera Autopilot. |
| `_mode_combo` | Modo del autopilot: Balanced / LeaderOnly / MaxAction / WholeGrid. |
| `Rand` (`_btn_random_mode`) | `toggle_random_mode()` en driver AP. |
| `ML` (`_btn_ml_mode`) | Activa/desactiva aprendizaje en driver y cámara. |
| `Reset` (`_btn_reset_learning`) | Borra todo el aprendizaje ML (con confirmación). |
| `LSTM` (`_btn_lstm`) | Activa/desactiva predicción LSTM en driver AP. |
| `Stats` (`_btn_stats`) | Abre `StatsDialog`. |
| `PIN` (`_btn_lock`) | Fija/libera foco sobre el coche actual (`_pinned_car.pin`). |
| Good / Bad | Feedback ML (`_add_feedback(True)` / `_add_feedback(False)`). |
| Botones de cámara | Selección manual exclusiva (llama `_camera_autopilot.set_camera`). |
| `Control Panel` / `Overlay Display` | Abre URLs LMU en navegador (`overlay_control_url` / `overlay_display_url`). |
| `Accident Auto-Focus: OFF` (`_btn_instant_focus`) | Activa replay automático de accidentes (`set_accident_focus_enabled`). |
| `Test` (`_btn_test_replay`) | Diálogo de prueba de replay. |
| `Offset` (`_replay_offset_spin`) | Segundos a retroceder antes del incidente (1-120, default 7). |
| Banner / Standings / Focused / Stats | Overlays Qt checkables. |
| `Open Incidents` | Ventana Qt de incidentes. |

## Atajos de teclado
| Atajo | Acción |
|---|---|
| `Ctrl+Q` | Cerrar (`close`). |
| `F5` | Toggle Driver AP. |
| `F6` | Toggle Camera AP. |
| `Ctrl+N` | Siguiente cámara. |
| `Ctrl+Shift+Up` / `Ctrl+Shift+Down` | Foco piloto anterior / siguiente. |
| `F1` | About. |
| `Ctrl+L` | Estadísticas de aprendizaje. |
| `Ctrl+B` | Overlay Banner. |
| `Ctrl+S` | Overlay Standings. |
| `Ctrl+F` | Overlay Focused. |
| `Ctrl+I` | Ventana de Incidents. |
| `Escape` | Limpiar selección (`_clear_highlights`). |

## Detección de incidentes y replays
- `_on_impact_detected`: registra magnitud/slot, notifica a driver AP
  (`on_impact_detected`), y si `_btn_instant_focus` está activo dispara
  `_replay_handler._trigger_instant_replay(impact)`; después siempre llama a
  `_incident_handler.handle_impact(impact, skip_auto_replay=instant_replay_fired)`.
- `IncidentHandler` mantiene `_incident_history` (usado en el push HTTP).
- Test de replay: activa replay LMU (`toggle_replay_active`), retrocede N s
  (`set_replay_time`), refuerza foco cada 1 s, espera 10 s y vuelve a live.

## Servicios que instancia
Claves del dict de `ServiceInitializer.create_services()`: `settings`, `client`
(LmuClient), `race_data`, `telemetry`, `pinned_car`, `history_tracker`,
`hybrid_data`, `replay_events`, `overlay_server`. Autopilotos creados a mano:
`DriverAutopilot` + `CameraAutopilot` (unificados con learning, **no** v2).
Además crea su propio `LmuWebSocketClient` en un hilo.

## Constantes / config relevante
- Título: `"LMU Broadcasting - Python"`; geometría `(100, 100, 1400, 900)`.
- Timer UI: `500 ms`.
- `DriverAutopilot` `interval=10`, `use_enhanced=True`, `learning_enabled=True`.
- `CameraAutopilot` `switch_interval=10`, `learning_enabled=True`.
- Timers de refuerzo de foco: `1000 ms` (test), espera de vuelta a live `10 s`.
- Offset de replay por defecto `7` s (rango 1–120).
- `ML_AVAILABLE` depende de que el import de `core.learning_engine` exista.
- `WEBSOCKET_AVAILABLE` depende del import de `services.lmu_websocket_client`.
- Overlay de learning se auto-activa en `_init_websocket` si `ML_AVAILABLE and
  self._use_ml`.
- `_autopilot_status_overlay` se declara pero nunca se crea.

## Notas para la reescritura
- Dependencias: PyQt6 (widgets, `QTimer`, `QShortcut`, señales), loguru,
  asyncio+threading para el WebSocket. Puede portarse a Qt/C++ o a cualquier
  toolkit con event loop (tres opciones: C++/Qt, C#/WPF, o web).
- El `FlowLayout` es el layout clásico Qt (puede sustituirse por `WrapLayout` de
  ejemplo oficial u otro layout de flujo nativo).
- La UI se construye 100% imperativa (sin archivos `.ui`); en otros lenguajes
  conviene considerar formularios declarativos.
- `main()` aplica el tema por variable de entorno `LMU_THEME` (valores:
  `dark`, `classic`, `f1`), con `QApplication.setStyle("Fusion")`.

## Advertencias / puntos de riesgo
- `_update_standings` usa `hash()` de tuplas de objetos (`id(s)`) — frágil si se
  recrean objetos; es una optimización de rendimiento.
- El callback de banner se registra en `driver_autopilot._focus_callbacks` y se
  manipula la lista privada directamente (uso de internals).
- `closeEvent` confía en varios `hasattr` (defensivo) y el cierre del WS usa
  `asyncio` desde el hilo principal con subproceso en marcha (riesgo de bloqueo).
- El botón `PIN` escribe en `driver_autopilot._last_focus_slot` directamente
  (atributo privado).
- Los overlays comparten el `_shared_memory_reader` de `_hybrid_data` de forma
  centralizada para evitar detecciones duplicadas de impacto.

→ Volver al [índice](README.md)