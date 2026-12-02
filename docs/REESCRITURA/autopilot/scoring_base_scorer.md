# BaseScorer (`autopilot/scoring/base_scorer.py`)

## Propósito
Calcula una puntuación numérica básica por coche (0–~100) para el sistema de decisión del autopilot de cámaras. Es la versión "clásica" y simple del scoring: posición, compensación por clase, bonus de batalla y penalización por pit.

## Rol en el sistema
- Es consumido por el `driver_autopilot` / candidatos (que le pasan cada `RaceCar`).
- Se ejecuta bajo demanda desde el bucle de decisión del autopilot (no hilo propio).
- Depende de `models.race_car.RaceCar` y de `autopilot.driver_autopilot.AutopilotCandidate` (importados, aunque `AutopilotCandidate` solo se usa como tipo).
- Es el precedente de `EnhancedScorer` y, en la práctica, la lógica vectorizada de `VectorizedScorer` implementa los mismos conceptos con arrays NumPy.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `BaseScorer` | Calcula el score base por `RaceCar` y mantiene un `dict` de compensación por clase. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `BaseScorer.__init__` | Guarda el dict de compensación por clase | `class_compensation: dict` | — |
| `BaseScorer.calculate_score` | Score base de un solo coche | `car: RaceCar` | `float` (score ≥ 0) |
| `BaseScorer.update_class_compensation` | Reemplaza la compensación de clases (copia del dict) | `compensation: dict` | `None` |

## Funciones esenciales (explicación detallada)

### `BaseScorer.calculate_score(car: RaceCar) -> float`
- **Qué hace**: puntúa un coche combinando posición, compensación por clase, batalla y estado de pitting.
- **Algoritmo/pasos**:
  1. `base_score = 100 - car.position * 5`.
  2. Clase del coche: `car.car_class.value` si `car.car_class` existe, si no `car.car_class_raw`.
  3. `comp = self._class_compensation.get(car_class, 1.0)` (multiplicador, 1.0 por defecto).
  4. Battle bonus: `battle_bonus = 0`; se suma `20` si `0 < car.time_behind_next < 3.0`; se suma `+15` si `car.position <= 3 and car.time_behind_leader < 5`.
  5. Penalización: si `car.pitting` → `base_score -= 30` (se resta sobre el valor previo a multiplicar).
  6. Resultado: `max(0, (base_score * comp) + battle_bonus)`.
- **Por qué es imprescindible**: es la fórmula base de la que parten los otros scorers; sin ella no hay puntuación para decidir qué coche enfocar.
- **Efectos secundarios**: ninguno (función pura; solo lee atributos).

## Constantes / config relevante
| Constante / valor mágico | Valor | Uso |
|---|---|---|
| Base de score | `100` | Partida inicial |
| Penalización por posición | `5` puntos por puesto (`100 - position * 5`) |
| Compensación por defecto | `1.0` | Multiplicador si la clase no está en el dict |
| Umbral battle bonus 1 | `3.0` s (`time_behind_next`) | Bonus `+20` |
| Condición battle bonus 2 | `position <= 3` y `time_behind_leader < 5` s | Bonus `+15` |
| Penalización pitting | `30` | Se resta de `base_score` |

## Notas para la reescritura
- Dependencias: solo `models.race_car` y `autopilot.driver_autopilot` (solo para anotación de tipos). Sin bibliotecas externas.
- `car.car_class` puede ser un enum (usa `.value`) o estar vacío; en ese caso se usa `car_class_raw` (string). En la reescritura conviene modelar la clase como string siempre.
- La compensación por clase es un `dict` mutable compartido; `update_class_compensation` hace `.copy()` defensivo.

## Advertencias / puntos de riesgo
- El orden de operaciones importa: la penalización de pitting se resta de `base_score` **antes** de multiplicar por `comp`, mientras que el battle bonus se suma **después** de multiplicar. Replicar exacto.
- Si `position` fuera 0 (DNF o datos incompletos), `100 - 0*5 = 100`, lo que puntuaría alto a un coche sin posición; el clamp final es solo `>= 0` (sin tope superior).

→ Volver al [índice](README.md)