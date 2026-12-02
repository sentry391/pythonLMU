# Módulo Candidate Selector (`autopilot/candidate_selector.py`)

## Propósito
Es el selector del piloto focalizado dentro del autopilot: aplica prioridad de coche
fijado (`pinned`), predicción ML opcional, modo aleatorio y selección estándar con
histéresis para evitar cambios de foco frecuentes.

## Rol en el sistema
- **Qué consume**: `AutopilotCandidate` (dataclass de `autopilot/driver_autopilot.py`)
  y `models.race_car.RaceCar`. El `learning_engine` opcional debe implementar
  `predict_best_driver(features, last_focus_slot, candidate_slot_ids)`.
- **Quién lo consume**: es el módulo encargado de la elección del candidato (usado por
  el flujo del driver autopilot); en el código actual no se observa ningún import
  externo (ningún módulo lo importa en esta entrega), está preparado para ser consumido.
- **Cuándo se ejecuta**: bajo demanda, por ciclo de decisión del autopilot.
- **Dependencias**: `typing`, `loguru`, `random`, `datetime`, `AutopilotCandidate`
  (de `driver_autopilot`), `RaceCar` (de `models.race_car`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `CandidateSelector` | Gestiona el estado de último foco (`_last_focus_slot`, `_last_focus_change_time`), umbral de confianza ML, modo random y ejecuta la lógica de selección en 4 pasos. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(learning_engine=None, ml_confidence_threshold=0.2, random_mode=False)` | Configura motor ML, umbral y modo aleatorio | `Any, float, bool` | — |
| `select_candidate(candidates, cars, pinned_car_id=None)` | Selección principal: pinned → ML → random → estándar | `List[AutopilotCandidate], List[RaceCar], Optional[int]` | `Optional[AutopilotCandidate]` |
| `_select_with_ml(candidates, cars)` | Selección vía `learning_engine.predict_best_driver` | `List[AutopilotCandidate], List[RaceCar]` | `Optional[AutopilotCandidate]` |
| `_select_standard(candidates)` | Selección estándar con histéresis sobre `_last_focus_slot` | `List[AutopilotCandidate]` | `Optional[AutopilotCandidate]` |
| `update_last_focus(slot_id)` | Actualiza `_last_focus_slot` y `_last_focus_change_time` | `int` | `None` |
| `set_learning_engine(engine)` | Sustituye el motor ML | `Any` | `None` |
| `set_random_mode(enabled)` | Activa/desactiva modo aleatorio | `bool` | `None` |

## Funciones esenciales (explicación detallada)

### `select_candidate(candidates, cars, pinned_car_id=None)`
- **Qué hace**: decide el mejor candidato a enfocar con prioridades en cascada.
- **Algoritmo**:
  1. Si la lista está vacía → `None`.
  2. **Pinned car**: si `pinned_car_id > 0`, devuelve el candidato con ese slot si existe.
  3. **ML**: si hay `learning_engine`, intenta `_select_with_ml`; si devuelve candidato, gana.
  4. **Random mode**: `random.choice(candidates[:5])` (top 5).
  5. **Estándar**: `_select_standard(candidates)` con histéresis.
- **Por qué es imprescindible**: es el punto único de decisión del foco de cámara/coche.
- **Efectos secundarios**: `logger.info` en selecciones ML.

### `_select_with_ml(candidates, cars)`
- **Qué hace**: delega en el motor ML.
- **Algoritmo**: `features = {}` (placeholder, comentado "would need proper feature extraction"). Llama `learning_engine.predict_best_driver(features, self._last_focus_slot, [c.slot_id for c in candidates])` → `(predicted_slot, confidence)`. Si `predicted_slot` y `confidence >= ml_confidence_threshold` (0.2) y el slot aparece en candidates, devuelve ese candidato. Loguea si el slot ML no está en candidates. Cualquier excepción → `warning` y `None`.
- **Por qué es imprescindible**: integra el refuerzo ML en la selección.
- **Efectos secundarios**: `logger.info`/`logger.warning`.

### `_select_standard(candidates)`
- **Qué hace**: selección por score con histéresis (evita oscilar entre pilotos).
- **Algoritmo**:
  1. `best = candidates[0]` (se asume lista ordenada por score desc; el módulo **no ordena**).
  2. Si hay `_last_focus_slot > 0`: busca su `score`; solo cambia si `best.score > current_score * 1.2` (factor 1.2 = +20%).
  3. Si no supera el 1.2×, se mantiene el foco actual (busca el candidato de `_last_focus_slot`); si no está en la lista, `None`.
  4. Sin foco previo → `best`.
- **Por qué es imprescindible**: da estabilidad al foco de cámara.
- **Efectos secundarios**: ninguno.

### `update_last_focus(slot_id)`
- **Qué hace**: registra el foco actual y su timestamp (información que `_select_standard`
  usa; el timestamp no se lee en este módulo, solo se guarda).

## Constantes / config relevante
- `ml_confidence_threshold` por defecto `0.2` (la confianza ML debe ser ≥ umbral).
- Factor de histéresis: `1.2` (el nuevo candidato debe superar en ≥20% al actual).
- `random_mode`: elige de `candidates[:5]`.
- `features = {}` siempre vacío en `_select_with_ml`.
- El motor ML debe exponer `predict_best_driver(features, last_focus_slot, candidate_slot_ids)` devolviendo `(slot_id, confidence)`.

## Notas para la reescritura
- Dependencia circular potencial: `candidate_selector` importa `AutopilotCandidate` de
  `driver_autopilot`, y `driver_autopilot` consume el selector — respetar el orden de imports.
- `_select_standard` asume candidatos ya ordenados por score descendente; si otro
  lenguaje no garantiza el orden, ordenar explícitamente.
- Trivial de portar: solo `random`, `datetime`, `typing`, `loguru`.

## Advertencias / puntos de riesgo
- Si el foco actual no está en la lista de candidatos y nadie le supera en 1.2×, se devuelve `None` (el llamador debe manejar "mantener foco anterior").
- `cars` se pasa a `_select_with_ml` pero no se usa (parámetro muerto por ahora).
- `_last_focus_change_time` se actualiza pero nunca se lee dentro del selector.
- La cardinalidad `maxicandidates[:5]` en modo random depende de que la lista venga ordenada.

→ Volver al [índice](README.md)