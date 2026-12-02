# LMU Broadcasting — Esquema del Programa

Sistema de broadcasting para *Le Mans Ultimate* (LMU): consola de control en PyQt6 con
autopilotos (driver + cámara) basados en ML, detección de incidentes y replays automáticos,
lectura de shared memory estilo C++ y overlays gráficos (ventanas Qt y páginas HTML para OBS).

- **UI**: PyQt6 · **Entrada**: `src/main.py`, `src/main_autonomous.py`
- **Comunicación con LMU**: REST (`localhost:6397`), WebSocket, Shared Memory (`LMUSharedMemoryObject`)
- **Overlay web**: servidor HTTP local en el puerto `8081`

---

## 1. Arquitectura general

```
                    ┌──────────────────────────────────────────────────────────┐
                    │                      ENTRADA                             │
                    │   main.py  (UI completa, MainWindow)                     │
                    │   main_autonomous.py  (variante autónoma sin UI)         │
                    └───────────────────────┬──────────────────────────────────┘
                                            │
        ┌───────────────┬──────────────────┼───────────────────┬────────────────┐
        ▼               ▼                  ▼                   ▼                ▼
┌───────────────┐ ┌───────────────┐ ┌───────────────┐ ┌───────────────┐ ┌──────────────┐
│   SERVICIOS   │ │   AUTOPILOT   │ │  INCIDENTES   │ │     CORE      │ │     UI       │
│  services/    │ │  autopilot/   │ │  incidents/   │ │    core/      │ │  ui/  overlays/│
│  (fuentes de  │ │  (Driver+     │ │  + replays/   │ │  (ML + event   │ │  overlays_web/│
│   datos,      │ │   Camera AP)  │ │  (detección + │ │   bus + stats) │ │  themes/      │
│   estado)     │ │               │ │   auto-replay)│ │               │ │               │
└──────┬────────┘ └───────────────┘ └──────┬────────┘ └───────────────┘ └──────────────┘
       │                                  │
       ▼                                  ▼
┌───────────────┐  ┌──────────────────────────────────────────────────────────┐
│  SHARED MEMORY│  │   MODELOS (models/) — RaceCar, DriverStanding, SessionInfo, │
│  sharedmemory/│  │   ClassMapper, mixins de formato (Incident en incidents/)   │
└───────────────┘  └──────────────────────────────────────────────────────────┘
```

**Flujo principal**: `main.py` → `ServiceInitializer` crea todos los servicios →
`RaceDataService` y `TelemetryDataService` alimentan autopilots e incidentes →
`MainWindow` pinta standings, controla los autopilots y replays, abre los overlays
Qt y empuja los datos al `OverlayServerService` (HTML/JSON) cada 500 ms.

---

## 2. Servicios (`src/services/`) — fuentes de datos y estado

| Módulo | Funciones principales |
|---|---|
| `service_initializer.py` | `ServiceInitializer.create_services()` (fábrica de todos los servicios), `create_autopilots()`, `init_services()` |
| `lmu_client.py` | **REST a LMU** (`localhost:6397`): `get_standings()`, `get_session_info()`, `focus_driver()`, `set_camera()`, `get_current_focused()`, `toggle_replay_active()`, `is_replay_active()`, `set_replay_time()`, URLs `overlay_control_url` / `overlay_display_url` |
| `lmu_websocket_client.py` | `connect()`, `start_listening()`, `close()` (hilo asíncrono) |
| `race_data_service.py` | `get_latest_standings()`, `get_latest_race_data()`, `get_session_info()` / `get_latest_session_info()`, `get_car_by_slot()`, `get_focused_car()`, `get_leader()`, `start/stop()` (bucle 2 Hz) |
| `telemetry_data_service.py` | `is_shared_memory_connected`, `add_impact_handler()` (impactos vía SM), `start/stop()` |
| `hybrid_data_service.py` | Fusiona datos REST + shared memory; expone `_shared_memory_reader` |
| `pinned_car_service.py` | `pin()`, `unpin()` (bloqueo de foco) |
| `driver_history_tracker.py` | Historial de cada piloto (decisiones, adelantamientos) |
| `overlay_server_service.py` | **HTTP 8081**: `/api/standings`, `/api/session`, `/api/focused`, `/api/events`, `/health`, páginas estáticas de `overlays_web/`; `update_*()`, `start/stop()` |
| `settings_service.py` | Carga/guarda configuración (puerto overlay, etc.) |
| `incident_replay_controller.py` / `auto_replay_controller.py` | Controladores de replay automático |

---

## 3. Shared Memory (`src/sharedmemory/`)

- `lmu_shared_memory_reader.py`
  - `LMUSharedMemoryReader`: `connect()`, `disconnect()`, `get_realtime_data()`,
    `get_scoring_info()`, `get_all_vehicle_scoring()`, `get_graphics_data()`,
    `copy_shared_memory_obj()` (copia sección-por-sección como el C++),
    `SharedMemoryLock` (interlocked, espera con timeout).
  - `MockSharedMemoryReader` (para tests sin juego).
- `lmu_sdk.py` — estructuras `ctypes` del SDK C++: `ScoringInfoV01`, `TelemInfoV01`,
  `SharedMemoryObjectOut`, `SharedMemoryHeader`, `SharedMemoryGraphics`, etc.

---

## 4. Autopilot (`src/autopilot/`)

| Módulo | Función |
|---|---|
| `driver_autopilot.py` | **AP de piloto**: `start/stop()`, `get_top_candidates_with_score()`, `get_cars_from_buffer()`, `add_manual_feedback()`, `get_learning_stats()`, `on_focus_changed()`, `set_mode()`, `toggle_random_mode()` |
| `camera_autopilot.py` | **AP de cámara**: `get_available_cameras()`, `set_camera()`, `start/stop()` |
| `scoring/base_scorer.py`, `scoring/enhanced_scorer.py`, `scoring/vectorized_scorer.py` | Puntuación de candidatos (base, mejorada, vectorizada) |
| `candidate_selector.py` | Selección del mejor coche a enfocar |
| `class_focus_tracker.py` | Distribución de foco entre clases |
| `battle_tracker.py` | Seguimiento de batallas |
| `adaptive_weights.py` | Pesos adaptativos de decisión |
| `race_phase_calculator.py` | Fase de carrera |
| `race_data_buffer.py` | Buffer de datos por coche |
| `overtake_predictor.py`, `markov_spectator.py`, `lstm_predictor.py`, `lstm_integrator.py`, `lstm_data_collector.py` | Predicción de adelantamientos y ML (LSTM/Markov) |
| `autopilot_settings.py`, `utils.py`, `hybrid_decision.py` | Configuración, utilidades y decisión híbrida |

---

## 5. Incidentes y Replays (`src/incidents/` + `src/replays/`)

- **`incidents/`**: `incident_detector.py`, `detectors.py`, `classifier.py`,
  `score_engine.py`, `car_history.py`, `multi_car.py`, `replay_manager.py`,
  `models.py`, `config.py`.
- **`replays/`**
  - `incident_handler.py` — `handle_impact()`, `_process_incident_queue()`, lista `_incident_history`
  - `replay_handler.py` — `_trigger_instant_replay()` (replay instantáneo por incidente)
  - `auto_replay_manager.py` — `enable/stop()`, `on_incident_detected()`
  - `replay_events_store.py` — `add_event()`, `get_events()`

---

## 6. Core / ML (`src/core/`)

- `learning_engine.py` — motor de aprendizaje
- `feature_extractor.py` — extracción de características
- `feedback_evaluator.py` — evaluación del feedback manual
- `event_bus.py` — bus de eventos con historial y estadísticas
- `focus_signal_emitter.py` — señal global de cambio de foco
- `ab_testing.py` — pruebas A/B
- `metrics_dashboard.py` — métricas en vivo
- `constants.py` — constantes compartidas

---

## 7. UI y Overlays

### Consola (PyQt6)
- `src/ui/dialogs.py` → `StatsDialog` (pestañas: Driver Autopilot / Camera Autopilot / Event Bus)
- `src/ui/simple_main.py` → ventana mínima de prueba (sin paneles)

### Overlays Qt (`src/overlays/`) — ventanas flotantes, sin bordes, siempre encima
| Módulo | Función |
|---|---|
| `banner.py` | Lower-third de broadcast (`LÍDER`, `BATALLA`, `PENALTY`, `MEJOR VUELTA`, …) |
| `standings.py` | Timing tower estilo WEC con colores de clase |
| `focused.py` | Panel del coche con foco (número, piloto, tiempos, gaps) |
| `learning.py` | Estadísticas de aprendizaje ML |
| `incidents.py` | Lista de incidentes detectados |

### Overlays web (`src/overlays_web/`) — para OBS Browser Source / navegador
- `index.html` (panel de acceso), `standings.html` (timing tower), `focused.html`
  (coche enfocado), `banner.html` (lower-third con incidentes y sesión), más
  `style.css` y `app.js` (helpers de fetch/formato). Consumen `/api/*` del puerto 8081.

### Tema y ventana principal
- `src/themes/professional_theme.py` → `ProfessionalTheme.create_global_stylesheet()`
  (paletas `dark` / `classic` / `f1`) y helpers de estilo (botones, tablas, indicadores).
- `src/main.py` → `MainWindow`:
  - Paneles: `_create_standings_panel()`, `_create_control_panel()`, `_create_menu_bar()`, `_create_shortcuts()`
  - Datos: `_update_standings()`, `_update_candidates()`, `_update_overlays()`, `_update_connection_status()`, `_push_overlay_server_data()`
  - Control: toggles de autopilots (driver/cámara/ML/LSTM/random), feedback Good/Bad,
    cámaras, lock de foco, overlays, incidentes, auto-replay e instant-replay
  - Ciclo de vida: `closeEvent()` (parada ordenada de servicios, overlays y WebSocket)

---

## 8. Modelos (`src/models/`)

`race_car.py`, `driver_standing.py` (con mixins `FormattedTimesMixin`, `GapMixin`,
`PitStateMixin`, `TireInfoMixin`, `StatusMixin`, `ClassInfoMixin`, `BatteryMixin`),
`incident.py` ya no existe: `Incident`/`IncidentType` viven en `incidents/models.py`.
`session_info.py`,
`class_mapper.py` (colores/orden de clase), `camera_type.py`, `hybrid_race_car.py`,
`scoring_data.py`, `standings_entry.py`, `learning_data.py`.
