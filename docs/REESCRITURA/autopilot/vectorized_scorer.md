# VectorizedScorer (`autopilot/vectorized_scorer.py`)

## Propósito
Motor de scoring de alto rendimiento para parrillas grandes: convierte los atributos de todos los `RaceCar` en arrays NumPy y puntúa a todos los coches en una sola operación matricial, reduciendo el coste de CPU frente al scoring coche a coche.

## Rol en el sistema
- Reemplaza/mejora el scoring clásico (`BaseScorer`/`EnhancedScorer`). Expone además el singleton `get_vectorized_scorer()` para consumo global del autopilot.
- Se ejecuta bajo demanda (cada ciclo de decisión de cámara).
- Depende de `models.race_car.RaceCar` (usa el método `safe_get(attr, default)` para leer atributos sin saber si el objeto es un `RaceCar` real o un adapter) y de **NumPy** (opcional; si no está, cae a `_fallback_scoring` en Python puro).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `VectorizedScorer` | Calcula scores de todos los coches vectorizados (o fallback si falta NumPy). |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `VectorizedScorer.__init__` | Comprueba disponibilidad de NumPy | — | — |
| `VectorizedScorer._check_numpy` | Detecta si NumPy se puede importar | — | `bool` |
| `VectorizedScorer.calculate_all_scores` | Score de toda la parrilla de una vez | Ver detalle abajo | `List[Tuple[int, float]]` ordenado desc por score |
| `VectorizedScorer._vectorized_proximity` | Proximidad vectorizada (gap delante/detrás) | `time_behind_next: np.ndarray, time_behind_leader: np.ndarray, positions: np.ndarray` | `np.ndarray` (score de proximidad) |
| `VectorizedScorer._fallback_scoring` | Réplica en Python puro sin NumPy | Mismos parámetros que `calculate_all_scores` | `List[Tuple[int, float]]` |
| `get_vectorized_scorer()` (módulo) | Singleton global | — | `VectorizedScorer` |

### Firma de `calculate_all_scores`
```
(cars: List[RaceCar],
 weights: Dict[str, float], phase: Any,
 battle_intensities: Dict[int, float], overtake_predictions: Dict[int, float],
 focus_slot: Optional[int], focus_time_seconds: float,
 class_adjustments: Dict[str, float],
 cooldown_last_focused: Dict[int, float] = None,
 cooldown_seconds: float = 15.0,
 cooldown_intensity_threshold: float = 0.8,
 cooldown_enabled: bool = True) -> List[Tuple[int, float]]
```

## Funciones esenciales (explicación detallada)

### `VectorizedScorer.calculate_all_scores(...)`
- **Qué hace**: calcula el score final de `n` coches en operaciones de arrays y devuelve lista ordenada `(slot_id, score)` de mayor a menor.
- **Algoritmo/pasos y shapes**:
  1. Si `not cars` → `[]`. Si no hay NumPy → delega en `_fallback_scoring`.
  2. Extrae arrays de tamaño `n`:
     - `slot_ids` `np.int32`, `positions` `np.float32`, `time_behind_leader` y `time_behind_next` `np.float32`, `pitting` `np.float32` (0.0/1.0), `car_classes` (lista de strings). Todos leídos con `c.safe_get(attr, default)`.
  3. `base_score = np.full(n, 50.0, np.float32)`.
  4. **Posición**: `total_cars = max(n, 1)`; `position_scores = 1.0 - ((positions - 1) / max(total_cars - 1, 1))`. Aplicación de decaimiento por gap al líder con `np.where`:
     - `time_behind_leader > 45` → `* 0.3`
     - `25 < tbl <= 45` → `* 0.5`
     - `12 < tbl <= 25` → `* 0.75`
  5. **Bonus de fase** (`phase_bonus`, `np.zeros(n)`): si `phase` tiene `.value` y es `"ClosingLaps"` o `"Finish"`: `positions <= 3` → `position_scores * 0.3`; `3 < positions <= 5` → `* 0.1`; resto `0.0` (anidado con `np.where`).
  6. `proximity_scores = self._vectorized_proximity(time_behind_next, time_behind_leader, positions)`.
  7. **Batalla** (`battle_scores`): bucle sobre `slot_ids`; `battle_intensities.get(slot_id, 0) * 20`. **Overtake** (`overtake_scores`): igual con `overtake_predictions.get(slot_id, 0) * 20`.
  8. `pitting_penalty = pitting * 30`.
  9. **Ajuste de foco** (`focus_adjustment = np.ones(n)`): si `focus_slot`, máscara `slot_ids == focus_slot` y dentro de ella: `focus_time_seconds < 5` → `0.6`, `< 10` → `0.8`, `> 40` → `1.2`, resto `1.0`.
  10. **Clase** (`class_scores`): bucle sobre `car_classes`; `class_adjustments.get(clase, 0) * 10`.
  11. **Cooldown** (`cooldown_penalty`): si `cooldown_enabled` y `cooldown_last_focused` no vacío: `current_time = datetime.now().timestamp()`; para cada slot con `seconds_since_focused < cooldown_seconds` y `battle_intensity < cooldown_intensity_threshold`: `penalty_factor = 1.0 - (seconds_since_focused / cooldown_seconds)`; `cooldown_penalty[i] = penalty_factor * 25`.
  12. Pesos: `proximity_weight = weights.get("proximity", 1.0) * 10`; `position_weight = weights.get("position", 1.0) * 10`; `battle_weight = weights.get("battle", 1.0)`.
  13. **Score final** (una expresión matricial):
     ```
     final_scores = base_score +
         proximity_scores * proximity_weight +
         position_scores * position_weight * phase_bonus +
         battle_scores * battle_weight +
         overtake_scores + class_scores -
         pitting_penalty - cooldown_penalty
     ```
     Luego `final_scores = final_scores * focus_adjustment`, y `np.clip(final_scores, 0, 100)`.
  14. Ordenamiento: `sorted_indices = np.argsort(final_scores)[::-1]`; resultados `[(int(slot_ids[i]), float(final_scores[i])) for i in sorted_indices]`.
- **Por qué es imprescindible**: puntúa toda la parrilla en ~cero coste Python, habilitando re-evaluación frecuente con parrillas grandes.
- **Efectos secundarios**: ninguno (función pura sobre inputs); usa `datetime.now().timestamp()` solo para cooldown.

### `VectorizedScorer._vectorized_proximity(...)`
- **Qué hace**: score de proximidad (más cercano a rivales → más alto).
- **Algoritmo**:
  - `gap_front = np.maximum(time_behind_next, 0.0)`.
  - `gap_rear` (ceros): `sorted_indices = np.argsort(positions)`; mapea posiciones→índice; para cada coche con `pos`, si existe el de `pos + 1`: `gap_rear[i] = time_behind_leader[i] - time_behind_leader[idx_behind]` (diferencia de gap al líder con el coche de detrás, captura el cierre de gap del rival trasero).
  - `closest = np.where(gap_front > 0, gap_front, 3.0)`; luego `closest = np.minimum(closest, np.where(gap_rear > 0, gap_rear, 3.0))`; luego `closest = np.minimum(closest, 3.0)`.
  - Devuelve `1.0 - (closest / 3.0)` (0 cuando gap ≥ 3 s, 1.0 cuando gap ~ 0).

### `VectorizedScorer._fallback_scoring(...)`
- **Qué hace**: reproduce exactamente el mismo algoritmo por coche (bucle Python) cuando NumPy no está.
- **Diferencias frente al vectorizado**: en el fallback el proximity se calcula solo con `time_next` (`1.0 - (min(max(time_next, 0), 3.0) / 3.0)`) y el decaimiento de gap usa `elif` (mutuamente excluyentes). En el vectorizado el bonus de fase se multiplica por el término de posición (`position_scores * position_weight * phase_bonus`) y en el fallback **no** hay bonus de fase. Resultado final idéntico en el resto.

### `get_vectorized_scorer()` (módulo)
- **Qué hace**: devuelve la instancia `_vectorized_scorer` (variable global), creándola una sola vez. Patrón singleton.

## Constantes / config relevante
| Constante / valor | Valor | Uso |
|---|---|---|
| Score base | `50.0` (array `np.full`) | Partida |
| Escala proximity/position | `* 10` (vía pesos) | Termino de posición y proximidad |
| Decaimiento gap al líder | `0.3` (>45 s), `0.5` (>25 s), `0.75` (>12 s) | Multiplicadores de `position_scores` |
| Bonus ClosingLaps/Finish | Top3 `0.3`, P4–P5 `0.1` | `phase_bonus` |
| Escala battle/overtake | `* 20` | Intensidad/likelihood (0–1) |
| Penalización pitting | `30` | Por coche en pits |
| Factores de foco | `0.6` (<5 s), `0.8` (<10 s), `1.2` (>40 s) | Multiplicativo |
| Escala ajuste de clase | `* 10` | `class_adjustments` |
| Cooldown | `cooldown_seconds=15.0`, `cooldown_intensity_threshold=0.8`, penalización máx `25` | Penaliza refocalizar pronto si no hay batalla fuerte |
| Clamp | `[0, 100]` | Tope del score |

## Notas para la reescritura
- Dependencia **NumPy** (funciones usadas): `np.array`, `np.full`, `np.zeros`, `np.ones`, `np.where`, `np.maximum`, `np.minimum`, `np.clip`, `np.argsort`. Equivalentes triviales en C#/C++/Rust con librerías tipo MathNet/arrayfire, aunque la ventaja real es la eliminación de bucles.
- Los dicts `battle_intensities`, `overtake_predictions`, `class_adjustments` y `cooldown_last_focused` se indexan por slot en bucles (parte no vectorizada).
- `phase` es `Any`; se usa `phase.value` (enum RacePhase) y se compara con strings `"ClosingLaps"`/`"Finish"`. Portar como enum/string.
- El singleton `_vectorized_scorer` es una variable de módulo; no es thread-safe su creación.
- `safe_get` permite que `cars` contenga tanto `RaceCar` como `RaceCarAdapter`; la reescritura debe mantener una interfaz de acceso genérica.

## Advertencias / puntos de riesgo
- **No hay fase bonus en `_fallback_scoring`**: `calculate_all_scores` con NumPy y sin NumPy pueden dar resultados distintos en ClosingLaps/Finish. Decidir si el fallback debe replicarlo.
- El índice `position_to_idx` en `_vectorized_proximity` asume posiciones únicas enteras; posiciones duplicadas (empates) sobreescriben el mapeo.
- `gap_rear` con `time_behind_leader` supone que el coche de detrás cierra al líder; si el líder va detrás en el tiempo, el gap saldría negativo y se ignora (`np.where(gap_rear > 0)`).
- El cooldown usa `datetime.now()` (reloj de pared), no tiempo de carrera.
- La penalización de cooldown funciona en el simulador de pit time; no depende de estado del coche sino de timestamps externos.

→ Volver al [índice](README.md)