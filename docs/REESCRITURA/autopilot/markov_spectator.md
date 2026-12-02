# Módulo Markov Spectator (`autopilot/markov_spectator.py`)

## Propósito
Modelo de espectador basado en **cadenas de Markov** que modela los estados de carrera
(`battle_close`, `battle_overtake`, `leader_dominant`, `pit_action`, `mid_pack_fight`,
`comeback`, `steady_cruise`, `incident`) con recompensas por estado, y predice qué
coches serán más interesantes de ver (engagement) usando la matriz de transición
aprendida.

## Rol en el sistema
- **Qué consume**: solo stdlib (`random`, `json`, `os`, `typing`,
  `collections.defaultdict`) y `loguru`.
- **Quién lo consume**: `autopilot/hybrid_decision.py` inyecta un `MarkovSpectator` y
  usa `get_state_distribution()`, `record_phase_outcome(...)`, `reset()`, `save()`,
  `load()`. Su `__main__` de ejemplo lo muestra combinado con `AdaptiveWeightSystem`.
- **Cuándo se ejecuta**: `record_transition` se llama ante cada cambio de estado;
  `predict_next_states`, `get_expected_engagement`, `classify_race_state` y
  `get_most_engaging_cars` bajo demanda en el ciclo de decisión; `adapt_phase_weights`
  no existe aquí (esa parte está en `adaptive_weights`).
- **Dependencias importantes**: ninguna externa; `random` se importa pero **no se usa**.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `MarkovSpectator` | Matriz de transición 8×8, contadores de transición, recompensas por estado, historial de estados, engagement por coche y estados por coche; aprendizaje con suavizado de Laplace, predicción de horizonte con descuento y clasificación de estado de carrera. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(learning_rate=0.05)` | Inicializa matriz/contadores/recompensas/historiales | `float` | — |
| `record_transition(from_state, to_state)` | Registra transición y actualiza probabilidades | `str, str` | `None` |
| `_update_transition_probs(state)` | Recalcula fila de la matriz con suavizado de Laplace | `str` | `None` |
| `predict_next_states(current_state, top_k=3)` | Estados más probables a continuación | `str, int` | `List[Tuple[str,float]]` |
| `get_expected_engagement(current_state, horizon=3)` | Engagement esperado de los próximos N pasos (DP con descuento) | `str, int` | `float` |
| `update_car_engagement(slot_id, state)` | Engagement del coche como media ponderada de sus últimos estados | `int, str` | `None` |
| `get_most_engaging_cars(slot_ids, top_k=3)` | Top coches por engagement (default 0.5 si desconocido) | `List[int], int` | `List[Tuple[int,float]]` |
| `classify_race_state(gap_to_next, position, total_cars, is_pitting=False, position_change=0, has_incident=False)` | Clasifica el estado de carrera de un coche | `float, int, int, bool, int, bool` | `str` |
| `get_state_distribution()` | Distribución de los últimos 100 estados | — | `Dict[str,float]` |
| `get_summary()` | Resumen legible (transiciones, distribución, top engaging) | — | `str` |
| `save(filepath)` | Persiste modelo a JSON | `str` | `None` |
| `load(filepath)` | Carga modelo y reconstruye la matriz | `str` | `bool` |
| `reset()` | Restaura todo a ceros | — | `None` |

## Funciones esenciales (explicación detallada)

### `record_transition(from_state, to_state)` y `_update_transition_probs(state)`
- **Qué hace**: aprendizaje de la matriz.
- **Algoritmo**: si un estado no está en `STATES`, ignora. Incrementa
  `_transition_counts[from][to]`, `_total_transitions`, appenda `to_state` a
  `_state_history` (máx 500) y rehace la fila con **suavizado de Laplace**:
  `P(next) = (count[next] + 1) / (total + len(STATES))` = `(count+1)/(total+8)`.
- **Por qué es imprescindible**: sin él la matriz queda en ceros y ninguna predicción funciona.
- **Nota**: `_learning_rate` (0.05) se guarda en el constructor pero **no se usa** en
  `record_transition` (el aprendizaje es por conteo+Laplace).

### `predict_next_states(current_state, top_k=3)`
- Devuelve las `top_k` filas de mayor probabilidad de la matriz para ese estado,
  ordenadas descendente. Sin estado → `[]`.

### `get_expected_engagement(current_state, horizon=3)`
- **Qué hace**: valor esperado de engagement sobre `horizon` pasos con descuento.
- **Algoritmo (programación dinámica)**:
  1. `expected = recompensa_estado_actual` (de `_state_rewards`, default 0.5).
  2. `discount = 0.8`. Para `step = 1..horizon`: `step_reward = Σ prob * recompensa(sig_estado)`;
     `expected += discount^step * step_reward`; luego propaga las probabilidades un paso
     más (`new_probs[next_next] += prob * next_prob`).
  3. Devuelve `expected / (horizon + 1)` (normaliza).
- **Por qué es imprescindible**: cuantifica la "borro de interés" a futuro de un estado.

### `classify_race_state(gap_to_next, position, total_cars, is_pitting, position_change, has_incident)`
- **Qué hace**: mapea variables de carrera a un estado de Markov.
- **Orden de evaluación (importante)**:
  1. `has_incident` → `"incident"`.
  2. `is_pitting` → `"pit_action"`.
  3. `gap_to_next < 1.0` → `"battle_overtake"` si `position_change > 0`, si no `"battle_close"`.
  4. `position <= 3` **y** `gap_to_next > 5.0` → `"leader_dominant"`.
  5. `position_change >= 2` → `"comeback"`.
  6. `4 <= position <= 10` **y** `gap_to_next < 3.0` → `"mid_pack_fight"`.
  7. resto → `"steady_cruise"`.
  `total_cars` se acepta pero **no se usa**.
- **Por qué es imprescindible**: es la interfaz que traduce la telemetría a estados.

### `update_car_engagement(slot_id, state)`
- **Qué hace**: actualiza engagement del coche.
- **Algoritmo**: appenda estado al historial del coche (máx 20). Calcula media ponderada
  donde `weight = (i+1)/len(history)` (los estados más recientes pesan más):
  `engagement = Σ weight * recompensa(estado) / Σ weight`.
- **Por qué es imprescindible**: de aquí sale el ranking de coches interesantes.

### `get_state_distribution()`
- Distribución empírica sobre `_state_history[-100:]` (últimos 100 estados); si vacío,
  devuelve `{estado: 0.0}`.

### `save` / `load`
- `save`: JSON con `transition_counts`, `state_rewards`, `state_history[-200:]`,
  `car_engagement`, `car_state_history` (claves a `str`, valores `[-20:]`),
  `total_transitions`. Crea directorio con `os.makedirs(... or ".", exist_ok=True)`.
- `load`: lee JSON, rellena campos y **reconstruye** la matriz llamando
  `_update_transition_probs` para cada estado; `_car_state_history` se convierte
  de `str->int`. `transition_matrix` no se persiste (se deriva de los contadores).

## Constantes / config relevante
- `STATES = ["battle_close","battle_overtake","leader_dominant","pit_action","mid_pack_fight","comeback","steady_cruise","incident"]` (8 estados, índice 0-7).
- `learning_rate` por defecto `0.05` (no usado por el aprendizaje).
- `_state_rewards`: `battle_close=0.9`, `battle_overtake=1.0`, `leader_dominant=0.4`,
  `pit_action=0.7`, `mid_pack_fight=0.6`, `comeback=0.85`, `steady_cruise=0.2`, `incident=0.95`.
- Suavizado de Laplace: `+1` al conteo y `+len(STATES)` al total (es decir `+8`).
- `_state_history` máx 500; `car_state_history` por coche máx 20.
- `get_expected_engagement`: `horizon` por defecto 3, `discount = 0.8`.
- `classify_race_state`: umbrales `gap < 1.0` (battle), `gap > 5.0` (dominante),
  `position <= 3`, `position_change >= 2`, `4 <= position <= 10` con `gap < 3.0`.
- `get_state_distribution` ventana de 100.
- Default de engagement desconocido: `0.5`.

## Notas para la reescritura
- Solo stdlib + `loguru` — portación trivial.
- `defaultdict(list)` para `_car_state_history`; tras `load` se recrea con
  `defaultdict(list, {int(k): v ...})`.
- La matriz se puede representar como `floats[8][8]`, contadores `int[8][8]`, recompensas `float[8]`, arrays para historiales.
- `random` está importado pero no se usa en el módulo (candidato a eliminar).
- El despliegue de "learning_rate" es engañoso: el aprendizaje real es por conteo de transiciones + Laplace + recompensas fijas.

## Advertencias / puntos de riesgo
- `_get_markov_driver_type` en `hybrid_decision` depende de que la distribución devuelva
  las claves exactas de `STATES`.
- Si nunca se llama `record_transition`, la matriz queda toda a ceros y
  `predict_next_states` devuelve estados con probabilidad 0 (léase: cualquier estado).
- `total_cars` de `classify_race_state` es un parámetro muerto.
- En `load`, si el JSON carece de alguna clave se usan los valores por defecto actuales; no hay validación de consistencia (p. ej. recompensas editadas a mano).
- `get_expected_engagement` parte de la recompensa del propio estado además de las futuras; la normalización `/(horizon+1)` produce valores < 1.

→ Volver al [índice](README.md)