# Documentación de reescritura — LMU Broadcasting

Esta carpeta documenta **cómo funciona** el sistema completo de broadcasting de
*Le Mans Ultimate* (LMU) con el detalle necesario para **rehacerlo en otro
lenguaje de programación** sin leer el código Python original.

- **Formato**: un documento `.md` por módulo (`88` en total), según la
  [plantilla](_PLANTILLA.md): propósito, rol, clases, **inventario completo de
  funciones**, explicación de las **funciones esenciales**, constantes, notas
  para reescritura y riesgos.
- **Idioma**: español. Nombres y firmas reales del código.

---

## 1. Qué es el sistema

Consola de retransmisión para LMU con:

- **Autopilotos** de **piloto** (qué coche enfocar) y de **cámara** (qué cámara
  activar), con heurísticas, puntuación de candidatos y **aprendizaje por
  refuerzo con feedback humano** (Good/Bad).
- **Detección de incidentes** vía shared memory (impactos, accidentes, giant cae)
  y **replays automáticos** (instantáneos y en cola) disparados contra la API de LMU.
- **Overlays de broadcast**: ventanas Qt flotantes y páginas HTML/JS servidas por
  un servidor HTTP local para OBS Browser Source.
- **Dos entradas**: `main.py` (UI PyQt6 completa) y `main_autonomous.py` (headless).

Comunicación con el juego por **3 vías**:

| Vía | Tecnología | Puerto | Uso |
|---|---|---|---|
| REST | HTTP (lib `requests`) | `localhost:6397` | standings, session, focus, cámara, replay, broadcast |
| WebSocket | `ws` | `localhost:6398` | suscripción a eventos (mensajes `mType`) |
| Shared Memory | `ctypes` + Win32 (`OpenFileMapping`) | — | telemetría alta frecuencia, impactos, incidentes |

---

## 2. Arquitectura y flujo de datos

### Flujo principal

```
LMU (juego)
  ├─ REST :6397 ──────────► LmuClient ──► RaceDataService (2 Hz, hilo daemon)
  ├─ WS   :6398 ──────────► LmuWebSocketClient (hilo asyncio)
  ├─ SHM  LMU_Data ───────► LMUSharedMemoryReader ─► TelemetryDataService (10 Hz)
  │                                             └──► HybridDataService (10 Hz)
  │
  ▼
ServiceInitializer (fábrica de todos los servicios y autopilots)
  │
  ├─► DriverAutopilot (hilo propio) ──► decide coche ──► LmuClient.focus_driver()
  │       └─ scoring (vectorizado numpy / base / enhanced) + ML (LearningEngine)
  │       └─ LSTM opcional (torch) ajusta puntuaciones
  ├─► CameraAutopilot (hilo propio) ──► decide cámara ──► LmuClient.set_camera()
  │       └─ situación (fcy/incident/pit_stop/battle/líder) + ML
  │
  ├─► IncidentDetector (en TelemetryDataService) ─► Incident
  │       └─ IncidentHandler (cola + QTimer) ─► ReplayHandler / AutoReplayManager
  │             └─ llamadas REST a LMU (toggle replay, buscar tiempo, focus)
  │
  ├─► OverlayServerService (HTTP :8081, hilo daemon)
  │       └─ /api/standings|session|focused|events  ◄── overlays web OBS
  │
  └─► MainWindow (UI) / AutonomousBroadcastingSystem (headless)
        └─ control, feedback Good/Bad, StatsDialog, overlays Qt
```

### Modelo de hilos (crítico para la reescritura)

| Componente | Hilo | Frecuencia / disparo |
|---|---|---|
| `RaceDataService` | `threading.Thread` daemon | bucle 2 Hz (`sleep 0.5`) + `Lock` para caché |
| `TelemetryDataService` | thread con `asyncio` propio | ~10 Hz |
| `HybridDataService` | thread | 10 Hz (API "5 Hz" + SM "50-100 Hz") |
| `DriverAutopilot` / `CameraAutopilot` | thread daemon propio | bucle con sleep dinámico según fase/ML |
| `LmuWebSocketClient` | thread + `asyncio` | ping 30 s, reconexión 10×2 s |
| `OverlayServerService` | `http.server.HTTPServer` en thread daemon | bajo demanda + rate-limit |
| `IncidentHandler` | `Queue` + `QTimer` 500 ms | por incidente |
| `ReplayHandler` | máquina de pasos con `QTimer.singleShot` | por replay |
| UI PyQt6 | hilo principal + `QTimer` 500 ms | refresco de paneles y overlays |
| Headless | hilo principal `input()` | comandos tecleados |

Tiempos/valores clave: cooldown de cambio de coche ~40 s, mínimo de cambio de
cámara 8 s, cooldown de replay 12 s, umbral de batalla 1.2 s, SC de confianza ML
0.2–0.6. Todos los números están en `core/constants.md`, `incidentes/config.md`,
`autopilot/autopilot_settings.md` y en cada documento de módulo.

---

## 3. Cómo usar esta documentación

1. Empieza por **"Funciones esenciales"** de cada documento: son las que sostienen
   el funcionamiento.
2. Para **rehacer UI** usa `entradas/main.md`, `ui/*`, `overlays/*`, `themes/*`.
3. Para **rehacer la comunicación** usa `servicios/*` y `sharedmemory/*`.
4. Para **rehacer la lógica** usa `autopilot/*`, `incidentes/*`, `replays/*`.
5. Para **rehacer el aprendizaje** usa `core/*`.
6. Las **dependencias externas** de cada módulo están en la sección
   "Notas para la reescritura" de cada documento.
7. Revisa la sección final de este índice: **Hallazgos y riesgos conocidos**.

---

## 4. Índice de documentos

### Entradas
| Módulo | Documento |
|---|---|
| `src/main.py` (MainWindow, UI PyQt6) | [entradas/main.md](entradas/main.md) |
| `src/main_autonomous.py` (headless, comandos) | [entradas/main_autonomous.md](entradas/main_autonomous.md) |

### Servicios (`src/services/`) — fuentes de datos y estado
| Módulo | Documento |
|---|---|
| `service_initializer.py` (fábrica) | [servicios/service_initializer.md](servicios/service_initializer.md) |
| `lmu_client.py` (REST :6397) | [servicios/lmu_client.md](servicios/lmu_client.md) |
| `lmu_websocket_client.py` (WS :6398) | [servicios/lmu_websocket_client.md](servicios/lmu_websocket_client.md) |
| `race_data_service.py` (standings 2 Hz) | [servicios/race_data_service.md](servicios/race_data_service.md) |
| `telemetry_data_service.py` (SM impactos 10 Hz) | [servicios/telemetry_data_service.md](servicios/telemetry_data_service.md) |
| `hybrid_data_service.py` (fusión REST+SM) | [servicios/hybrid_data_service.md](servicios/hybrid_data_service.md) |
| `pinned_car_service.py` (lock de foco) | [servicios/pinned_car_service.md](servicios/pinned_car_service.md) |
| `driver_history_tracker.py` (historial piloto) | [servicios/driver_history_tracker.md](servicios/driver_history_tracker.md) |
| `overlay_server_service.py` (HTTP :8081) | [servicios/overlay_server_service.md](servicios/overlay_server_service.md) |
| `settings_service.py` (config JSON) | [servicios/settings_service.md](servicios/settings_service.md) |
| `incident_replay_controller.py` (replay REST) | [servicios/incident_replay_controller.md](servicios/incident_replay_controller.md) |
| `auto_replay_controller.py` (replay WS) | [servicios/auto_replay_controller.md](servicios/auto_replay_controller.md) |

### Autopilots (`src/autopilot/`) — núcleo de decisión
| Módulo | Documento |
|---|---|
| `driver_autopilot.py` (**AP piloto v1**) | [autopilot/driver_autopilot.md](autopilot/driver_autopilot.md) |
| `driver_autopilot_core.py` (base/bucle) | [autopilot/driver_autopilot_core.md](autopilot/driver_autopilot_core.md) |
| `driver_autopilot_learning.py` (mixin ML) | [autopilot/driver_autopilot_learning.md](autopilot/driver_autopilot_learning.md) |
| `driver_autopilot_v2.py` (AP piloto v2) | [autopilot/driver_autopilot_v2.md](autopilot/driver_autopilot_v2.md) |
| `camera_autopilot.py` (**AP cámara v1**) | [autopilot/camera_autopilot.md](autopilot/camera_autopilot.md) |
| `camera_autopilot_v2.py` (AP cámara v2) | [autopilot/camera_autopilot_v2.md](autopilot/camera_autopilot_v2.md) |
| `autopilot_settings.py` (config/flags) | [autopilot/autopilot_settings.md](autopilot/autopilot_settings.md) |
| `utils.py` (helpers, hilos seguros) | [autopilot/utils.md](autopilot/utils.md) |
| `adaptive_weights.py` (pesos adaptativos) | [autopilot/adaptive_weights.md](autopilot/adaptive_weights.md) |
| `battle_tracker.py` (batallas) | [autopilot/battle_tracker.md](autopilot/battle_tracker.md) |
| `candidate_selector.py` (selección final) | [autopilot/candidate_selector.md](autopilot/candidate_selector.md) |
| `class_focus_tracker.py` (balance de clases) | [autopilot/class_focus_tracker.md](autopilot/class_focus_tracker.md) |
| `hybrid_decision.py` (decisión híbrida Markov+ML) | [autopilot/hybrid_decision.md](autopilot/hybrid_decision.md) |
| `markov_spectator.py` (cadena de Markov) | [autopilot/markov_spectator.md](autopilot/markov_spectator.md) |
| `overtake_predictor.py` (predicción adelantamientos) | [autopilot/overtake_predictor.md](autopilot/overtake_predictor.md) |
| `race_data_buffer.py` (buffer productor-consumidor) | [autopilot/race_data_buffer.md](autopilot/race_data_buffer.md) |
| `race_phase_calculator.py` (fase de carrera) | [autopilot/race_phase_calculator.md](autopilot/race_phase_calculator.md) |
| `vectorized_scorer.py` (scoring numpy) | [autopilot/vectorized_scorer.md](autopilot/vectorized_scorer.md) |
| `scoring/base_scorer.py` | [autopilot/scoring_base_scorer.md](autopilot/scoring_base_scorer.md) |
| `scoring/enhanced_scorer.py` | [autopilot/scoring_enhanced_scorer.md](autopilot/scoring_enhanced_scorer.md) |
| `lstm_predictor.py` (modelo torch LSTM) | [autopilot/lstm_predictor.md](autopilot/lstm_predictor.md) |
| `lstm_integrator.py` (combina LSTM+scoring) | [autopilot/lstm_integrator.md](autopilot/lstm_integrator.md) |
| `lstm_data_collector.py` (datos de entrenamiento) | [autopilot/lstm_data_collector.md](autopilot/lstm_data_collector.md) |

### Core / ML (`src/core/`)
| Módulo | Documento |
|---|---|
| `constants.py` (**todas las constantes**) | [core/constants.md](core/constants.md) |
| `event_bus.py` (pub/sub singleton, 39 eventos) | [core/event_bus.md](core/event_bus.md) |
| `learning_engine.py` (sklearn: RF + scaler) | [core/learning_engine.md](core/learning_engine.md) |
| `feature_extractor.py` (41 features) | [core/feature_extractor.md](core/feature_extractor.md) |
| `feedback_evaluator.py` (Good/Bad) | [core/feedback_evaluator.md](core/feedback_evaluator.md) |
| `focus_signal_emitter.py` (señal Qt) | [core/focus_signal_emitter.md](core/focus_signal_emitter.md) |
| `ab_testing.py` (A/B variantes) | [core/ab_testing.md](core/ab_testing.md) |
| `metrics_dashboard.py` (métricas, informes) | [core/metrics_dashboard.md](core/metrics_dashboard.md) |

### Incidentes (`src/incidents/`)
| Módulo | Documento |
|---|---|
| `incident_detector.py` (pipeline) | [incidentes/incident_detector.md](incidentes/incident_detector.md) |
| `detectors.py` (9 detectores, umbrales) | [incidentes/detectors.md](incidentes/detectors.md) |
| `classifier.py` (clasificación, cooldown) | [incidentes/classifier.md](incidentes/classifier.md) |
| `score_engine.py` (score 8 factores) | [incidentes/score_engine.md](incidentes/score_engine.md) |
| `car_history.py` (`scan_history_for_earliest`) | [incidentes/car_history.md](incidentes/car_history.md) |
| `multi_car.py` (agrupación multi-coche) | [incidentes/multi_car.md](incidentes/multi_car.md) |
| `replay_manager.py` (FSM del replay) | [incidentes/replay_manager.md](incidentes/replay_manager.md) |
| `models.py` (dataclasses/enums) | [incidentes/models.md](incidentes/models.md) |
| `config.py` (constantes de detección) | [incidentes/config.md](incidentes/config.md) |

### Replays (`src/replays/`)
| Módulo | Documento |
|---|---|
| `incident_handler.py` (cola de incidentes) | [replays/incident_handler.md](replays/incident_handler.md) |
| `replay_handler.py` (instant replay por pasos) | [replays/replay_handler.md](replays/replay_handler.md) |
| `auto_replay_manager.py` (auto-replay cola) | [replays/auto_replay_manager.md](replays/auto_replay_manager.md) |
| `replay_events_store.py` (buffer 100 eventos) | [replays/replay_events_store.md](replays/replay_events_store.md) |

### Shared Memory (`src/sharedmemory/`)
| Módulo | Documento |
|---|---|
| `lmu_shared_memory_reader.py` (Win32, mock) | [sharedmemory/lmu_shared_memory_reader.md](sharedmemory/lmu_shared_memory_reader.md) |
| `lmu_sdk.py` (estructuras ctypes, tamaños) | [sharedmemory/lmu_sdk.md](sharedmemory/lmu_sdk.md) |

### Modelos (`src/models/`)
| Módulo | Documento |
|---|---|
| `race_car.py` | [modelos/race_car.md](modelos/race_car.md) |
| `driver_standing.py` (16 mixins de formato) | [modelos/driver_standing.md](modelos/driver_standing.md) |
| `base_mixins.py` (12 mixins con umbrales) | [modelos/base_mixins.md](modelos/base_mixins.md) |
| `hybrid_race_car.py` | [modelos/hybrid_race_car.md](modelos/hybrid_race_car.md) |
| `session_info.py` | [modelos/session_info.md](modelos/session_info.md) |
| `class_mapper.py` (colores/orden clases) | [modelos/class_mapper.md](modelos/class_mapper.md) |
| `camera_type.py` | [modelos/camera_type.md](modelos/camera_type.md) |
| `scoring_data.py` | [modelos/scoring_data.md](modelos/scoring_data.md) |
| `standings_entry.py` | [modelos/standings_entry.md](modelos/standings_entry.md) |
| `learning_data.py` (13 features, rewards) | [modelos/learning_data.md](modelos/learning_data.md) |

### UI (`src/ui/`, `src/overlays/`, `src/overlays_web/`, `src/themes/`)
| Módulo | Documento |
|---|---|
| `ui/dialogs.py` (StatsDialog 3 pestañas) | [ui/dialogs.md](ui/dialogs.md) |
| `ui/simple_main.py` | [ui/simple_main.md](ui/simple_main.md) |
| `overlays/banner.py` (lower-third) | [overlays/banner.md](overlays/banner.md) |
| `overlays/standings.py` (timing tower) | [overlays/standings.md](overlays/standings.md) |
| `overlays/focused.py` (panel coche enfocado) | [overlays/focused.md](overlays/focused.md) |
| `overlays/learning.py` (stats ML) | [overlays/learning.md](overlays/learning.md) |
| `overlays/incidents.py` (lista incidentes) | [overlays/incidents.md](overlays/incidents.md) |
| `overlays_web/*` (HTML/JS/CSS para OBS) | [overlays_web/overlays_web.md](overlays_web/overlays_web.md) |
| `themes/professional_theme.py` (3 paletas) | [themes/professional_theme.md](themes/professional_theme.md) |
| `translations.py` (ES/EN) | [converters/translations.md](converters/translations.md) |
| `converters/__init__.py` (formateo, colores) | [converters/converters.md](converters/converters.md) |

---

## 5. Dependencias externas (para la reescritura)

| Librería | Uso | Sustituible por |
|---|---|---|
| **PyQt6** | UI, overlays Qt, `QTimer`, señales | Qt (C++/C#), Electron, etc. |
| **numpy** | scoring vectorizado, parseo de shared memory | arrays nativos |
| **scikit-learn** | `RandomForestClassifier/Regressor` + `StandardScaler` (LearningEngine) | scikit-learn no tiene equivalente directo; reimplementar o usar ONNX/ML.NET/smile |
| **torch** | LSTM predictor (opcional) | equivalentes de DL del lenguaje |
| **requests** | cliente REST :6397 | lib HTTP nativa |
| **websockets** | cliente WS :6398 | lib WebSocket nativa |
| **pywin32** | shared memory Win32 (`OpenFileMappingW`, `MapViewOfFile`, `OpenEventW`) | P/Invoke / FFI del lenguaje |
| **loguru** | logging | logger nativo |
| **matplotlib + seaborn** | informes/dashboard (opcional) | charts nativos |
| **opencv-python** | análisis de replay (declarado; uso puntual) | — |

> El **sistema funciona en degradado sin ML**: `LearningEngine` y `LSTM` tienen
> fallbacks aleatorios/heurísticos documentados en `core/learning_engine.md` y
> `autopilot/lstm_predictor.md`. El núcleo esencial es REST + shared memory +
> heurística de scoring.

---

## 6. Hallazgos y riesgos conocidos

Detectados leyendo el código (referencias en cada documento):

- **Bugs reales documentados en los `.md`** (importantes al rehacer, no los
  reproduzcas):
  - `core/feedback_evaluator.md`: bug en `_detect_overtakes` que nunca detecta;
    `_check_nearby_incidents` siempre devuelve 0.
  - `core/feature_extractor.md`: `_current_state` nunca se asigna y
    `incident_gravity` es un placeholder 0.
  - `core/metrics_dashboard.md`: `get_summary()` devuelve valores fijos 0.
  - `autopilot/scoring_enhanced_scorer.md`: `proximity`/`position` son stubs 0.0.
  - `autopilot/lstm_predictor.md`: bugs detectados en el pipeline de predicción.
  - `modelos/race_car.md`: campos duplicados; `PACECAR` sin mapear en
    `class_mapper`; divergencia de `is_still_racing` entre clase y mixin.
- **Condiciones de carrera / diseño débil**:
  - `servicios/hybrid_data_service.md`: escrituras sin lock compartido.
  - `servicios/lmu_websocket_client.md`: cola `_message_queue` sin usar.
  - `servicios/incident_replay_controller.md`: doble toggle al volver a live.
  - `servicios/hybrid_data_service.md`: `raining_intensity` siempre = `raining`.
- **Versionado doble**: existen v1 y v2 de ambos autopilots; `main.py` usa v1
  (pero con `use_enhanced=True`). `driver_autopilot_v2` no llama a
  `super().start()` y no usa buffer ni EventBus.

---

## 7. Glosario rápido

| Término | Significado |
|---|---|
| **slot** | índice de vehículo en la parrilla (identificador usado en REST y SHM) |
| **SHM** | shared memory: `LMU_Data` / `LMU_Data_Event` (Win32) |
| **cycle** | parámetro REST que recalcula el punto de vista de la cámara |
| **FCY** | *Full Course Yellow* (bandera amarilla global) |
| **game_phase** | fase del juego; 5 = carrera verde, 6 = replay |
| **position_in_class** | posición dentro de la clase (calculada por `LmuClient`) |
| **car_class_order** | orden de visualización de clases de `ClassMapper` |
| **cooldown** | tiempo mínimo antes de repetir una acción (foco/cámara/replay) |
| **SWINGMAN** | cámara lateral de persecución (preset del juego) |
| **Good/Bad** | feedback humano que alimenta al aprendizaje (reforzamiento) |
| **experience** | registro de decisión + resultado que entrena los modelos |

---

## 8. Recomendaciones si se reescribe

1. **Mantén la separación de capas**: entradas → servicios → lógica → modelos.
2. **Modela el estado como datos inmutables** y evita los *singletons* con estado
   mutable que se entremezclan (`EventBus`, `focus_signal_emitter`).
3. **Implementa primero los fallbacks** (sin ML): el sistema ya funciona así.
4. **Diseña el buffer/telemetría con hilos desde el principio**; el mayor riesgo
   de regresión está en las condiciones de carrera del lado de datos.
5. **Tipa el contrato REST/WS/SHM** como estructuras (proto/JSON schema) para
   que el cambio de lenguaje no rompa el parseo.