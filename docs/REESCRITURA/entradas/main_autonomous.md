# Entrada autónoma sin interfaz (`main_autonomous.py`)

## Propósito
Variante **headless** (sin UI Qt) de LMU Broadcasting. Arranca los servicios,
autopilotos, aprendizaje, dashboard de métricas y autoplays de accidente en modo
consola, con apoyo de argumentos CLI y variables de entorno, apagado con señales
SIGINT/SIGTERM y un modo interactivo de comandos tecleados.

## Rol en el sistema
- Ejecutable independiente: `python main_autonomous.py [--debug] [--mock]
  [--autoreplay on|off] [--reset-learning]`.
- Consume directamente (no usa `ServiceInitializer`): `LmuClient`,
  `RaceDataService`, `TelemetryDataService`, `SettingsService`,
  `PinnedCarService`, `DriverHistoryTracker`, `FeatureExtractor`,
  `FeedbackEvaluator`, `LearningDashboard`, `DriverAutopilot`, `CameraAutopilot`,
  `AutoReplayManager`, `Incident`/`IncidentType`.
- Se ejecuta en el hilo principal en bucle de consola (`input()`); los
  componentes internos usan sus propios hilos (autopilots, telemetría, timers de
  replay).
- Dependencias: loguru, argparse, signal, threading indirecto (vía
  `AutoReplayManager`). **Sin PyQt6**.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `AutonomousBroadcastingSystem` | Orquesta servicios, autopilotos, aprendizaje, autoplays y shutdown. |

Funciones de módulo: `parse_args()` y `main()`.

## Inventario completo de funciones

### `AutonomousBroadcastingSystem`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `AutonomousBroadcastingSystem.__init__` | Configura logging y llama a `_init_components`. | `debug=False`, `mock=False`, `autoreplay=True` | — |
| `_setup_logging` | Quita el logger por defecto y añade consola (INFO/DEBUG) y fichero `logs/autonomous_<fecha>.log` rotando 10 MB/7 días. | — | — |
| `_init_components` | Crea todos los servicios, autopilotos y componentes de aprendizaje; registra handler de impacto y autoplays. | — | — |
| `start` | Marca `_running=True`, arranca ambos autopilotos e imprime banner de inicio. | — | — |
| `stop` | Para autopilotos, guarda modelos (`save_models`), genera reporte final, imprime estadísticas y para servicios. | — | — |
| `_print_startup_info` | Banner ASCII con estado y ayudas de comandos. | — | — |
| `_print_final_stats` | Estadísticas de driver/camera AP y learning engine. | — | — |
| `_generate_final_report` | Registra una decisión de prueba y genera reporte HTML con `_dashboard.generate_report()`. | — | — |
| `run_interactive` | Bucle principal: `start()` + lectura de comandos por `input()` hasta quit; `finally: stop()`. | — | — |
| `_print_driver_stats` | Imprime estadísticas del driver AP. | — | — |
| `_print_camera_stats` | Imprime estadísticas del camera AP. | — | — |
| `_print_learning_stats` | Imprime estadísticas de aprendizaje (muestras y decisiones ML). | — | — |
| `_generate_report` | Genera y muestra la ruta del reporte HTML. | — | — |
| `_print_help` | Texto de ayuda de comandos. | — | — |
| `_toggle_driver_autopilot` | Inicia/para driver AP. | — | — |
| `_toggle_camera_autopilot` | Inicia/para camera AP. | — | — |
| `_toggle_ml_mode` | Conmuta `_learning_enabled` en ambos autopilotos (usa el atributo directamente). | — | — |
| `_toggle_accident_focus` | Conmuta `telemetry.set_accidents_enabled`. | — | — |
| `_toggle_autoreplay` | Activa/desactiva el `AutoReplayManager`. | — | — |
| `_on_impact_detected` | Handler de impacto de telemetría: notifica al driver AP y, si el autoreplay está activo, construye incidente y lo pasa al manager. | `impact` | — |
| `_build_incident` | Construye `Incident(ACCIDENT)` a partir de un impacto. | `impact` | `Incident` |
| `_replay_incident` | Ejecuta el replay headless en el hilo del manager (accidente). | `incident` | — |
| `_return_to_live` | Desactiva replay y reinicia autopilotos si estaban activos. | `driver_was_active`, `camera_was_active` | — |

### Módulo
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `parse_args()` | Parseo CLI con argparse. | — | `argparse.Namespace` |
| `main()` | Crea el sistema, reset opcional de aprendizaje, señales SIGINT/SIGTERM y ejecuta `run_interactive()`. | — | — |

## Funciones esenciales (explicación detallada)

### `_init_components`
- **Qué hace**: instancia todo el sistema autónomo.
- **Algoritmo/pasos**:
  1. `SettingsService()` + `.load()`.
  2. `LmuClient(base_url=os.getenv("LMU_API_URL", "http://localhost:6397"))`.
  3. `RaceDataService(client)` + `.start()`.
  4. `TelemetryDataService(use_mock=self._mock)` + `.start()`.
  5. `PinnedCarService()` y `DriverHistoryTracker()`.
  6. `FeatureExtractor()` y `FeedbackEvaluator()` (sin modelos propios del sistema;
     **los autopilotos crean su propio `LearningEngine`**).
  7. `LearningDashboard(output_dir=os.getenv("REPORTS_DIR", "reports"))`.
  8. `DriverAutopilot(client, race_data, pinned_car_service, interval=int(os.getenv("DRIVER_INTERVAL","10")), learning_enabled=<LEARNING_ENABLED default true>)`.
  9. `CameraAutopilot(client, race_data, driver_autopilot, switch_interval=int(os.getenv("CAMERA_INTERVAL","10")), learning_enabled=...)`.
  10. `AutoReplayManager(main_window=None)` (headless), `set_replay_callback(_replay_incident)`, `enable()` + `set_accident_focus_enabled(True)` si `autoreplay`.
  11. `telemetry.add_impact_handler(_on_impact_detected)`.
- **Por qué es imprescindible**: es el único constructor del sistema.

### `run_interactive` (bucle autónomo)
- **Qué hace**: el corazón del modo headless.
- **Algoritmo/pasos**: `start()`; bucle `while self._running and not
  self._shutdown_requested`: lee `input("> ")` (lower/trim), ejecuta el comando y
  captura `EOFError` (cierra) y `KeyboardInterrupt` (shutdown). `finally: stop()`.
- **Comandos** (documentados en `_print_startup_info`/`_print_help`):

| Comando | Acción |
|---|---|
| `d` | Estadísticas driver AP |
| `c` | Estadísticas camera AP |
| `l` | Estadísticas de aprendizaje |
| `r` | Generar reporte HTML |
| `td` | Toggle Driver Autopilot |
| `tc` | Toggle Camera Autopilot |
| `tm` | Toggle ML Mode |
| `ta` | Toggle Accident Auto Focus |
| `tr` | Toggle Auto Replay |
| `q` | Salir (shutdown limpio) |
| `h` | Ayuda |

- **Por qué es imprescindible**: sin él el programa termina tras arrancar.

### `_replay_incident` (replay headless)
- **Qué hace**: reproduce un accidente sin UI.
- **Algoritmo/pasos**:
  1. Guarda estado activo de ambos AP; `_replay_in_progress = True`; los para
     si estaban activos.
  2. `target_time = max(0, incident.event_time - incident.offset_seconds)`; si
     supera el tiempo actual, se ajusta a `max(0, current - offset)`.
  3. Si `not client.is_replay_active()` → `toggle_replay_active()`; `time.sleep(0.5)`;
     si no se activó → `_return_to_live` y return.
  4. `set_replay_time(target_time)`; foco en `incident.slot_id` si > 0;
     `change_camera("CIRCUITO", incident.slot_id)`.
  5. Mantiene el replay durante `_auto_replay_manager._replay_duration` (default
     10 s) refrescando el foco cada 1 s.
  6. `_return_to_live(...)` en `except` y `finally` (resetea flag).
- **Por qué es imprescindible**: la automatización de accidentes depende de él.

### `stop` (apagado ordenado)
- **Qué hace**: detención segura.
- **Algoritmo/pasos**: si no corre, return; para camera y driver AP; guarda
  modelos (`save_models`); genera reporte final; imprime stats finales; para
  `_race_data` y `_telemetry`.
- **Por qué es imprescindible**: persiste el aprendizaje y cierra hilos.

## Diferencias clave con `main.py`
| Aspecto | `main.py` | `main_autonomous.py` |
|---|---|---|
| UI | PyQt6 completa (`MainWindow`) | Ninguna — consola/`input()` |
| Servicios | vía `ServiceInitializer.create_services()` | instanciados uno a uno |
| Autopilotos | `interval=10`, `switch_interval=10`, `learning_enabled=True` fijos | configurable por env `DRIVER_INTERVAL` / `CAMERA_INTERVAL` y `LEARNING_ENABLED` |
| Feedback ML | Botones Good/Bad y PIN con `add_manual_feedback` | Solo comandos `tm` (toggle ML); sin feedback manual |
| Overlays Qt | 5 overlays QT activables | Ninguno |
| Servidor HTTP / WS | `OverlayServerService` + `LmuWebSocketClient` | No existen |
| Incidentes | `IncidentHandler` + `ReplayHandler` (UI) | `AutoReplayManager` headless + `Incident` propio |
| Shutdown | `closeEvent` de Qt | señales SIGINT/SIGTERM + `stop()` |
| Dashboard/reportes | — (`StatsDialog`) | `LearningDashboard` genera HTML en `reports/` |

## Constantes / config relevante
- Variables de entorno: `LMU_API_URL` (default `http://localhost:6397`),
  `MODEL_DIR` (default `models`), `REPORTS_DIR` (default `reports`),
  `LEARNING_ENABLED` (default `true`), `DRIVER_INTERVAL` (default `10`),
  `CAMERA_INTERVAL` (default `10`).
- Logs: `autonomous_<YYYYMMDD_HHMMSS>.log`, rotación 10 MB, retención 7 días.
- `offset_seconds=3` en incidentes de accidente; `_replay_duration` default 10 s.
- Argumentos CLI: `--debug/-d`, `--reset-learning/-r`, `--mock/-m`,
  `--autoreplay {on,off}` (default `on`).

## Notas para la reescritura
- Sin PyQt6: usa solo hilos (`threading.Timer` en el manager de replay) y
  `input()` de consola — fácil de portar a un servicio/daemon en cualquier
  lenguaje (Go, Rust, Node, C#).
- `_toggle_ml_mode` escribe directamente `_learning_enabled` (atributo privado)
  en vez de usar `enable_learning()`/`disable_learning()` — comportamiento
  distinto del de `main.py`.
- `_generate_final_report` inyecta una decisión fake (`record_decision('driver',
  0.8, 'test')`) antes de generar el reporte (detalle a replicar si se quiere el
  mismo comportamiento).

## Advertencias / puntos de riesgo
- `_replay_incident` bloquea su hilo con `time.sleep` (1 s por tick); no se debe
  ejecutar en el hilo de la UI/event loop (aquí no existe UI).
- El bucle usa `input()` bloqueante; si no hay stdin (servicio), habría que usar
  otro mecanismo (signals/fifos).
- `_on_impact_detected` depende de que `_telemetry.set_accidents_enabled` esté ON
  para recibir impactos (única fuente de detección de accidentes).
- Los modelos se guardan solo en `stop()`; si el proceso muere con SIGKILL se
  pierde el aprendizaje de la sesión.

---

→ Volver al [índice](README.md)