# AutopilotSettings (`autopilot/autopilot_settings.py`)

## Propósito
Define la configuración y los presets del autopilot: modo de operación, clases habilitadas, tiempos por coche, cooldown anti-"bouncing", pesos de cada factor de decisión y configuración de exclusión. Incluye el registro de historial de focos (`FocusHistoryEntry`).

## Rol en el sistema
- Es consumido por el autopilot (driver/cámara) para leer pesos, cooldowns y clases habilitadas, y para obtener presets por modo.
- Se ejecuta bajo demanda (datos de configuración, no ejecución).
- Sin dependencias externas (stdlib: `dataclasses`, `typing`, `enum`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `AutopilotMode` | Enum de modos de autopilot. |
| `AutopilotSettings` | Dataclass con toda la configuración y generación de presets. |
| `FocusHistoryEntry` | Entrada de historial de focos (quién fue enfocado y durante cuánto). |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `AutopilotMode` | Enum con 5 modos | Valores: `BALANCED="Balanced"`, `LEADER_ONLY="LeaderOnly"`, `MAX_ACTION="MaxAction"`, `WHOLE_GRID="WholeGrid"`, `CUSTOM="Custom"` | — |
| `AutopilotSettings.get_weights` | Pesos como dict | — | `Dict[str, float]` |
| `AutopilotSettings.get_cooldown_config` | Config de cooldown como dict | — | `Dict[str, any]` |
| `AutopilotSettings.get_preset` (static) | Genera settings para un modo | `mode: AutopilotMode` | `AutopilotSettings` |
| `FocusHistoryEntry.duration` (property) | Duración del foco | — | `float` (segundos) |

## Funciones esenciales (explicación detallada)

### `AutopilotSettings.get_weights()`
- Devuelve dict con las claves usadas por el sistema de decisión y su mapeo desde atributos:
  | Clave del dict | Atributo | Valor default |
  |---|---|---|
  | `battle` | `weight_battle` | 1.0 |
  | `overtake` | `weight_overtake` | 1.0 |
  | `position` | `weight_leader` | 0.8 |
  | `pace` | `weight_best_lap` | 0.6 |
  | `storyline` | `weight_storyline` | 0.5 |
  | `cluster_bonus` | `weight_cluster` | 0.7 |
  | `trending` | `weight_trending` | 0.5 |
  | `proximity` | `weight_proximity` | 1.3 |
  | `prediction` | `weight_prediction` | 1.3 |
  | `closing_laps` | `weight_closing_laps` | 1.2 |
  | `urgency` | `weight_urgency` | 1.0 |
  | `fuel` | `weight_fuel` | 0.5 |
  | `consistency` | `weight_consistency` | 0.5 |
  | `volatility` | `weight_volatility` | 0.5 |

### `AutopilotSettings.get_cooldown_config()`
- Devuelve `{"cooldown_seconds": 40, "intensity_threshold": 0.8, "enabled": True}`.

### `AutopilotSettings.get_preset(mode)` (static)
- Devuelve una instancia de `AutopilotSettings` personalizada por modo:
  - `LEADER_ONLY`: foco extremo al líder (`weight_leader=2.0`), batalla/overtake bajos (0.2), lo demás reducido.
  - `MAX_ACTION`: máxima acción (`weight_battle=2.0`, `weight_overtake=2.0`, `weight_prediction=2.0`, `weight_proximity=1.8`, `weight_cluster=1.5`, etc.).
  - `WHOLE_GRID`: tiempos por coche más cortos (`min_seconds_per_car=5`, `max_seconds_per_car=10`), pesos balanceados en torno a 0.8–1.0.
  - Cualquier otro (incluido `BALANCED` y `CUSTOM`) → `AutopilotSettings()` (valores por defecto).

### `FocusHistoryEntry.duration`
- `end_time - start_time` si `end_time > 0`; si no, `time.time() - start_time` (foco aún activo).

## Constantes / config relevante
### Modos (`AutopilotMode`)
`BALANCED="Balanced"`, `LEADER_ONLY="LeaderOnly"`, `MAX_ACTION="MaxAction"`, `WHOLE_GRID="WholeGrid"`, `CUSTOM="Custom"`.

### Defaults de `AutopilotSettings`
| Atributo | Valor | Uso |
|---|---|---|
| `mode` | `AutopilotMode.BALANCED` | Modo activo |
| `enabled_classes` | `{"Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GTE", "GT3"}` | Clases seguidas |
| `min_seconds_per_car` | `8` | Mínimo de tiempo por coche |
| `max_seconds_per_car` | `15` | Máximo de tiempo por coche |
| `cooldown_seconds` | `40` | Segundos antes de poder refocalizar un coche |
| `cooldown_intensity_threshold` | `0.8` | Saltar cooldown si intensidad de batalla ≥ esto |
| `enable_cooldown` | `True` | Cooldown activo |
| `cooldown_hard_exclude` | `True` | Exclusión dura de focos recientes |
| `weight_battle` | `1.0` | Peso de batalla |
| `weight_overtake` | `1.0` | Peso de adelantamientos |
| `weight_leader` | `0.8` | Peso del líder (→ clave `position`) |
| `weight_best_lap` | `0.6` | Peso de mejor vuelta (→ `pace`) |
| `weight_storyline` | `0.5` | Peso de historia/narrativa |
| `weight_cluster` | `0.7` | Peso de clúster (→ `cluster_bonus`) |
| `weight_trending` | `0.5` | Peso de tendencia |
| `weight_proximity` | `1.3` | Peso de proximidad |
| `weight_prediction` | `1.3` | Peso de predicción |
| `weight_closing_laps` | `1.2` | Peso de vueltas finales |
| `weight_urgency` | `1.0` | Peso de urgencia |
| `weight_fuel` | `0.5` | Peso de combustible |
| `weight_consistency` | `0.5` | Peso de consistencia |
| `weight_volatility` | `0.5` | Peso de volatilidad |
| `excluded_car_ids` | `set()` | IDs de coches excluidos |
| `enable_immediate_change` | `True` | Permitir cambio inmediato de foco |
| `enable_alerts` | `True` | Alertas habilitadas |

### Valores clave de los presets (solo diferencias respecto al default)
- **LEADER_ONLY**: `weight_battle=0.2`, `weight_overtake=0.2`, `weight_leader=2.0`, `weight_best_lap=0.1`, `weight_storyline=0.1`, `weight_cluster=0.3`, `weight_trending=0.3`, `weight_proximity=0.5`, `weight_prediction=0.5`, `weight_closing_laps=0.5`, `weight_urgency=0.5`.
- **MAX_ACTION**: `weight_battle=2.0`, `weight_overtake=2.0`, `weight_leader=0.3`, `weight_best_lap=1.5`, `weight_storyline=1.0`, `weight_cluster=1.5`, `weight_trending=1.5`, `weight_proximity=1.8`, `weight_prediction=2.0`, `weight_closing_laps=1.5`, `weight_urgency=1.5`.
- **WHOLE_GRID**: `min_seconds_per_car=5`, `max_seconds_per_car=10`, `weight_battle=0.8`, `weight_overtake=0.8`, `weight_leader=0.5`, `weight_best_lap=0.8`, `weight_storyline=0.8`, `weight_cluster=1.0`, `weight_trending=0.8`, `weight_proximity=1.0`, `weight_prediction=1.0`, `weight_closing_laps=0.8`, `weight_urgency=0.8`.
- Los tres presets mantienen `weight_fuel=0.5`, `weight_consistency=0.5`, `weight_volatility=0.5`.

## Notas para la reescritura
- Sin dependencias externas; dataclasses + enum. Equivalencia directa a structs/records + enums en otros lenguajes.
- El mapeo de `get_weights()` renombra claves: `position` ← `weight_leader`, `pace` ← `weight_best_lap`, `cluster_bonus` ← `weight_cluster`. Respetar ese mapeo porque el sistema de decisión consume las claves del dict.
- `FocusHistoryEntry.duration` importa `time` dentro del property (import perezoso) — detalle de estilo.
- `enabled_classes` y `excluded_car_ids` son `Set` (de `typing`); en otros lenguajes usar sets/tablas hash.

## Advertencias / puntos de riesgo
- **No existe flag `LMU_USE_LSTM` en este archivo.** Si ese flag existe en el proyecto, vive en otra configuración (env/otro módulo) y debe localizarse fuera de este archivo.
- `cooldown_hard_exclude` está definido pero `get_cooldown_config()` **no lo devuelve** (solo `cooldown_seconds`, `intensity_threshold`, `enabled`).
- `get_preset` para `CUSTOM` devuelve los defaults de `BALANCED` (no hay rama propia); la personalización CUSTOM debe hacerse mutando la instancia.
- `get_cooldown_config` está anotado `Dict[str, any]` (con `any` minúscula); no es un error de runtime pero es una anotación informal.
- `FocusHistoryEntry.end_time = 0.0` como centinela de "aún enfocado" — frágil si se asigna `0.0` explícitamente.

→ Volver al [índice](README.md)