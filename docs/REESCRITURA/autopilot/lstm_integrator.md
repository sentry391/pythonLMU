# LSTMIntegrator (`autopilot/lstm_integrator.py`)

## Propósito
Integra las predicciones del `LSTMPredictor` con el sistema de decisión híbrido existente (cámara/driver), produciendo decisiones proactivas "hacia delante": combina el score base de los scorers con ajustes por predicciones LSTM (overtake, ritmo, riesgo de incidente, tendencia de batalla) y decisiones de cámara cuando hay riesgo inminente.

## Rol en el sistema
- Consume: `lstm_predictor` (objeto con `get_prediction`, `get_high_incident_risk`, `get_top_overtake_candidates`) y opcionalmente `hybrid_decision_system` (objeto con `decide_camera(...)`).
- Es consumido por: la capa de decisión del autopilot (candidatos y cámara).
- Se ejecuta bajo demanda, en cada ciclo de selección de foco/cámara.
- Sin dependencias externas más allá de `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `LSTMIntegrator` | Fusiona predicciones LSTM con el sistema híbrido y mide la precisión de las predicciones. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `LSTMIntegrator.__init__` | Configura peso y confianza mínima | `lstm_predictor, hybrid_decision_system=None, lstm_weight=0.25, min_confidence=0.6` | — |
| `LSTMIntegrator.get_integrated_driver_scores` | Scores de conductores combinados | `candidates: List, current_focus: int, features: Dict[str, float]` | `Dict[int, float]` |
| `LSTMIntegrator.get_integrated_camera_decision` | Decisión de cámara combinada | `situation: str, current_camera: str, features: Dict[str, float], ml_prediction: str = "", ml_confidence: float = 0.0` | `str` (nombre de cámara) |
| `LSTMIntegrator.update_feedback` | Registra acierto/fallo de predicción | `was_correct: bool, prediction_type: str` | `None` |
| `LSTMIntegrator.lstm_accuracy` (propiedad) | Precisión = correctas/totales | — | `float` |
| `LSTMIntegrator.get_stats` | Estadísticas de integración | — | `Dict[str, Any]` |

## Funciones esenciales (explicación detallada)

### `LSTMIntegrator.get_integrated_driver_scores(candidates, current_focus, features)`
- **Qué hace**: combina el score base de cada candidato con un ajuste LSTM, ponderado por `_lstm_weight`.
- **Algoritmo/pasos**:
  1. Para cada `candidate` (dict): `slot_id = candidate.get('slot_id', 0)` (salta si 0). `base_score = candidate.get('score', 0.5)`.
  2. `lstm_pred = self._lstm.get_prediction(slot_id)`.
  3. Solo si `lstm_pred` existe y `lstm_pred.confidence >= self._min_confidence` (0.6):
     - `_lstm_total_predictions += 1`.
     - `overtake_probability > 0.7` → `+20 * overtake_probability`.
     - `pace_trend == "improving"` → `+10`.
     - `incident_probability > 0.6` → `-15 * incident_probability` (penalización).
     - `+ battle_intensity_trend * 10` (puede ser negativo con tanh).
  4. `final_score = base_score * (1 - _lstm_weight) + lstm_adjustment * _lstm_weight`; `scores[slot_id] = max(0, final_score)`.
- **Nota**: `current_focus` y `features` se aceptan pero **no se usan** en esta función.
- **Por qué es imprescindible**: da el peso a las predicciones de futuro dentro del scoring sin sustituir al sistema existente.
- **Efectos secundarios**: muta `_lstm_total_predictions`.

### `LSTMIntegrator.get_integrated_camera_decision(...)`
- **Qué hace**: obtiene decisión base del sistema híbrido y la sobreescribe si LSTM detecta contenido de alto valor.
- **Algoritmo/pasos**:
  1. `base_camera = current_camera`; si hay `_hybrid`, `base_camera = _hybrid.decide_camera(situation, current_camera, features, ml_prediction, ml_confidence)`.
  2. `high_risk_cars = _lstm.get_high_incident_risk(threshold=0.7)`; `overtake_candidates = _lstm.get_top_overtake_candidates(limit=3)`.
  3. Reglas:
     - Si `high_risk_cars` y `situation != "incident"` → `"CIRCUITO"` (vista general).
     - Si no, si `overtake_candidates[0][1] > 0.8` y `base_camera != "Piloto"` → `"Piloto"`.
     - Si no, `lstm_camera = base_camera`.
  4. Si `lstm_camera != base_camera` → `_lstm_total_predictions += 1` (cuenta la decisión).
- **Por qué es imprescindible**: encamina la cámara a contenido proactivo (riesgo/adelantamiento) que el sistema reactivo no vería a tiempo.

### `LSTMIntegrator.update_feedback(was_correct, prediction_type)` / `lstm_accuracy`
- Incrementa `_lstm_total_predictions` siempre; suma a `_lstm_correct_predictions` si `was_correct`. `lstm_accuracy = correct / total` (0.0 si total == 0). `prediction_type` se ignora.

## Constantes / config relevante
| Valor | Default | Uso |
|---|---|---|
| `lstm_weight` | `0.25` | Peso de la predicción LSTM en el score final |
| `min_confidence` | `0.6` | Confianza mínima para aplicar ajustes |
| Bonus overtake | `+20 * probability` | Solo si `overtake_probability > 0.7` |
| Bonus ritmo mejorando | `+10` | Solo si `pace_trend == "improving"` |
| Penalización incidente | `-15 * probability` | Solo si `incident_probability > 0.6` |
| Ajuste batalla | `+battle_intensity_trend * 10` | Siempre (con confianza válida) |
| Umbral cámara riesgo | `incident_probability > 0.7` (vía `get_high_incident_risk`) | Selecciona `"CIRCUITO"` |
| Umbral overtake cámara | `probability > 0.8` | Selecciona `"Piloto"` |
| `base_score` por defecto | `0.5` | `candidate.get('score', 0.5)` |
| Clamp | `max(0, final_score)` | Sin tope superior |

## Notas para la reescritura
- Depende de la interfaz del `lstm_predictor` (métodos `get_prediction`, `get_high_incident_risk`, `get_top_overtake_candidates`). Los nombres de cámara son strings en español: `"CIRCUITO"`, `"Piloto"`.
- El `hybrid_decision_system` debe exponer `decide_camera(situation, current_camera, features, ml_prediction, ml_confidence) -> str`.
- `get_integrated_driver_scores` mezcla dos escalas: `base_score` (~0-1 esperado) con `lstm_adjustment` (decenas). El resultado depende de que los candidatos lleguen con `score` en rango comparable. Documentar el contrato al portar.
- `current_focus`/`features` no se usan en la función de scores; `prediction_type` no se usa en `update_feedback` — mantener firmas compatibles o simplificar.

## Advertencias / puntos de riesgo
- El ajuste LSTM es **aditivo** sobre una escala ^`base_score`, mientras que el score del `VectorizedScorer` está en 0-100; si se integran ambos, hay que normalizar para que `lstm_weight` tenga el efecto previsto.
- La combinación `final_score = base * (1-w) + adjustment * w` con `adjustment` cercano a 0 hace que la confianza sea inútil salvo para activar el incremento de conteo.
- Reglas de cámara en cascada: `CIRCUITO` gana siempre sobre `Piloto` (no evalúa ambos) y ambas ignoran `situation == "incident"` salvo la primera condición.
- Los contadores de precisión mezclan decisiones de cámara y scores de drivers en el mismo total, sesgando `lstm_accuracy`.

→ Volver al [índice](README.md)