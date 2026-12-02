# Constants (`core/constants.py`)

## Propósito
Concentra todas las constantes globales del sistema LMU Broadcasting (cámaras,
autopilot, scoring, detección, aprendizaje, red, clases de coche, fases de juego,
replay, frecuencias) en un único módulo de configuración.

## Rol en el sistema
- **Qué lo consume**: el resto de módulos del sistema (autopilot, scoring,
  learning, battle tracker, detectores, servicios de red) que importan constantes.
- **Qué consume él**: solo `enum.Enum` de la Stdlib (importado aunque no se usa
  ningún Enum en el archivo).
- **Cuándo se ejecuta**: solo en el import (definiciones a nivel de módulo).
- **Dependencias importantes**: ninguna.

## Clases y objetos
No hay clases. El archivo define únicamente constantes a nivel de módulo.

## Inventario completo de funciones
No hay funciones.

## Constantes / config relevante — TODAS con su valor

### Cámaras
| Constante | Valor |
|---|---|
| `DEFAULT_CAMERAS` | `["CIRCUITO", "Piloto", "PITSTOP", "Parachoques", "Persecucion"]` |
| `CAMERA_PRIORITIES["race_leader"]` | `["CIRCUITO", "ONBOARD"]` |
| `CAMERA_PRIORITIES["battle"]` | `["CIRCUITO", "ONBOARD", "PARACHOQUES"]` |
| `CAMERA_PRIORITIES["pit_stop"]` | `["PITSTOP"]` |
| `CAMERA_PRIORITIES["incident"]` | `["CIRCUITO", "ONBOARD"]` |
| `CAMERA_PRIORITIES["fcy"]` | `["CIRCUITO"]` |
| `CAMERA_PRIORITIES["default"]` | `["CIRCUITO", "ONBOARD", "PARACHOQUES"]` |
| `CAMERA_PROBABILITIES["normal_circuit"]` | `90` (90% CIRCUITO) |
| `CAMERA_PROBABILITIES["normal_pilot"]` | `10` (10% PILOTO) |
| `CAMERA_PROBABILITIES["battle_close"]` | `15` (15% PILOTO en batalla cerrada) |
| `CAMERA_PROBABILITIES["battle_medium"]` | `7` (7% PILOTO en batalla media) |
| `CAMERA_PROBABILITIES["gt3_circuit"]` | `95` (95% CIRCUITO para GT3) |

### Autopilot
| Constante | Valor |
|---|---|
| `DEFAULT_DRIVER_INTERVAL` | `10` |
| `DEFAULT_CAMERA_INTERVAL` | `15` |
| `DEFAULT_RANDOM_INTERVAL` | `(8, 15)` |
| `MIN_STAY_TIMES["Start"]` | `2.0` |
| `MIN_STAY_TIMES["MidRace"]` | `4.0` |
| `MIN_STAY_TIMES["ClosingLaps"]` | `6.0` |
| `MIN_STAY_TIMES["Finish"]` | `10.0` |
| `MIN_STAY_TIMES["PostRace"]` | `3.0` |
| `CHANGE_RATIOS["Start"]` | `1.10` |
| `CHANGE_RATIOS["MidRace"]` | `1.25` |
| `CHANGE_RATIOS["ClosingLaps"]` | `1.15` |
| `CHANGE_RATIOS["Finish"]` | `1.30` |
| `CHANGE_RATIOS["DEFAULT"]` | `1.20` |

### Scoring
| Constante | Valor |
|---|---|
| `SCORING_WEIGHTS["battle"]` | `1.0` |
| `SCORING_WEIGHTS["overtake"]` | `1.0` |
| `SCORING_WEIGHTS["position"]` | `0.8` |
| `SCORING_WEIGHTS["pace"]` | `0.6` |
| `SCORING_WEIGHTS["storyline"]` | `0.5` |
| `SCORING_WEIGHTS["cluster_bonus"]` | `0.7` |
| `SCORING_WEIGHTS["trending"]` | `0.5` |
| `SCORING_WEIGHTS["proximity"]` | `1.3` |
| `SCORING_WEIGHTS["prediction"]` | `1.3` |
| `SCORING_WEIGHTS["closing_laps"]` | `1.2` |
| `SCORING_WEIGHTS["urgency"]` | `1.0` |
| `SCORING_WEIGHTS["fuel"]` | `0.5` |
| `SCORING_WEIGHTS["consistency"]` | `0.5` |
| `SCORING_WEIGHTS["volatility"]` | `0.5` |
| `SCORING_BASE["min_score"]` | `0` |
| `SCORING_BASE["max_score"]` | `100` |
| `SCORING_BASE["default_score"]` | `50` |

### Battle Tracker
| Constante | Valor |
|---|---|
| `BATTLE_THRESHOLD_SECONDS` | `1.5` |
| `BATTLE_INTENSE_THRESHOLD` | `0.5` |
| `BATTLE_HISTORY_LENGTH` | `20` |

### Overtake Predictor
| Constante | Valor |
|---|---|
| `MAX_LAP_HISTORY` | `5` |
| `OVERTAKE_PREDICTION_LIKELIHOOD["imminent"]` | `0.9` |
| `OVERTAKE_PREDICTION_LIKELIHOOD["close"]` | `0.75` |
| `OVERTAKE_PREDICTION_LIKELIHOOD["medium"]` | `0.5` |
| `OVERTAKE_PREDICTION_LIKELIHOOD["slow"]` | `0.3` |
| `OVERTAKE_PREDICTION_LIKELIHOOD["low"]` | `0.1` |

### Detección
| Constante | Valor |
|---|---|
| `SPEED_DROP_THRESHOLD_KPH` | `50.0` |
| `G_FORCE_THRESHOLD` | `3.0` |
| `IMPACT_COOLDOWN_SECONDS` | `2.0` |

### Aprendizaje
| Constante | Valor |
|---|---|
| `MIN_TRAINING_SAMPLES` | `100` |
| `ML_CONFIDENCE_THRESHOLD` | `0.6` |
| `LEARNING_MAX_MEMORY` | `2000` |
| `AUTO_SAVE_THRESHOLD` | `500` |

### Caché
| Constante | Valor |
|---|---|
| `FEATURE_CACHE_TTL` | `0.5` (segundos) |
| `FEATURE_CACHE_MAX_SIZE` | `100` |

### Red
| Constante | Valor |
|---|---|
| `DEFAULT_API_PORT` | `6397` |
| `DEFAULT_WS_PORT` | `6398` |
| `DEFAULT_OVERLAY_PORT` | `8081` |
| `RATE_LIMIT_PER_SECOND` | `30` |

### Clases de coche
| Constante | Valor |
|---|---|
| `CAR_CLASSES` | `["Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GTE", "GT3", "Unknown"]` |
| `CAR_CLASS_ORDER["Hypercar"]` | `0` |
| `CAR_CLASS_ORDER["LMP2_ELMS"]` | `1` |
| `CAR_CLASS_ORDER["LMP2"]` | `2` |
| `CAR_CLASS_ORDER["LMP3"]` | `3` |
| `CAR_CLASS_ORDER["GTE"]` | `4` |
| `CAR_CLASS_ORDER["GT3"]` | `5` |
| `CAR_CLASS_ORDER["Unknown"]` | `6` |

### Sectores
| Constante | Valor |
|---|---|
| `SECTORS` | `["S1", "S2", "S3"]` |
| `SECTOR_FLAG_NONE` | `0` |
| `SECTOR_FLAG_GREEN` | `1` |
| `SECTOR_FLAG_YELLOW` | `2` |

### Fases de juego (Game Phases)
| Constante | Valor |
|---|---|
| `GAME_PHASE_COUNTDOWN` | `1` |
| `GAME_PHASE_FORMATION` | `2` |
| `GAME_PHASE_GRID` | `3` |
| `GAME_PHASE_RACING` | `5` |
| `GAME_PHASE_FINISH` | `6` |

### Replay
| Constante | Valor |
|---|---|
| `REPLAY_BUFFER_SECONDS` | `5` (segundos antes del incidente) |
| `REPLAY_DURATION_SECONDS` | `10` |
| `REPLAY_COOLDOWN_SECONDS` | `5` |

### Hybrid Data Service (frecuencias)
| Constante | Valor |
|---|---|
| `API_UPDATE_HZ` | `5` |
| `SM_UPDATE_HZ` | `50` |
| `MAIN_LOOP_HZ` | `10` |

## Funciones esenciales (explicación detallada)
No aplica: el módulo solo declara constantes; no hay lógica ejecutable.

## Notas para la reescritura
- Dependencia única: `from enum import Enum` (importado pero sin uso). Puede omitirse.
- Es un archivo de configuración de valores mágicos centralizado: al portar, cada
  constante debe mapearse a la tabla de configuración equivalente (p. ej. archivo de
  config/env en otro lenguaje).
- Comentarios inline aclaran unidades/contexto (porcentajes, segundos, Hz) — usar como
  referencia semántica.
- Nota de consistencia: `LEARNING_MAX_MEMORY` (2000) difiere del default del
  `LearningEngine` (`max_memory=1000`); y `MIN_TRAINING_SAMPLES` (100) coincide con
  `_training_threshold` del engine. `AUTO_SAVE_THRESHOLD` (500) coincide con el
  default del engine. `ML_CONFIDENCE_THRESHOLD` (0.6) es independiente del umbral
  `0.4` usado internamente en `predict_best_camera`.
- `CAMERA_PRIORITIES` usa `"ONBOARD"`/`"PARACHOQUES"` que no están en
  `DEFAULT_CAMERAS` (`"CIRCUITO", "Piloto", "PITSTOP", "Parachoques", "Persecucion"`):
  son catálogos distintos.

## Advertencias / puntos de riesgo
- `from enum import Enum` es un import muerto (no se define ningún Enum).
- No hay sección por tipo de constante; la organización es solo por comentarios de
  bloque (`# ============ CÁMARA...`).
- `CAR_CLASS_ORDER` no incluye `LMP3` como clave de orden con el mismo nombre de la
  clase (sí está `LMP3` con orden 3) — el listado es coherente con `CAR_CLASSES`.
- Varios valores son números mágicos de dominio (puertos 6397/6398/8081, Hz de
  actualización) que deben preservarse exactos para compatibilidad con los
  servicios externos (API, WebSocket, overlay).

→ Volver al [índice](README.md)