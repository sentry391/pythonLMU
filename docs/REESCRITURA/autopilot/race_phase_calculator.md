# Módulo Race Phase Calculator (`autopilot/race_phase_calculator.py`)

## Propósito
Determina la fase actual de la carrera (Start, MidRace, ClosingLaps, Finish, PostRace)
en función de las vueltas completadas, y proporciona multiplicadores de peso por fase
para el scoring, tiempo mínimo de permanencia en foco (matching C#) y reglas de fuerza
de cámara al líder en fases finales.

## Rol en el sistema
- **Qué consume**: `models.race_car.RaceCar`, `models.session_info.SessionInfo`.
- **Quién lo consume**: `driver_autopilot_core.py` instancia `RacePhaseCalculator()`
  (fácil enhanced) y `driver_autopilot.py` importa `RacePhase` (línea 40).
  El resto del autopilot usa los multiplicadores para ponderar scores.
- **Cuándo se ejecuta**: cada ciclo de update (`update_phase(cars, session_info)`) y
  consultas bajo demanda (`get_phase_weights`, `get_min_stay_time`,
  `should_force_focus_to_leader`).
- **Dependencias importantes**: `enum`, `loguru`, modelos `RaceCar`/`SessionInfo`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `RacePhase` | `Enum` con valores: `START="Start"`, `MID_RACE="MidRace"`, `CLOSING_LAPS="ClosingLaps"`, `FINISH="Finish"`, `POST_RACE="PostRace"`. |
| `RacePhaseCalculator` | Estado `_current_phase`, `_laps_completed`, `_total_laps`; decide fase, entrega pesos, tiempo mínimo y reglas de fuerza al líder. |

## Inventario completo de funciones
### `RacePhase` (Enum)
Valores: `START="Start"`, `MID_RACE="MidRace"`, `CLOSING_LAPS="ClosingLaps"`,
`FINISH="Finish"`, `POST_RACE="PostRace"`.

### `RacePhaseCalculator`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__()` | Estado inicial: `_current_phase=START`, `_laps_completed=0`, `_total_laps=None` | — | — |
| `current_phase` (property) | Fase actual | — | `RacePhase` |
| `laps_completed` (property) | Vueltas completadas | — | `int` |
| `laps_remaining` (property) | `total_laps - laps_completed` o `None` si sin total | — | `Optional[int]` |
| `update_phase(cars, session_info=None)` | Calcula vueltas completadas, total de vueltas si disponible y llama `_determine_phase` | `List[RaceCar], Optional[SessionInfo]` | `None` |
| `_determine_phase()` | Asigna `_current_phase` según vueltas | — | `None` |
| `get_phase_weights()` | Multiplicadores por fase para 10 factores | — | `Dict[str,float]` |
| `get_min_stay_time()` | Tiempo mínimo en segundos según fase (match C#) | — | `float` |
| `should_force_focus_to_leader(cars)` | Regla de fuerza de cámara al líder en FINISH/CLOSING_LAPS | `List[RaceCar]` | `Optional[RaceCar]` |
| `__str__()` | Resumen `"Phase: {value} (Lap {n}[, {m} laps remaining])"` | — | `str` |

## Funciones esenciales (explicación detallada)

### `update_phase(cars, session_info)` y `_determine_phase()`
- **Qué hace**: actualiza el estado de fase.
- **Algoritmo de `update_phase`**: si `cars` vacío, retorna. `_laps_completed = max(c.laps_completed)`
  (vuelta del líder). Si `_total_laps` es `None` y hay `session_info` con
  `maximum_laps > 0` → `_total_laps = int(maximum_laps)`; si solo tiene `end_event_time`
  no hace nada (tiempo no usado). Llama `_determine_phase`.
- **Algoritmo de `_determine_phase`**:
  - `laps_completed <= 2` → `START`.
  - Si `laps_remaining` conocido:
    - `<= 0` → `POST_RACE`
    - `== 1` → `FINISH`
    - `<= 5` → `CLOSING_LAPS`
    - resto → `MID_RACE`
  - Si desconocido (sin total): `laps_completed > 5` → `MID_RACE`, si no `START`.
- **Por qué es imprescindible**: todas las ponderaciones de scoring dependen de la fase.

### `get_phase_weights()`
- **Qué hace**: devuelve multiplicadores por factor según `_current_phase`.
- **Tablas** (factores → valor por fase):

| Factor | START | MID_RACE | CLOSING_LAPS | FINISH | (post) |
|---|---|---|---|---|---|
| `proximity` | 1.5 | 1.2 | 1.3 | 1.4 | — |
| `cluster_bonus` | 1.4 | 1.1 | 1.0 | 0.8 | — |
| `position` | 1.0 | 0.9 | 1.3 | 1.5 | 1.0 |
| `battle` | 1.3 | 1.2 | 1.4 | 1.5 | — |
| `overtake` | 1.2 | 1.0 | 1.3 | 1.4 | — |
| `focus_fast` | 0.5 | 0.8 | 0.6 | 0.4 | — |
| `focus_slow` | 1.2 | 1.0 | 0.7 | 0.5 | 0.3 |
| `pace` | 0.8 | 0.9 | 1.0 | 1.1 | — |
| `fuel` | 0.3 | 0.4 | 0.6 | 0.5 | — |
| `consistency` | 0.5 | 0.6 | 0.7 | 0.8 | — |

En fase `POST_RACE` (else) solo se definen `position=1.0` y `focus_slow=0.3`.

### `get_min_stay_time()`
- **Qué hace**: segundos mínimos de foco según fase (matching el C# original).
- **Valores**: `START=2.0`, `MID_RACE=4.0`, `CLOSING_LAPS=6.0`, `FINISH=10.0`,
  `POST_RACE=3.0`; default `4.0`.

### `should_force_focus_to_leader(cars)`
- **Qué hace**: decide si forzar cámara al líder.
- **Algoritmo**: solo en `FINISH` o `CLOSING_LAPS`; si no, `None`. Filtra coches que no
  pitan (`not c.pitting`). Líder = coche con menor `time_behind_leader`. En `FINISH`,
  si hay ≥ 2 coches válidos y el gap entre 2º y 1º es `< 3.0`, devuelve el líder.
  En `CLOSING_LAPS` **no hay condición extra** → también devuelve el líder (en realidad
  la rama de `CLOSING_LAPS` cae al `return None` final, porque solo `FINISH` tiene la
  condición interna).
- **Por qué es imprescindible**: produce cobertura dramática del final de carrera.
- **Efectos secundarios**: ninguno.

## Constantes / config relevante
- Umbrales de vueltas en `_determine_phase`: `<=2` START, `>5` para MidRace sin total,
  `<=5` CLOSING_LAPS, `==1` FINISH, `<=0` POST_RACE.
- `get_min_stay_time`: `{START:2.0, MID_RACE:4.0, CLOSING_LAPS:6.0, FINISH:10.0, POST_RACE:3.0}`, default `4.0`.
- Fuerza al líder: solo `FINISH`/`CLOSING_LAPS`; gap < `3.0` s entre 1º y 2º en FINISH.
- `session_info.maximum_laps` convertido a `int`.

## Notas para la reescritura
- Solo stdlib + `loguru` + modelos. Trivial de portar (enum + ramas if).
- La tabla de pesos es la parte esencial: replicarla literalmente.
- `update_phase` ignora `end_event_time` (no implementa carreras por tiempo aunque el
  código lo menciona): en reescritura, decidir si se soporta ese modo.

## Advertencias / puntos de riesgo
- `_determine_phase` usa `max(c.laps_completed)` sobre TODOS los coches; si algún coche
  encabezado devuelve un valor raro, corrompe la fase.
- `POST_RACE` tiene solo 2 pesos (position, focus_slow): cualquier factor faltante da
  `KeyError` si el score lo requiere — verificar con `get` en el consumidor.
- `should_force_focus_to_leader` en `CLOSING_LAPS` en realidad **nunca** fuerza el líder
  (falta la lógica de la rama); es un comportamiento actual del código, no un bug
  documentado como intencional.

→ Volver al [índice](README.md)