# Config (`incidents/config.py`)

## Propósito
Único repositorio de constantes, umbrales, tiempos de *debounce* y pesos de score
del motor de incidentes, de modo que no haya números mágicos repartidos por los
detectores. Los valores espejan exactamente la implementación C++ de referencia
(`broadcast/IncidentConfig.h`).

## Rol en el sistema
- Lo importan todos los módulos de `incidents` como alias `C` (`from incidents
  import config as C`) y por nombre (`from incidents import config as C`).
- No tiene hilo propio ni dependencias; es una colección de constantes.
- Debe mantenerse sincronizado con la implementación C++ de referencia.

## Clases y objetos
No define clases: es un módulo plano de constantes con secciones comentadas.

## Inventario completo de funciones
No define funciones ni métodos: solo constantes a nivel de módulo.

## Constantes / config relevante (todas con valor)

### Motor principal / gate
| Constante | Valor | Uso |
|---|---|---|
| `GREEN_FLAG_PHASE` | `5` | Única fase que abre el motor (gate de `IncidentDetector`). |
| `SAFETY_CAR_PHASE` | `6` | FCY/safety car: NO abre el motor. |

### ImpactDetector
| Constante | Valor | Uso |
|---|---|---|
| `IMPACT_MIN_MAGNITUDE` | `0.15` | Magnitud mínima (G) para considerar un impacto. |
| `IMPACT_LIGHT_MAX` | `0.3` | Umbral LIGERO (≥ → MODERATE). |
| `IMPACT_MODERATE_MAX` | `1.0` | Umbral MODERADO (≥ → SEVERE). |
| `IMPACT_SEVERE_MAX` | `2.0` | Umbral SEVERO (≥ → CRITICAL); también divide `magnitude_to_score`. |
| `IMPACT_HYSTERESIS_SECONDS` | `0.25` | Ventana de histéresis por `last_impact_et`. |
| `IMPACT_CORRELATION_WINDOW` | `0.5` | Ventana para correlacionar impactos de dos coches. |

### OffTrackDetector (legacy, no usado por SurfaceDetector)
| Constante | Valor |
|---|---|
| `OFFTRACK_DEBOUNCE_FRAMES` | `10` |
| `OFFTRACK_DEBOUNCE_SECONDS` | `1.5` |
| `OFFTRACK_PARTIAL_WHEELS` | `2.0` |
| `OFFTRACK_EXCURSION_WHEELS` | `3.0` |

### SpinDetector
| Constante | Valor | Uso |
|---|---|---|
| `SPIN_YAW_RATE_CORRECTION` | `0.6` | Cota de "Correction" y re-armado. |
| `SPIN_YAW_RATE_OVERSTEER` | `1.2` | Cota de "Oversteer". |
| `SPIN_YAW_RATE_SEMI` | `2.0` | Cota de "Half spin". |
| `SPIN_YAW_RATE_FULL` | `3.5` | Cota de "Full spin". |
| `SPIN_HEADING_DELTA_SEMI` | `1.6` | Acumulación de heading para half spin. |
| `SPIN_HEADING_DELTA_FULL` | `4.5` | Acumulación de heading para full spin. |
| `SPIN_DEBOUNCE_SECONDS` | `2.0` | Cooldown entre emisiones. |
| `SPIN_MIN_SPEED` | `15.0` | Velocidad mínima para evaluar. |
| `SPIN_PRIMARY_MIN_MAGNITUDE` | `0.7` | Magnitud mínima para que el spin sea ACCIDENT primario. |

### SuddenStopDetector + corroboración de coche parado
| Constante | Valor | Uso |
|---|---|---|
| `MECH_STOPPED_SPEED` | `8.0` | Bajo este umbral el coche se considera bloqueado. |
| `MECH_STOPPED_SECONDS` | `8.0` | Tiempo parado para corroborar ACCIDENT. |
| `MECH_DAMAGE_SEVERE` | `12.0` | Divide `damage_accumulated_impact` en el score. |

### MultiCarDetector
| Constante | Valor |
|---|---|
| `GROUPING_TIME_WINDOW` | `0.5` |
| `GROUPING_DISTANCE_METERS` | `30.0` |
| `GROUPING_TIME` | `0.5` (alias sin uso) |
| `GROUPING_DISTANCE` | `30.0` (alias sin uso) |
| `MULTICAR_MIN_CARS` | `2` |

### Score Engine — pesos
| Constante | Valor |
|---|---|
| `SCORE_WEIGHT_IMPACT` | `1.0` |
| `SCORE_WEIGHT_DAMAGE` | `1.0` |
| `SCORE_WEIGHT_DETACHED` | `1.0` |
| `SCORE_WEIGHT_OFFTRACK` | `1.0` |
| `SCORE_WEIGHT_STOPPED` | `1.0` |
| `SCORE_WEIGHT_SPIN` | `1.0` |
| `SCORE_WEIGHT_WHEEL_LOCK` | `1.0` |
| `SCORE_WEIGHT_TRACK_BLOCKING` | `1.0` |

### Score Engine — umbrales de score
| Constante | Valor | Uso |
|---|---|---|
| `SCORE_MINOR_MAX` | `20.0` | Etiqueta "Incident". |
| `SCORE_INCIDENT_MAX` | `40.0` | ≥ → MODERATE / "Accident". |
| `SCORE_ACCIDENT_MAX` | `60.0` | ≥ → SEVERE / "Severe accident". |
| `SCORE_SEVERE_MAX` | `80.0` | ≥ → CRITICAL / "Critical accident". |

### Prioridades de replay
| Constante | Valor |
|---|---|
| `REPLAY_PRIORITY_MULTICAR` | `100.0` |
| `REPLAY_PRIORITY_CRITICAL` | `95.0` |
| `REPLAY_PRIORITY_MAJOR` | `90.0` |
| `REPLAY_PRIORITY_SEVERE` | `90.0` (sin uso en código) |
| `REPLAY_PRIORITY_ACCIDENT` | `80.0` |
| `REPLAY_PRIORITY_SPIN` | `70.0` |
| `REPLAY_PRIORITY_MAJOR_OFFTRACK` | `60.0` |
| `REPLAY_PRIORITY_OFFTRACK` | `40.0` |
| `REPLAY_PRIORITY_PARTIAL_OFFTRACK` | `30.0` (sin uso en código) |
| `REPLAY_PRIORITY_MECHANICAL` | `30.0` |
| `REPLAY_PRIORITY_MINOR` | `20.0` |
| `REPLAY_PRIORITY_WHEEL_LOCK` | `20.0` |
| `REPLAY_PRIORITY_PIT` | `25.0` |

### Pipeline v3 — SurfaceDetector
| Constante | Valor | Uso |
|---|---|---|
| `SURFACE_DEBOUNCE_FRAMES` | `6` (sin uso directo) |
| `SURFACE_DEBOUNCE_MS` | `400` | Debounce inicial fuera de pista (ms). |
| `SURFACE_DEBOUNCE_SECONDS` | `1.5` | Cooldown entre reportes. |
| `SURFACE_PARTIAL_WHEELS` | `2` | Ruedas para "Partial off-track". |
| `SURFACE_EXCURSION_WHEELS` | `3` | Ruedas para "Off track". |
| `SURFACE_PARTIAL_SEVERITY` | `0.5` | Magnitud parcial. |
| `SURFACE_EXCURSION_SEVERITY` | `0.7` | Magnitud excursión. |
| `SURFACE_GRAVEL_SEVERITY` | `0.8` | Magnitud gravel. |
| `SURFACE_FULL_SEVERITY` | `0.9` | Magnitud off-track total. |

### Pipeline v3 — DamageDetector / StoppedDetector
| Constante | Valor |
|---|---|
| `DAMAGE_DENT_SEVERE` | `2` |
| `DAMAGE_DEBOUNCE_SECONDS` | `2.0` |
| `DAMAGE_MAGNITUDE_DETACHED` | `0.5` |
| `DAMAGE_MAGNITUDE_DENT` | `0.3` |
| `STOPPED_SPEED` | `8.0` |
| `STOPPED_DURATION` | `3.0` |
| `STOPPED_MAGNITUDE` | `0.5` |
| `STOPPED_CAR_SPEED` | `10.0` (sin uso directo) |
| `STOPPED_CAR_DURATION` | `3.0` (sin uso directo) |
| `STOPPED_CAR_FROZEN_TRACK_DELTA` | `0.1` (sin uso directo) |
| `STOPPED_CAR_FROZEN_SECONDS` | `3.0` (sin uso directo) |

### Pipeline v3 — MechanicalDetector
| Constante | Valor |
|---|---|
| `MECHANICAL_SLOW_SPEED` | `45.0` |
| `MECHANICAL_SLOW_DURATION` | `5.0` |
| `MECHANICAL_RACING_SPEED` | `80.0` |
| `MECHANICAL_DEBOUNCE_SECONDS` | `8.0` |
| `MECHANICAL_MAGNITUDE_DETACHED` | `0.9` |
| `MECHANICAL_MAGNITUDE_SLOW` | `0.6` |

### Sudden stop (frenazo)
| Constante | Valor |
|---|---|
| `SUDDEN_STOP_DROP_THRESHOLD` | `80.0` |
| `SUDDEN_STOP_PEAK_RESET_SPEED` | `30.0` |
| `SUDDEN_STOP_PEAK_TIMEOUT` | `8.0` |
| `SUDDEN_STOP_STOPPED_MAX` | `30.0` |
| `SUDDEN_STOP_CONFIRM_FRAMES` | `3` |

### WheelLockDetector
| Constante | Valor |
|---|---|
| `WHEEL_LOCK_RATIO` | `0.45` |
| `WHEEL_LOCK_MIN_SPEED` | `30.0` |
| `WHEEL_LOCK_MIN_BRAKE` | `0.2` |
| `WHEEL_LOCK_WHEEL_RADIUS` | `0.32` (metros) |
| `WHEEL_LOCK_DEBOUNCE_SECONDS` | `3.0` |

### IncidentClassifier
| Constante | Valor |
|---|---|
| `IMPACT_TIMEOUT` | `10.0` (sin uso directo) |
| `MECHANICAL_IMPACT_EXCLUSION_SECONDS` | `10.0` (sin uso directo) |
| `ACCIDENT_CORROBORATION_DAMAGE` | `0.15` |
| `EPISODE_MIN_INTERVAL` | `6.0` |
| `PRIMARY_PRIORITY_ACCIDENT` | `1` |
| `PRIMARY_PRIORITY_OFFTRACK` | `2` |
| `PRIMARY_PRIORITY_MECHANICAL` | `3` |
| `PRIMARY_PRIORITY_SPIN` | `4` |

## Notas para la reescritura
- Módulo plano: en otros lenguajes podría ser un *settings/record* inmutable o un
  archivo de configuración tipado con validación.
- Las constantes marcadas "sin uso directo" existen por fidelidad al C++, no son
  consumidas por el código actual (revisar antes de descartarlas).
- Dependencia cero: seguro para importar desde cualquier parte.

## Advertencias / puntos de riesgo
- Nada valida que los valores sigan siendo coherentes entre sí (p. ej.
  `SURFACE_DEBOUNCE_MS` y `SURFACE_DEBOUNCE_SECONDS` coexisten con unidades
  distintas: 400 ms vs 1.5 s).
- `OFFTRACK_*` (legacy) no lo usa `SurfaceDetector`, que usa `SURFACE_*`.
- `STOPPED_CAR_*` no lo usa `StoppedDetector`, que usa `STOPPED_*`.
- `REPLAY_PRIORITY_SEVERE` y `REPLAY_PRIORITY_PARTIAL_OFFTRACK` están definidas
  pero nunca se retornan desde `score_engine`.

→ Volver al [índice](README.md)