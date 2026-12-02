# AB Testing (`core/ab_testing.py`)

## Propósito
Sistema de pruebas A/B para comparar distintas estrategias de broadcasting en
paralelo y aprender cuál funciona mejor según métricas de engagement. Permite crear
experimentos con varias variantes, registrar métricas por variante, evaluar con
significancia estadística (p-valor simplificado) y recomendar el ganador.

## Rol en el sistema
- **Qué lo consume**: el controlador de decisión de broadcasting que elige estrategia
  (`get_variant_for_decision`) y registra resultados (`record_metric`); y el
  `ABTestManager` que coordina varios experimentos.
- **Qué consume él**: `numpy` (opcional, solo para el p-valor); `MLGuidedStrategy`
  referencia un `learning_engine` externo con `extract_features`/`predict`.
- **Cuándo se ejecuta**: bajo demanda; los experimentos corren con `start()/stop()`
  y `record_metric` se llama continuamente. No hay hilos propios (solo locks).
- **Dependencias importantes**: `numpy` opcional (`NUMPY_AVAILABLE`); resto Stdlib.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `MetricType` | Enum de métricas rastreadas (7 tipos) |
| `StrategyVariant` | Enum de variantes (control, A, B, C) |
| `StrategyMetrics` | Dataclass: métricas acumuladas de una variante + engagement |
| `ABTestResult` | Dataclass: resultado de un experimento (ganador, confianza, p-valor) |
| `ABTestStrategy` | Clase base de estrategias (subclases implementan `get_action`) |
| `BaselineStrategy` | Variante control: heurísticas existentes (sigue al líder) |
| `AggressiveStrategy` | Variante A: cambios de cámara más frecuentes (aleatorio) |
| `FocusBattleStrategy` | Variante B: enfocar batallas en vez del líder |
| `MLGuidedStrategy` | Variante C: decisiones guiadas por el learning engine |
| `ABTestExperiment` | Gestiona un experimento (variantes, métricas, evaluación) |
| `ABTestManager` | Coordina múltiples experimentos y da resumen/recomendación |
| `create_default_experiment` | Función de módulo para crear el experimento por defecto |

## Inventario completo de funciones

### `MetricType` / `StrategyVariant` (Enums)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `MetricType.<NOMBRE>` | `VIEWER_ENGAGEMENT`, `CAMERA_SWITCH_FREQUENCY`, `FOCUS_CAR_RETENTION`, `INCIDENT_CAPTURE_RATE`, `BATTLE_INTENSITY`, `AUDIENCE_SATISFACTION`, `SWITCH_QUALITY` | — | miembro |
| `StrategyVariant.<NOMBRE>` | `CONTROL`, `VARIANT_A`, `VARIANT_B`, `VARIANT_C` | — | miembro |

### `StrategyMetrics` (dataclass)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `StrategyMetrics.add_sample` | Añade una muestra (media móvil) y recalcula engagement | `metric_type, value` | — |
| `StrategyMetrics._recalculate_engagement` | Media ponderada de 5 métricas clave, clamp [0,1] | — | — |

### `ABTestResult` (dataclass)
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ABTestResult` | Campos: `experiment_id`, `experiment_name`, `winner`, `confidence`, `p_value`, `metrics_per_variant`, `duration_seconds`, `sample_size`, `recommendation` | — | — |

### `ABTestStrategy` y estrategias concretas
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ABTestStrategy.__init__` | Fija `name` y `variant` | `name, variant` | — |
| `ABTestStrategy.get_action` | Abstracta: acción de broadcasting | `race_state: Any` | `Dict[str, Any]` |
| `ABTestStrategy.record_outcome` | No-op (hook) | `outcome` | — |
| `ABTestStrategy.get_config` | Config de la estrategia | — | `Dict[str, Any]` |
| `BaselineStrategy.__init__` | Nombre "Baseline Heuristic", variante CONTROL | — | — |
| `BaselineStrategy.get_action` | `{camera_id:0, focus_car: leader_car (default 1), strategy:'baseline'}` | `race_state` | `Dict` |
| `AggressiveStrategy.__init__` | "Aggressive Switches", VARIANT_A | — | — |
| `AggressiveStrategy.get_action` | `{camera_id: randint(0,5), focus_car: randint(1,20), strategy:'aggressive'}` | `race_state` | `Dict` |
| `FocusBattleStrategy.__init__` | "Battle Focus", VARIANT_B | — | — |
| `FocusBattleStrategy.get_action` | `{camera_id:2, focus_car: battle_car (default 5), strategy:'battle_focus'}` | `race_state` | `Dict` |
| `MLGuidedStrategy.__init__` | "ML Guided", VARIANT_C; guarda `learning_engine` | `learning_engine=None` | — |
| `MLGuidedStrategy.get_action` | Predice con el engine si existe; fallback `{camera_id:0, focus_car:1, strategy:'ml_fallback'}` | `race_state` | `Dict` |

### `ABTestExperiment`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ABTestExperiment.__init__` | Configura experimento (id uuid 8, variantes, umbrales, lock) | `name, variants, min_samples=100, max_duration_seconds=3600, confidence_threshold=0.95` | — |
| `ABTestExperiment.start` | Activa y fija `_start_time` | — | — |
| `ABTestExperiment.stop` | Desactiva | — | — |
| `ABTestExperiment.record_metric` | Registra métrica para una variante (si activo, bajo lock) | `variant, metric_type, value` | — |
| `ABTestExperiment.get_variant_for_decision` | Devuelve una variante aleatoria | — | `ABTestStrategy` |
| `ABTestExperiment.evaluate` | Calcula ganador, confianza, p-valor y recomendación | — | `ABTestResult` |
| `ABTestExperiment._calculate_p_value` | P-valor simplificado (varianza/rango²) | — | `float` |
| `ABTestExperiment._generate_recommendation` | Texto de recomendación según estado | `winner, confidence, sample_size` | `str` |
| `ABTestExperiment.is_active` | Property: si está corriendo | — | `bool` |
| `ABTestExperiment.sample_count` | Property: total de muestras | — | `int` |

### `ABTestManager`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ABTestManager.__init__` | Inicializa dicts, lock y estrategias por defecto (baseline, aggressive, battle) | — | — |
| `ABTestManager.create_experiment` | Crea y registra un experimento | `name, variants=None, **kwargs` | `ABTestExperiment` |
| `ABTestManager.get_experiment` | Busca por ID | `experiment_id` | `Optional[ABTestExperiment]` |
| `ABTestManager.start_experiment` | Arranca un experimento | `experiment_id` | `bool` |
| `ABTestManager.stop_experiment` | Detiene, evalúa y guarda en historial | `experiment_id` | `Optional[ABTestResult]` |
| `ABTestManager.record_metric` | Delega métrica al experimento | `experiment_id, variant, metric_type, value` | — |
| `ABTestManager.get_active_experiments` | Lista de experimentos activos | — | `List[ABTestExperiment]` |
| `ABTestManager.get_best_strategy` | Estrategia ganadora según historial | — | `Optional[ABTestStrategy]` |
| `ABTestManager.get_summary` | Resumen de todos los experimentos | — | `Dict[str, Any]` |
| `ABTestManager.export_results` | Exporta resultados como dicts | — | `List[Dict[str, Any]]` |

### Función de módulo
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `create_default_experiment` | Crea experimento con baseline/aggressive/battle (+ML opcional), `min_samples=50`, `max_duration_seconds=1800` | `name="Default Strategy Comparison", with_ml=True` | `ABTestExperiment` |

## Funciones esenciales (explicación detallada)

### `StrategyMetrics.add_sample` / `_recalculate_engagement`
- **Qué hace**: acumula métricas como **media móvil** y mantiene el engagement.
- **Algoritmo/pasos**: `metrics[key] = (metrics[key]*sample_count + value)/(sample_count+1)`;
  incrementa `sample_count`. Engagement = suma ponderada de las claves presentes en
  `metrics` (las ausentes valen `0.5`) con pesos
  `{'viewer_engagement':0.3, 'incident_capture_rate':0.25, 'battle_intensity':0.2,
  'focus_car_retention':0.15, 'switch_quality':0.1}`; clamp `[0,1]`. Sin métricas,
  engagement = `0.5`.
- **Por qué es imprescindible**: el engagement es la señal de comparación entre
  variantes.

### `get_variant_for_decision` — asignación A/B
- **Qué hace**: devuelve la estrategia de la siguiente decisión.
- **Algoritmo/pasos**: `random.choice(list(self.variants.values()))` (uniforme,
  **sin semilla fija**; usa el RNG global de Python). Lanza `ValueError` si no hay
  variantes.
- **Por qué es imprescindible**: distribuye decisiones entre variantes para comparar.

### `ABTestExperiment.evaluate` — evaluación con ganador
- **Qué hace**: decide si hay un ganador estadísticamente significativo.
- **Algoritmo/pasos**:
  1. `duration` desde `_start_time`; `total_samples` = suma de `sample_count`.
  2. Solo evalúa si `total_samples >= min_samples` **y** `duration >= 60` (segundos).
  3. Ordena variantes por `engagement_score` descendente. Con ≥2 variantes, calcula
     `score_diff = mejor - segunda`; si `score_diff > 0.1` →
     `confidence = min(score_diff * 2, 1.0)`; si `confidence >= confidence_threshold
     (0.95)` → `winner = mejor`.
  4. P-valor: solo si `NUMPY_AVAILABLE` y `total_samples > 30`.
  5. Genera `recommendation` y devuelve `ABTestResult`.
- **Por qué es imprescindible**: produce el veredicto del experimento.
- **Efectos secundarios**: ninguno de estado (solo lectura bajo lock).

### `_calculate_p_value` — p-valor simplificado
- **Qué hace**: estima significancia sin t-test real.
- **Algoritmo/pasos**: calcula media y varianza de los `engagement_score` de las
  variantes; `p_value = min(varianza / (rango_de_scores)², 1.0)`. Devuelve `1.0` si
  hay <2 variantes, varianza 0 o rango 0. No usa `scipy`; la varianza se calcula con
  numpy (o `**2`/sum de Python puro).
- **Por qué es imprescindible**: da una noción de confianza estadística en el ganador.

### `ABTestManager.get_best_strategy`
- **Qué hace**: devuelve la estrategia por defecto cuyo variante ganó más veces en
  el historial de resultados (empates por `max`), o `None` si no hay datos/ganadores.

## Constantes / config relevante
| Constante | Valor | Significado |
|---|---|---|
| `ABTestExperiment.min_samples` (default) | `100` | Mínimo de muestras para evaluar |
| `ABTestExperiment.max_duration_seconds` (default) | `3600` | Duración máx. del experimento |
| `ABTestExperiment.confidence_threshold` (default) | `0.95` | Confianza para declarar ganador |
| Umbral de `evaluate` | `duration >= 60` s | Mínimo tiempo antes de evaluar |
| Umbral de `evaluate` | `score_diff > 0.1` | Diferencia mínima para considerar ganador |
| Fórmula confianza | `min(score_diff * 2, 1.0)` | Confianza derivada de la diferencia |
| Umbral p-valor numpy | `total_samples > 30` | Solo se calcula p-valor si supera esto |
| `create_default_experiment` | `min_samples=50`, `max_duration_seconds=1800` | Valores del experimento por defecto |
| Pesos de engagement | 0.3/0.25/0.2/0.15/0.1 | Ver `_recalculate_engagement` |
| `BaselineStrategy` focus default | `1` | Líder si `race_state` no trae `leader_car` |
| `FocusBattleStrategy` focus default | `5` | Coche de batalla si no hay `battle_car` |

## Notas para la reescritura
- `numpy` es **opcional** y solo afecta al cálculo del p-valor (que es un cálculo
  trivial en Python puro); puede replicarse sin numpy.
- La semilla aleatoria es el RNG global (sin `random.seed`): las asignaciones A/B
  no son reproducibles a menos que el llamador fije la semilla.
- `MLGuidedStrategy` asume la API del learning engine con `extract_features` y
  `predict` devolviendo dict con claves `camera`, `focus`, `confidence` — pero esa
  API **no coincide** con el `LearningEngine` real (que usa `extract`/`predict_*`);
  en la práctica `get_action` de ML fallará si se usa con el engine real.
- `ABTestManager` no crea experimentos por sí solo: `create_default_experiment` es
  la función auxiliar de fábrica.
- Los locks (`threading.Lock`) protegen métricas y registros; en lenguajes con
  actores/hilos conviene replicar con mutex o colas atómicas.

## Advertencias / puntos de riesgo
- `get_variant_for_decision` elige con `random.choice` **uniforme**, no ponderado:
  todas las variantes reciben el mismo nº esperado de decisiones.
- El p-valor no es un test estadístico real (es `varianza/rango²`); no equivale a un
  t-test/z-test. La confianza es un proxy heurístico, no significancia real.
- `_default_strategies` del `ABTestManager` se comparte por referencia en
  `create_experiment` (`.copy()` superficial); los objetos de estrategia son
  reutilizados entre experimentos.
- `MLGuidedStrategy` con `learning_engine=None` devuelve el fallback estático
  `{camera_id:0, focus_car:1}`.
- `ABTestResult.metrics_per_variant` guarda los objetos `StrategyMetrics` por
  referencia (no copia): mutables tras `evaluate`.
- Los valores por defecto (camera_id, focus_car) de las estrategias de prueba son
  arbitrarios (0, 1, 5, 20) y no reflejan las cámaras reales del sistema
  (`CIRCUITO`, `Piloto`, `PITSTOP`, `Parachoques`, `Persecucion`).
- Existe un bloque `if __name__ == "__main__"` de demo (crea experimento e imprime
  resumen).

→ Volver al [índice](README.md)