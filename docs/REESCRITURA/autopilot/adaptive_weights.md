# Módulo Adaptive Weights (`autopilot/adaptive_weights.py`)

## Propósito
Sistema de pesos dinámicos para el scoring del autopilot: ajusta la relevancia de
cada factor (`proximity`, `battle`, `position`, `pace`, `overtake`, `storyline`)
según el feedback recibido y la fase de carrera, para mejorar decisiones futuras.

## Rol en el sistema
- **Qué consume**: solo `json`, `os`, `typing`, `loguru`.
- **Quién lo consume**: `autopilot/hybrid_decision.py` inyecta `AdaptiveWeightSystem`
  y usa `get_weights()`, `update_weights()`, `save_weights()`, `load_weights()`,
  `reset()`; `autopilot/lstm_integrator.py` recibe el sistema híbrido en su conjunto.
  `HybridWeightSystem` (mismo archivo) combina las 3 clases.
- **Cuándo se ejecuta**: bajo demanda: `update_weights` al recibir feedback;
  `get_weights`/`get_all_weights` en cada scoring; `adapt_phase_weights` periódico.
- **Dependencias importantes**: ninguna de otros módulos; solo stdlib y `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `AdaptiveWeightSystem` | Pesos únicos ajustables por feedback (regla delta simple con clamp). Mantiene historial de pesos y feedbacks. |
| `PhaseAdaptiveWeights` | Tabla de pesos por fase `[start, mid, closing, finish]`, seguimiento de rendimiento por fase y adaptación por tasa de éxito. |
| `HybridWeightSystem` | Combina `AdaptiveWeightSystem` con `PhaseAdaptiveWeights`: base 60% fase + 40% adaptativo. |

## Inventario completo de funciones

### `AdaptiveWeightSystem`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(learning_rate=0.1, min_weight=0.3, max_weight=2.0)` | Inicializa pesos por defecto e historiales | `float, float, float` | — |
| `update_weights(feedback_score, contributing_weights)` | Ajusta los pesos que contribuyeron | `float, List[str]` | `None` |
| `get_weights()` | Copia de los pesos actuales | — | `Dict[str,float]` |
| `get_weight_trends()` | Pendiente (regresión lineal) de los últimos 10 valores por peso | — | `Dict[str,float]` |
| `get_weight_stats()` | `{mean, std, min, max, current}` por peso | — | `Dict[str,Dict[str,float]]` |
| `reset()` | Restaura pesos por defecto y vacía historiales | — | `None` |
| `save_weights(filepath)` | Guarda JSON con pesos, historiales y config | `str` | `None` |
| `load_weights(filepath)` | Carga JSON y garantiza que existan todas las claves por defecto | `str` | `bool` |

### `PhaseAdaptiveWeights`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__()` | Tabla `phase_weights` (peso por nombre×fase) y `phase_performance` | — | — |
| `get_weight(weight_name, phase_index)` | Peso de un factor en una fase (índice fuera de rango → `mid`=1) | `str, int` | `float` |
| `get_all_weights(phase_index)` | Todos los pesos de una fase | `int` | `Dict[str,float]` |
| `record_phase_outcome(phase_index, was_successful)` | Contabiliza éxito/total por fase | `int, bool` | `None` |
| `adapt_phase_weights()` | Ajusta pesos por fase según tasa de éxito (mín. 5 muestras) | — | `None` |
| `get_phase_summary()` | Resumen legible de rendimiento por fase | — | `str` |

### `HybridWeightSystem`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(learning_rate=0.1, min_weight=0.3, max_weight=2.0)` | Crea `AdaptiveWeightSystem` + `PhaseAdaptiveWeights` | — | — |
| `get_weights(phase_index=1)` | Mezcla `0.6*fase + 0.4*adaptativo` por factor | `int` | `Dict[str,float]` |
| `update_weights(feedback_score, contributing_weights)` | Delega en `AdaptiveWeightSystem.update_weights` | `float, List[str]` | `None` |
| `record_phase_outcome(phase_index, was_successful)` | Delega en `PhaseAdaptiveWeights.record_phase_outcome` | `int, bool` | `None` |
| `adapt_phase_weights()` | Delega en `PhaseAdaptiveWeights.adapt_phase_weights` | — | `None` |
| `get_weight_trends()` | Delega en adaptativo | — | `Dict[str,float]` |
| `get_weight_stats()` | Delega en adaptativo | — | `Dict[str,Dict[str,float]]` |
| `get_phase_summary()` | Delega en fase | — | `str` |
| `reset()` | Reinicia adaptativo y recrea `PhaseAdaptiveWeights` | — | `None` |
| `save_weights(filepath)` | Delega en adaptativo | `str` | `None` |
| `load_weights(filepath)` | Delega en adaptativo | `str` | `bool` |
| `adaptive` (property) | Referencia al `AdaptiveWeightSystem` interno | — | `AdaptiveWeightSystem` |
| `phase` (property) | Referencia al `PhaseAdaptiveWeights` interno | — | `PhaseAdaptiveWeights` |

## Funciones esenciales (explicación detallada)

### `AdaptiveWeightSystem.update_weights(feedback_score, contributing_weights)`
- **Qué hace**: actualiza cada peso contribuyente con regla delta.
- **Algoritmo**:
  1. Si `contributing_weights` vacío → retorna sin cambios.
  2. Clamp `feedback_score` a `[0.0, 1.0]`; lo añade a `feedback_history` (máx 100).
  3. `adjustment = learning_rate * (feedback_score - 0.5) * 2` → rango `[-lr, +lr]`
     (es decir `[-0.1, +0.1]` con lr por defecto).
  4. Para cada nombre en `contributing_weights` que exista en `self.weights`:
     `new_weight = old + adjustment`, clamp `[min_weight, max_weight]` = `[0.3, 2.0]`,
     guarda en `weight_history[name]` (máx 50) y en `self.weights[name]`.
- **Por qué es imprescindible**: es el mecanismo de aprendizaje por refuerzo del scoring.
- **Efectos secundarios**: muta `self.weights`, historiales; `logger.debug`.

### `AdaptiveWeightSystem.get_weight_trends()`
- **Qué hace**: pendiente de regresión lineal (least squares) sobre los últimos 10
  valores del historial de cada peso.
- **Fórmula**: `slope = Σ((i - x_mean)(y_i - y_mean)) / Σ((i - x_mean)^2)`, con
  `x_mean = (n-1)/2` y `y_mean = media(recent)`. Menos de 2 puntos → `0.0`.
- **Por qué es imprescindible**: indicador de hacia dónde evoluciona cada peso.

### `PhaseAdaptiveWeights.adapt_phase_weights()`
- **Qué hace**: refuerza/castiga pesos de cada fase según éxito histórico.
- **Algoritmo**: por fase, si `total < 5` se salta (muestreo mínimo). Calcula
  `success_rate = success/total`. `adjustment = 0.05 * (success_rate - 0.5) * 2`
  (rango `[-0.05, +0.05]`). Aplica a **todos** los factores de esa fase:
  `new_val = clamp(old + adjustment, 0.3, 2.0)`.
- **Por qué es imprescindible**: es un segundo nivel de adaptación por fase.
- **Efectos secundarios**: `logger.info`.

### `HybridWeightSystem.get_weights(phase_index)`
- **Qué hace**: combina pesos de fase y adaptativos.
- **Fórmula**: `combined[name] = 0.6 * phase_val + 0.4 * adapt_val`.
  Índice de fase fuera de `[0,3]` → se usa `mid` (1) en `PhaseAdaptiveWeights`.
- **Por qué es imprescindible**: entrega un único set de pesos sano y fase-dependente.

## Constantes / config relevante
- `DEFAULT_WEIGHTS = {"proximity": 1.3, "battle": 1.0, "position": 0.8, "pace": 0.6, "overtake": 1.0, "storyline": 0.5}`.
- Parámetros por defecto de `AdaptiveWeightSystem`: `learning_rate=0.1`, `min_weight=0.3`, `max_weight=2.0`.
- `feedback_history` máx 100; `weight_history[*]` máx 50.
- Faktor delta de feedback: `(feedback - 0.5) * 2`.
- `PhaseAdaptiveWeights.PHASE_NAMES = ["start", "mid", "closing", "finish"]`.
- Tabla `phase_weights` (filas `[start, mid, closing, finish]`):
  - `proximity: [1.0, 1.3, 1.5, 1.8]`
  - `battle: [0.8, 1.0, 1.3, 1.5]`
  - `position: [1.0, 0.8, 0.6, 0.4]`
  - `pace: [0.5, 0.6, 0.8, 1.0]`
  - `overtake: [1.2, 1.0, 0.8, 0.6]`
  - `storyline: [0.5, 0.5, 0.5, 0.5]`
- Adaptación de fases: mín. 5 muestras, `adjustment = 0.05*(rate-0.5)*2`, clamp `[0.3, 2.0]`.
- Mezcla híbrida: `0.6` fase + `0.4` adaptativo.

## Notas para la reescritura
- Solo stdlib + `loguru`: trivial de portar.
- `get_weight(weight_name, phase_index)` devuelve `1.0` si el nombre no existe.
- La persistencia usa JSON con `os.makedirs(os.path.dirname(filepath) || ".", exist_ok=True)`.
- Al cargar, se rellenan claves por defecto ausentes en `weights` y `weight_history`.
- En C#/Go/JVM: dos matrices paralelas o una tabla 6×4 para `PhaseAdaptiveWeights`.

## Advertencias / puntos de riesgo
- `load_weights` no valida rangos: un JSON manual podría tener pesos fuera de `[min,max]`.
- En `HybridWeightSystem.reset()` se recrea `PhaseAdaptiveWeights` (perdiendo datos de fase), mientras `AdaptiveWeightSystem.reset()` restaura por defecto.
- El ajuste de fase se aplica a todos los factores de la fase, no solo a los que fallaron.
- `adapt_phase_weights` requiere `total >= 5` por fase; con poco histórico no adapta.

→ Volver al [índice](README.md)