# EnhancedScorer (`autopilot/scoring/enhanced_scorer.py`)

## Propósito
Versión ampliada del scoring que incrementa el `score` de un coche usando fase de carrera, tracking de batallas, predictor de adelantamientos, foco actual y compensación por clase, con congelación de compensaciones durante FCY/impacto. Puntúa en un rango final de 0–100.

## Rol en el sistema
- Es consumido por el `driver_autopilot` / capa de decisión híbrida, pasándole el coche candidato, la lista de todos los coches y estado de sesión.
- Se ejecuta bajo demanda por cada candidato evaluado, dentro del bucle de decisión.
- Depende de módulos externos (pasados por inyección): `RacePhaseCalculator`, `BattleTracker`, `OvertakePredictor`, `ClassFocusTracker` y `models.race_car.RaceCar`.
- Es la fuente de referencia conceptual de `VectorizedScorer` (misma idea, distinta implementación).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `EnhancedScorer` | Calcula el score enriquecido, coordina trackers y congela/descongela compensaciones. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `EnhancedScorer.__init__` | Inyecta trackers y compensación inicial | `phase_calculator=None, battle_tracker=None, overtake_predictor=None, class_focus_tracker=None, class_compensation: dict = None` | — |
| `EnhancedScorer.calculate_score` | Score enriquecido completo (clamp 0–100) | `car: RaceCar, cars: List[RaceCar], last_focus_slot: Optional[int], last_focus_change_time: datetime, session_info=None` | `float` |
| `EnhancedScorer._calculate_proximity_score` | Score de proximidad (STUB, no implementado) | `car: RaceCar, cars: List[RaceCar]` | `float` (siempre `0.0`) |
| `EnhancedScorer._calculate_position_score` | Score por posición (STUB, no implementado) | `car: RaceCar, cars: List[RaceCar], phase=None` | `float` (siempre `0.0`) |
| `EnhancedScorer._get_class_adjustment` | Obtiene ajuste de clase desde el tracker | `car: RaceCar` | `float` |
| `EnhancedScorer._update_phase_and_battles` | Actualiza fase y batallas (STUB, no implementado) | `cars: List[RaceCar]` | `None` |
| `EnhancedScorer.set_impact_detected` | Activa/desactiva estado de impacto (congela compensaciones) | `detected: bool` | `None` |

## Funciones esenciales (explicación detallada)

### `EnhancedScorer.calculate_score(...)`
- **Qué hace**: computa el score final del coche fusionando fase, batallas, predicciones, foco, clase y un poco de ruido aleatorio.
- **Algoritmo/pasos**:
  1. `score = 50.0` (partida fija).
  2. `_update_phase_and_battles(cars)` (stub en este archivo).
  3. `delta_seconds = (datetime.now() - self._last_class_compensation_update).total_seconds()`, luego resetea el timestamp.
  4. `car_classes = set(c.car_class_raw for c in cars if c.car_class_raw)`.
  5. FCY: `is_fcy = session_info.game_phase == 5` y `session_info.yellow_flag != 0` (si `session_info` y `game_phase` existen).
  6. Congelación de compensación: `should_freeze = is_fcy or self._impact_detected`. Al congelar llama `class_focus_tracker.freeze_accumulation(focused_class)`; al descongelar `unfreeze_accumulation(focused_class)`. `focused_class = car.car_class_raw` (si existe).
  7. Si hay `class_focus_tracker`: `register_classes(car_classes)` y `update_compensations(car_classes, delta_seconds)`.
  8. Si hay `overtake_predictor`: `update_lap_data(c)` para cada coche de `cars`.
  9. `weights = phase_calculator.get_phase_weights()` y `phase = phase_calculator.current_phase`.
  10. Términos del score:
      - `score += proximity * weights.get("proximity", 1.0) * 10` (proximity es `0.0` por el stub).
      - `score += position_score * weights.get("position", 1.0) * 10` (es `0.0` por el stub).
      - Batalla: si `battle_tracker.get_battle_for_car(car.slot_id)` existe → `score += battle.intensity_score * weights.get("battle", 1.0) * 20`.
      - Adelantamiento: de `overtake_predictor.get_all_predictions(cars, calculate_trends=True)`, si `pred.chaser_id == car.slot_id and pred.is_imminent` → `score += 20 * pred.likelihood`.
      - Pitting: si `car.pitting` → `score -= 30`.
      - Ajuste de foco (multiplicativo): si `car.slot_id == last_focus_slot`, `focus_time = (datetime.now() - last_focus_change_time).total_seconds()`: `< 5` → `score *= 0.6`; `< 10` → `*0.8`; `> 40` → `*1.2`; si no, sin cambio.
      - Clase: `score += class_adjustment * 10` (`_get_class_adjustment` consulta `class_focus_tracker.get_adjustment(car_class)`).
      - Ruido: `score += random.uniform(-1, 1)`.
  11. Clamp: `max(0, min(100, score))`.
- **Por qué es imprescindible**: enriquece el score con contexto (fase, batallas, overtakes) que evita cambiar de cámara a coches irrelevantes.
- **Efectos secundarios**: modifica estado interno de `class_focus_tracker` (freeze/unfreeze, registers, update_compensations) y de `overtake_predictor` (`update_lap_data`).

### `EnhancedScorer._get_class_adjustment(car)`
- **Qué hace**: pide al tracker el ajuste de compensación para la clase del coche.
- **Algoritmo**: `car_class = car.car_class_raw` (si existe); si `class_focus_tracker` existe → `trajectory.get_adjustment(car_class)`; si no, `0.0`.

### `EnhancedScorer.set_impact_detected(detected)`
- **Qué hace**: guarda `self._impact_detected = detected`; influye en `should_freeze` del siguiente `calculate_score`.

## Constantes / config relevante
| Constante / valor | Valor | Uso |
|---|---|---|
| Score inicial | `50.0` | Partida de cada evaluación |
| Pesos por defecto | `1.0` | `weights.get(key, 1.0)` para `proximity`, `position`, `battle` |
| Multiplicador proximity/position | `10` | Escala del término |
| Multiplicador battle | `20` | `intensity_score * 20` |
| Bonus overtake inminente | `20 * likelihood` | Solo si `is_imminent` y es el chaser |
| Penalización pitting | `30` | Resta fija |
| Rango FCY | `game_phase == 5` + `yellow_flag != 0` | Detección Full Course Yellow |
| Factores de foco (multiplicativos) | `0.6` (<5 s), `0.8` (<10 s), `1.2` (>40 s) | Penaliza cambios bruscos, premia foco sostenido |
| Ajuste de clase | `* 10` | Escala del ajuste del tracker |
| Ruido | `random.uniform(-1, 1)` | Dithering para evitar empates |
| Clamp final | `[0, 100]` | Tope del score |

## Notas para la reescritura
- Dependencias: `datetime`, `random`, `models.race_car.RaceCar`. Trackers inyectados: `RacePhaseCalculator`, `BattleTracker`, `OvertakePredictor`, `ClassFocusTracker`.
- `_calculate_proximity_score`, `_calculate_position_score` y `_update_phase_and_battles` son STUBS: devuelven `0.0` o `pass`. En la práctica los términos reales de proximidad/posición los implementa `VectorizedScorer`. No asumir que aquí se calculan.
- `session_info` requiere atributos `game_phase` (int) y `yellow_flag` (int).
- El cálculo de foco usa reloj de pared (`datetime.now()`), no el tiempo de carrera; ojo al portar a otro lenguaje (timezone/UTC).

## Advertencias / puntos de riesgo
- El broadcast `for c in cars: overtake_predictor.update_lap_data(c)` dentro de `calculate_score` es costoso si se llama por cada candidato: O(n) por hora de llamar al scorer O(n).
- `register_classes`/`update_compensations` mutan estado global del tracker cada llamada; riesgo de condiciones de carrera si el scorer corre en varios hilos.
- Valores mágicos frágiles: `0.6/0.8/1.2`, `40 s`, `30` de pitting, `game_phase == 5`.
- La congelación de compensaciones depende del estado `_impact_detected` que se sincroniza desde la detección de impactos de memoria compartida (el antiguo `telemetry_incident_detector.py` fue eliminado).

→ Volver al [índice](README.md)