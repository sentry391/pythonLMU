# Módulo Hybrid Decision (`autopilot/hybrid_decision.py`)

## Propósito
Sistema de decisión híbrido que combina tres señales — modelo Markov de espectador,
pesos adaptativos y predicciones ML — mediante coeficientes de mezcla aprendidos
(`mixing coefficients`) para decidir cámara o piloto a enfocar, y ajusta esos
coeficientes según retroalimentación (feedback).

## Rol en el sistema
- **Qué consume**: `AdaptiveWeightSystem` (de `autopilot.adaptive_weights`) y
  `MarkovSpectator` (de `autopilot.markov_spectator`). Un `learning_engine` opcional
  (ML) se referencia solo con el flag `_ml_available`.
- **Quién lo consume**: `autopilot/lstm_integrator.py` le inyecta
  `hybrid_decision_system` y llama `decide_camera` como decisión base para integrar
  predicciones LSTM; el `__main__` del propio archivo muestra uso con
  `AdaptiveWeightSystem(learning_rate=0.1)` y `MarkovSpectator()`.
- **Cuándo se ejecuta**: bajo demanda (cada ciclo de decisión del autopilot).
- **Dependencias**: `json`, `os`, `time`, `dataclasses`, `datetime`, `loguru`,
  módulos `autopilot.adaptive_weights` y `autopilot.markov_spectator`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `DecisionExplanation` | Dataclass con el detalle de una decisión: tipo (`camera`/`driver`), predichos de cada subsistema, contribuciones (pesos) y confianza final. `__str__` formatea la explicación en español. |
| `HybridAutopilotDecisionSystem` | Orquesta las tres señales, vota por pesos, ajusta coeficientes de mezcla con feedback y gestiona estado (persistencia, reset, métricas). |

## Inventario completo de funciones
### `DecisionExplanation`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `DecisionExplanation.__str__()` | Cadena multilínea descriptiva | — | `str` |

Campos dataclass: `timestamp=datetime.now()`, `decision_type=""`,
`decision_made=""`, `markov_contribution=0.0`, `adaptive_contribution=0.0`,
`ml_contribution=0.0`, `markov_prediction=""`, `adaptive_prediction=""`,
`ml_prediction=""`, `final_confidence=0.0`.

### `HybridAutopilotDecisionSystem`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(adaptive_weights, markov_spectator, learning_engine=None, learning_rate_coeff=0.05)` | Inicializa subsistemas, coeficientes de mezcla `{markov:0.3, adaptive:0.4, ml:0.3}`, tracking de rendimiento y flags | — | — |
| `decide_camera(situation, current_camera, features, ml_prediction="", ml_confidence=0.0)` | Decisión híbrida de cámara con voto ponderado | `str, str, Dict[str,float], str, float` | `str` (nombre de cámara) |
| `decide_driver(candidates_list, current_focus=0, features=None, ml_slot_predictions=None)` | Decisión híbrida de piloto a enfocar | `List[Dict], int, Dict, Optional[Dict[int,float]]` | `int` (slot id) |
| `update_after_feedback(decision_type, decision_made, feedback_score, phase_index=1, contributing_factors=None)` | Propaga feedback a pesos adaptativos, Markov, coeficientes de mezcla y métricas | `str, str, float, int, Optional[List[str]]` | `None` |
| `_update_mix_coefficients(decision_type, decision_made, feedback_score)` | Ajusta coeficientes de mezcla según acuerdo de cada sistema con la decisión | `str, str, float` | `None` |
| `_update_performance_tracking(decision_type, feedback_score)` | Media móvil de puntuación y contadores de éxito por sistema | `str, float` | `None` |
| `_get_markov_camera(situation, current_camera)` | Cámara recomendada por situación (mapa fijo) | `str, str` | `str` |
| `_get_markov_confidence(situation)` | Confianza de la predicción Markov (mapa fijo) | `str` | `float` |
| `_get_markov_driver_type()` | Tipo de piloto más interesante según distribución de estados de Markov | — | `str` |
| `_get_adaptive_camera(features, situation)` | Decisión de cámara por pesos adaptativos | `Dict[str,float], str` | `str` |
| `_get_adaptive_confidence(features)` | Confianza de la señal adaptativa | `Dict[str,float]` | `float` |
| `_get_adaptive_driver_scores(candidates, features)` | Scores por piloto usando pesos adaptativos (normalizados 0–1) | `List[Dict], Dict` | `Dict[int,float]` |
| `get_decision_explanation()` | Texto de la última decisión | — | `str` |
| `get_mix_coefficients()` | Copia de los coeficientes de mezcla | — | `Dict[str,float]` |
| `get_system_performance()` | Estadísticas por sistema (`avg_score`, `success_rate`, `total_decisions`) | — | `Dict[str,Dict[str,float]]` |
| `get_confidence_score(decision_type, candidate)` | Confianza media para una decisión similar (últimas 20) | `str, str` | `float` |
| `reset()` | Reinicia todo (coeficientes base, historiales, subsistemas) | — | `None` |
| `save_state(filepath)` | Guarda estado JSON + `_weights.json` + `_markov.json` | `str` | `None` |
| `load_state(filepath)` | Carga estado desde JSON | `str` | `bool` |
| `last_decision` (property) | Última `DecisionExplanation` | — | `Optional[DecisionExplanation]` |

## Funciones esenciales (explicación detallada)

### `decide_camera(situation, current_camera, features, ml_prediction, ml_confidence)`
- **Qué hace**: emite recomendación de cámara combinando 3 señales con voto ponderado.
- **Algoritmo**:
  1. Markov: cámara de `_get_markov_camera` y confianza de `_get_markov_confidence` (mapas fijos por situación).
  2. Adaptativo: `_get_adaptive_camera` (scoring con pesos) y `_get_adaptive_confidence` (media de features, clamp `[0.3, 1.0]`; sin features → 0.5).
  3. ML: solo se usa si `ml_confidence > 0.6`; si no, `effective_ml_conf = 0.0`.
  4. Voto: cada sistema suma `coeff * confidence` a la cámara que predijo. Sin candidatos → devuelve `current_camera`.
  5. Ganador: `max(candidates, key=...)`. `final_confidence = candidates[best] / sum(values)`.
  6. Registra `DecisionExplanation` en `_decision_history` (recorta a 200).
- **Por qué es imprescindible**: es la vía por la que se elige cámara en el sistema híbrido.
- **Efectos secundarios**: actualiza `_last_decision`, `_decision_history`, `logger.debug`.

### `decide_driver(candidates_list, current_focus, features, ml_slot_predictions)`
- **Qué hace**: elige `slot_id` a enfocar entre candidatos.
- **Algoritmo**: sin candidatos → `current_focus`. `candidates_list` son dicts con
  `slot_id` y `type` (`battle`, `leader`, `pitting`, `midpack`, `comeback`, `steady`,
  `incident`). Por candidato:
  - Markov: `markov_match = 1.0` si `candidate['type'] == markov_preferred_type`, si no `0.5`; aporta `coeff_markov * markov_match`.
  - Adaptativo: `adapt_score` de `_get_adaptive_driver_scores` (o `0.5` por defecto); aporta `coeff_adaptive * adapt_score`.
  - ML: `ml_score` de `ml_slot_predictions` (o `0.5`); aporta `coeff_ml * ml_score` si ML disponible; si no, aporta `(coeff_markov + coeff_adaptive) * 0.1`.
  - Ganador: `max(combined_scores, key=...) ∩ max()`. Sin scores → `current_focus`.
- **Por qué es imprescindible**: selecciona al piloto cameraman.
- **Efectos secundarios**: `logger.debug`.

### `update_after_feedback(...)` y `_update_mix_coefficients(...)`
- **Qué hace**: propaga feedback (0–1) a todo el sistema y **reaprende los coeficientes de mezcla**.
- **Algoritmo de `update_after_feedback`**: clamp `feedback_score` a `[0,1]`. Si hay
  `contributing_factors`, llama `adaptive_weights.update_weights(feedback, factors)`.
  Llama `markov_spectator.record_phase_outcome(phase_index, feedback > 0.5)`.
  Luego `_update_mix_coefficients` y `_update_performance_tracking`.
- **Algoritmo de `_update_mix_coefficients`** (uso de `_last_decision`):
  - `lr = learning_rate_coeff` (por defecto `0.05`).
  - `agreed` para cada sistema = su predicción == `decision_made`.
  - Si feedback > 0.7: `adjustment = +lr * feedback` si agreed, `-lr * 0.5` si no.
  - Si feedback < 0.4: `adjustment = -lr * (1 - feedback)` si agreed, `+lr * 0.3` si no.
  - Neutral: `adjustment = 0.0`.
  - Aplica `new_val = clamp(current + adjustment, 0.1, 0.7)` y **normaliza** dividiendo por la suma (suma total = 1.0).
  - Registra en `_coefficient_history` (recorta a 100).
- **Por qué es imprescindible**: es la mecánica de aprendizaje del sistema híbrido (refuerza sistemas acertados / castiga equivocados).
- **Efectos secundarios**: muta `_mix_coefficients`, historiales, tracking de rendimiento.

### `_get_adaptive_camera(features, situation)`
- **Qué hace**: scoring de cámaras con pesos adaptativos.
- **Fórmulas** (valores por defecto tomados de `weights.get(nombre, default)`):
  - `CLOSE  = proximity(1.3) * features['battle_intensity']`
  - `WIDE   = position(0.8) * features['gap_to_leader']`
  - `TRACK  = pace(0.6) * features['track_context']` (default 0.5)
  - `PIT    = storyline(0.5) * (1.0 if features['is_pitting'] else 0)`
  - Si máximo == 0 → `TRACK`; si no `max(scores, key=scores.get)`.

### `_get_adaptive_driver_scores(candidates, features)`
- **Qué hace**: scores normalizados por piloto.
- **Fórmula** por candidato:
  `score = proximity_score*proximity_w(1.3) + battle_score*battle_w(1.0) + position_score*position_w(0.8)`.
  Normalización: `score / (1.3 + 1.0 + 0.8)` (denominador fijo), o `0.5` si el denominador es 0. `features` no se usa en el cálculo.

### `save_state` / `load_state`
- Guarda en `filepath` (JSON): `mix_coefficients`, `coefficient_history[-50:]`,
  `performance_tracking`, `decision_count`. Además guarda pesos en
  `filepath.replace('.json', '_weights.json')` (vía `adaptive_weights.save_weights`)
  y Markov en `..._markov.json` (vía `markov_spectator.save`).
- Load lee los tres archivos; si el `.json` no existe devuelve `False` sin cargar nada.

## Constantes / config relevante
- Coeficientes iniciales: `{'markov': 0.3, 'adaptive': 0.4, 'ml': 0.3}`.
- `learning_rate_coeff` por defecto `0.05`.
- Umbrals ML en cámara: `ml_confidence > 0.6`.
- Límites de coeficientes: `min 0.1`, `max 0.7`; normalización a suma 1.0.
- Feedback: `> 0.7` = bueno, `< 0.4` = malo, `0.4–0.7` = neutro. Factor penalización desacuerdo bueno `-0.5`; refuerzo desacuerdo malo `+0.3`.
- `_decision_history` máx 200; `_coefficient_history` máx 100.
- Umbrales de éxito en rendimiento: `feedback > 0.6` cuenta éxito.
- Mapas fijos de `_get_markov_camera` / `_get_markov_confidence` (valores concretos).
- Mapas Markov->tipo en `_get_markov_driver_type` y Markov->cámara en `_get_markov_camera`.

## Notas para la reescritura
- Usa `dataclasses.dataclass` con `field(default_factory=...)` para los historiales.
- Persistencia triple en JSON (decisión + `_weights.json` + `_markov.json`); en otro
  lenguaje considerar un único archivo o un esquema estructurado.
- El peso ML se redistribuye como `(markov+adaptive)*0.1` cuando no hay ML: valor mágico a replicar.
- `time` se importa pero no se usa; `lstm_integrator` es el consumidor principal externo.
- `_update_performance_tracking` actualiza la media móvil con `avg += (score - avg)/n`.

## Advertencias / puntos de riesgo
- `_update_mix_coefficients` depende de `_last_decision` (si es `None`, retorna sin hacer nada) — asegurar que siempre se llame `decide_camera`/`decide_driver` antes del feedback.
- `decide_driver` no guarda explicación ni confianza (a diferencia de `decide_camera`): no alimenta `_decision_history`.
- `load_state` solo carga coeficientes/historial/rendimiento, no el `decision_count` guardado.
- En `__main__` de ejemplo el feedback valida `best == ml_pred` con `0.8`/`0.5`; es solo demo.

→ Volver al [índice](README.md)