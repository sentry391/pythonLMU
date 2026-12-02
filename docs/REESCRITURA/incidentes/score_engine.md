# IncidentScoreEngine (`incidents/score_engine.py`)

## Propósito
Asigna a cada incidente consolidado un **score numérico ponderado entre 0 y 100**
y una **prioridad de replay entre 0 y 100**, además de la severidad final. Es un
*port* de `broadcast/IncidentScoreEngine.h/cpp`.

## Rol en el sistema
- Lo consume `IncidentClassifier.process()` (por cada ACCIDENT emitido) y
  `IncidentDetector.analyze()` (llamada estática `severity_to_priority` para
  asignar prioridad a cualquier incidente, incluidos los ya agrupados).
- No tiene hilo propio; se ejecuta bajo demanda.
- Depende de: `config` (pesos y umbrales), `models`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `IncidentScoreResult` | Resultado de `evaluate`: `score`, `severity`, `replay_priority`. |
| `IncidentScoreEngine` | Calcula el score ponderado, la severidad y la prioridad de replay. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_clamp01(v)` | Clampa un valor a [0, 1]. | `v: float` | `float` |
| `IncidentScoreEngine.evaluate(inc, driver, state)` | Calcula score + severidad + prioridad de replay. | `inc: Incident, driver: Optional[DriverInfo], state: GameState` | `IncidentScoreResult` |
| `IncidentScoreEngine.score_label(score)` (static) | Etiqueta legible según el score. | `score: float` | `str` |
| `IncidentScoreEngine.magnitude_to_score(magnitude)` (static) | Normaliza magnitud a [0,1] contra `IMPACT_SEVERE_MAX`. | `magnitude: float` | `float` |
| `IncidentScoreEngine.severity_to_priority(type_, sev, multi_car)` (static) | Mapea tipo+severidad+multi-coche a prioridad de replay. | `type_: IncidentType, sev: Severity, multi_car: bool` | `float` |

## Funciones esenciales (explicación detallada)

### `IncidentScoreEngine.evaluate(inc, driver, state)`
- **Qué hace**: devuelve el resultado final de puntuación del incidente.
- **Algoritmo/pasos** (fórmula del score):
  1. `result = IncidentScoreResult()` (score 0, severidad LIGHT, prioridad 0).
  2. **Factores** (todos en [0,1]):
     - `damage_factor = clamp01(damage_accumulated_impact / MECH_DAMAGE_SEVERE (12.0))` si hay driver.
     - `detached_factor = 1.0` si `has_detached_parts` o cualquier `wheel_detached`; si no 0.0.
     - `blocked_factor = 1.0` si `driver.speed < MECH_STOPPED_SPEED (8.0)` y
       `not is_pitting` y `status == RUNNING`.
     - `stopped_factor = 1.0` si `type in (MECHANICAL, SLOW_CAR)`; si no 0.0.
     - `spin_factor = 1.0` si `type == SPIN`; si no 0.0.
     - `off_track_factor = 1.0` si `type == OFF_TRACK`; si no 0.0.
     - `wheel_lock_factor = 1.0` si `type == WHEEL_LOCK`; si no 0.0.
     - `impact_factor = magnitude_to_score(inc.magnitude) = clamp01(magnitude / 2.0)`.
  3. **Ponderación**:
     `total_weight = SCORE_WEIGHT_IMPACT + SCORE_WEIGHT_DAMAGE +
     SCORE_WEIGHT_DETACHED + SCORE_WEIGHT_OFFTRACK + SCORE_WEIGHT_STOPPED +
     SCORE_WEIGHT_SPIN + SCORE_WEIGHT_WHEEL_LOCK + SCORE_WEIGHT_TRACK_BLOCKING`
     (cada peso es 1.0, total = 8.0).
  4. `weighted = sum(factor_i * weight_i)` de las 8 componentes.
  5. `score = weighted * 100.0` si `total_weight > 0` (si no, 0).
  6. **Mínimos duros**: si `type == MECHANICAL` → `score = max(score, 45.0)`;
     si `inc.involved_drivers` → `score = max(score, 50.0)`.
  7. `result.score = clamp(score, 0, 100)`.
  8. **Severidad**:
     - Si `type == ACCIDENT`: por magnitud del impacto
       (`INC.magnitude >= IMPACT_SEVERE_MAX (2.0)` → CRITICAL; `>= 1.0` → SEVERE;
       `>= 0.3` → MODERATE; si no LIGHT).
     - Si no: por score (`>= SCORE_SEVERE_MAX (80)` → CRITICAL; `>= SCORE_ACCIDENT_MAX (60)` → SEVERE;
       `>= SCORE_INCIDENT_MAX (40)` → MODERATE; si no LIGHT).
  9. `result.replay_priority = severity_to_priority(inc.type, result.severity, bool(inc.involved_drivers))`.
  10. Devuelve `result`.
- **Por qué es imprescindible**: determina severidad y prioridad de replay y, por
  tanto, qué incidentes se reproducen automáticamente.
- **Efectos secundarios**: ninguno (función pura salvo lecturas).

### `IncidentScoreEngine.magnitude_to_score(magnitude)`
- **Qué hace**: normaliza la magnitud (en G) a [0,1].
- **Fórmula**: `0.0` si `magnitude <= 0`; si no `clamp01(magnitude / IMPACT_SEVERE_MAX)` con `IMPACT_SEVERE_MAX = 2.0`.

### `IncidentScoreEngine.severity_to_priority(type_, sev, multi_car)`
- **Qué hace**: prioridad de replay en [0,100].
- **Algoritmo/pasos** (orden de comprobación):
  1. `multi_car` → `REPLAY_PRIORITY_MULTICAR (100.0)` (siempre gana).
  2. `type == SPIN` → `REPLAY_PRIORITY_SPIN (70.0)`.
  3. `type == OFF_TRACK` → `REPLAY_PRIORITY_MAJOR_OFFTRACK (60.0)` si `sev` es SEVERE/CRITICAL, si no `REPLAY_PRIORITY_OFFTRACK (40.0)`.
  4. `type in (MECHANICAL, SLOW_CAR)` → `REPLAY_PRIORITY_MECHANICAL (30.0)`.
  5. `type == WHEEL_LOCK` → `REPLAY_PRIORITY_WHEEL_LOCK (20.0)`.
  6. `type == PIT_STOP` → `REPLAY_PRIORITY_PIT (25.0)`.
  7. Por severidad (ACCIDENT y resto): CRITICAL → `REPLAY_PRIORITY_CRITICAL (95.0)`;
     SEVERE → `REPLAY_PRIORITY_MAJOR (90.0)`; MODERATE → `REPLAY_PRIORITY_ACCIDENT (80.0)`;
     LIGHT → `REPLAY_PRIORITY_MINOR (20.0)`.

### `IncidentScoreEngine.score_label(score)`
- **Qué hace**: etiqueta de clasificación legible.
- **Algoritmo**: `>= 80` → "Critical accident"; `>= 60` → "Severe accident";
  `>= 40` → "Accident"; `>= 20` → "Incident"; si no "Minor event".

## Constantes / config relevante
- Pesos (todos 1.0): `SCORE_WEIGHT_IMPACT`, `SCORE_WEIGHT_DAMAGE`,
  `SCORE_WEIGHT_DETACHED`, `SCORE_WEIGHT_OFFTRACK`, `SCORE_WEIGHT_STOPPED`,
  `SCORE_WEIGHT_SPIN`, `SCORE_WEIGHT_WHEEL_LOCK`, `SCORE_WEIGHT_TRACK_BLOCKING`.
- Umbrales de score: `SCORE_MINOR_MAX=20`, `SCORE_INCIDENT_MAX=40`,
  `SCORE_ACCIDENT_MAX=60`, `SCORE_SEVERE_MAX=80`.
- Umbrales de impacto: `IMPACT_SEVERE_MAX=2.0`, `IMPACT_MODERATE_MAX=1.0`,
  `IMPACT_LIGHT_MAX=0.3`.
- Mecánica bloqueo: `MECH_DAMAGE_SEVERE=12.0`, `MECH_STOPPED_SPEED=8.0`.
- Prioridades: `REPLAY_PRIORITY_MULTICAR=100`, `CRITICAL=95`, `MAJOR=90`,
  `SEVERE=90`, `ACCIDENT=80`, `SPIN=70`, `MAJOR_OFFTRACK=60`, `OFFTRACK=40`,
  `PARTIAL_OFFTRACK=30`, `MECHANICAL=30`, `MINOR=20`, `WHEEL_LOCK=20`, `PIT=25`.
- Mínimos duros: 45 para MECHANICAL y 50 para incidentes multi-coche.

## Notas para la reescritura
- Solo stdlib (`dataclasses`, `typing`) y paquete `incidents`.
- La función es pura: ideal como función libre o clase con únicamente constantes.
- En otros lenguajes conviene exponer la fórmula como datos (tabla de pesos) para
  permitir ajustes sin tocar código.

## Advertencias / puntos de riesgo
- Con pesos todos a 1.0, `weighted` es simplemente la media de los 8 factores por
  el nº de componentes realmente evaluadas: aumentar el nº de factores de un
  ACCIDENT (p. ej. modifiers) sube automáticamente el score.
- Los mínimos duros (45/50) no se reflejan en `score_label` de forma perfecta:
  un MECHANICAL con score 45 cae en la etiqueta "Accident" (`>= 40`).
- `score` y severidad de ACCIDENT dependen de la magnitud del impacto, pero los
  ACCIDENT de `SuddenStopDetector` llevan `magnitude = min(peak/200, 1.0)`, que
  casi nunca llega a 2.0 → severidad suele ser LIGHT/MODERATE por ese camino.
- `REPLAY_PRIORITY_SEVERE` (90) está definido pero nunca se usa en el código
  (el caso SEVERE cae en `REPLAY_PRIORITY_MAJOR`).

→ Volver al [índice](README.md)