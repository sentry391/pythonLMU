# MetricsDashboard (`core/metrics_dashboard.py`)

## Propósito
Proporciona visualización y análisis del rendimiento del sistema de aprendizaje:
genera informes HTML, gráficos PNG y estadísticas en vivo/exportadas. Agrega el
historial de decisiones y feedback para medir la mejora del sistema.

## Rol en el sistema
- **Qué lo consume**: el controlador que registra cada decisión/feedback
  (`record_decision`), el learning engine (importancia de features) y el usuario
  para revisar informes.
- **Qué consume él**: `matplotlib` + `seaborn` (opcionales, para gráficos);
  `os`, `json`, `csv`, `datetime`, `dataclasses`, `logging` (Stdlib).
- **Cuándo se ejecuta**: bajo demanda; se registran decisiones en tiempo real y los
  plots/informes se generan puntualmente.
- **Dependencias importantes**: matplotlib/seaborn opcionales (`MATPLOTLIB_AVAILABLE`);
  sin ellos, solo se generan informes/exportaciones sin gráficos (imágenes `None`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `TimeSeriesPoint` | Dataclass: punto de serie temporal (timestamp, value, label) |
| `LearningDashboard` | Dashboard: registra, agrega y visualiza métricas de aprendizaje |

## Inventario completo de funciones

### `LearningDashboard`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `LearningDashboard.__init__` | Crea `output_dir`, listas de datos, estilo de seaborn si hay matplotlib | `output_dir="reports"` | — |
| `LearningDashboard.record_decision` | Registra una decisión + feedback y actualiza accuracy | `decision_type, feedback, decision, timestamp=None` | — |
| `LearningDashboard._update_accuracy` | Calcula accuracy móvil (últimos 50) y lo añade a historial | `timestamp` | — |
| `LearningDashboard.record_feature_importance` | Guarda importancias de features | `importance: Dict[str, float]` | — |
| `LearningDashboard.plot_accuracy_over_time` | Gráfico de línea de accuracy % con líneas de referencia 50/70 | `filepath=None` | `Optional[str]` (ruta) |
| `LearningDashboard.plot_feature_importance` | Gráfico de barras horizontales top-N features | `filepath=None, top_n=15` | `Optional[str]` |
| `LearningDashboard.plot_decision_distribution` | Pie + barras de tasa de éxito por tipo | `filepath=None` | `Optional[str]` |
| `LearningDashboard.plot_feedback_histogram` | Histograma + distribución acumulada de feedback | `filepath=None` | `Optional[str]` |
| `LearningDashboard.generate_report` | Informe HTML completo con stats y charts embebidos | `filepath=None` | `str` (ruta) |
| `LearningDashboard._generate_html_report` | Compone el HTML del informe | `total_decisions, successes, overall_accuracy, avg_feedback, type_stats, charts, feature_importance` | `str` |
| `LearningDashboard.live_stats` | Cadena de texto formateada para consola | — | `str` |
| `LearningDashboard.export_csv` | Exporta decisiones a CSV | `filepath=None` | `str` (ruta) |
| `LearningDashboard.export_json` | Exporta todos los datos a JSON | `filepath=None` | `str` (ruta) |
| `LearningDashboard.reset` | Vacía todos los datos | — | — |
| `LearningDashboard.get_summary` | Resumen de stats | — | `Dict[str, Any]` |

## Funciones esenciales (explicación detallada)

### `record_decision`
- **Qué hace**: registra feedback y decisión y actualiza la métrica de accuracy.
- **Algoritmo/pasos**:
  1. Si `timestamp is None` → `datetime.now()`.
  2. Añade `TimeSeriesPoint(timestamp, value=feedback, label=decision_type)` a
     `_feedback_history`.
  3. Añade a `_decision_history` un dict `{timestamp, type, decision: str(decision),
     feedback, success: feedback >= 0.5}`.
  4. Llama `_update_accuracy(timestamp)`.
- **Por qué es imprescindible**: es la única fuente de datos del dashboard.
- **Efectos secundarios**: escribe en ambas listas en memoria.

### `_update_accuracy`
- **Qué hace**: mantiene la serie temporal de accuracy móvil.
- **Algoritmo/pasos**: si `len(_feedback_history) < 5` no hace nada. Toma las
  **últimas 50** entradas, `successes` = nº con `value >= 0.5`,
  `accuracy = (successes/len)*100`, y añade `TimeSeriesPoint(timestamp, accuracy)` a
  `_accuracy_history`.
- **Por qué es imprescindible**: genera el histórico del plot de accuracy.

### `plot_accuracy_over_time`
- **Qué hace**: dibuja accuracy % vs tiempo con `matplotlib`.
- **Algoritmo/pasos**: sin matplotlib o con <2 puntos devuelve `None`. Crea figura
  12×5, plotea línea azul con marcadores, añade `axhline` en `y=50` (Random) rojo
  punteado y `y=70` (Target) verde punteado. Ruta por defecto
  `reports/accuracy_YYYYmmdd_HHMMSS.png`; guarda a `dpi=150`, cierra la figura y
  devuelve la ruta.

### `plot_feature_importance`
- **Qué hace**: barras horizontales de las top-N importancias.
- **Algoritmo/pasos**: sin matplotlib o sin datos devuelve `None`. Ordena por valor
  descendente, toma `top_n` (default 15), colores `viridis`, barras horizontales
  invertidas (`[::-1]`), guarda `reports/feature_importance_*.png` (dpi 150).

### `plot_decision_distribution`
- **Qué hace**: comparativa de tipos de decisión.
- **Algoritmo/pasos**: dos subplots: pie con distribución de tipos (`autopct='%1.1f%%'`)
  y barras con tasa de éxito por tipo (éxito = feedback >= 0.5), con `axhline(50)`.

### `plot_feedback_histogram`
- **Qué hace**: distribución de scores de feedback.
- **Algoritmo/pasos**: histograma con 20 bins (`axvline` en 0.5) + CDF
  (`sorted_values`, proporción acumulada).

### `generate_report`
- **Qué hace**: genera informe HTML completo.
- **Algoritmo/pasos**:
  1. Ruta por defecto `reports/report_YYYYmmdd_HHMMSS.html`.
  2. Genera los 4 charts (llamando a los plots sin filepath).
  3. Calcula stats: `total_decisions`, `successes`, `overall_accuracy = %
     (successes/total)`, `avg_feedback = media de _feedback_history`.
  4. `type_stats`: por tipo → `{count, successes, accuracy%}`.
  5. Compone HTML con `_generate_html_report` (CSS dark theme, tarjetas de stats,
     tablas por tipo, tabla de features top-20, `<img>` embebidas referenciadas por
     `os.path.basename(path)`) y escribe el fichero (UTF-8).
- **Por qué es imprescindible**: es la salida principal de análisis al usuario.

### `live_stats`
- **Qué hace**: devuelve una cadena de consola con recuadro de stats (total,
  successes, accuracy, avg feedback, desglose por tipo). `"No decisions recorded
  yet."` si no hay datos.

### `export_csv` / `export_json`
- **CSV**: cabecera `timestamp, type, decision, feedback, success`; una fila por
  decisión. Ruta `reports/learning_data_*.csv`.
- **JSON**: dict con `generated_at`, `decisions`, `accuracy_history`,
  `feature_importance` y `summary` (`total_decisions`, `successes`,
  `accuracy` = media de feedback — nota: aquí "accuracy" es media de feedback, no
  % de éxitos). Ruta `reports/learning_data_*.json`, `default=str` al serializar.

### `get_summary`
- **Qué hace**: resumen en dict. Nota: `accuracy` y `avg_feedback` se devuelven
  fijos a `0` (no se calculan; el resto de campos sí).

## Constantes / config relevante
| Constante | Valor | Significado |
|---|---|---|
| `output_dir` (default) | `"reports"` | Directorio de salida (se crea en `__init__`) |
| Ventana de accuracy | `50` | Últimas N decisiones para el accuracy móvil |
| Mínimo para accuracy | `5` | Entradas de feedback necesarias para `_update_accuracy` |
| Referencias del plot | `50` / `70` | Random / Target en el gráfico de accuracy |
| `top_n` (default) | `15` | Features top en el bar chart |
| Features del informe HTML | `20` | Top-20 en la tabla de importancia |
| `dpi` de plots | `150` | Resolución al guardar |
| Figura accuracy | `(12, 5)` | Tamaño del plot de accuracy |
| Nombre de ficheros | `accuracy_*`, `feature_importance_*`, `decision_distribution_*`, `feedback_histogram_*`, `report_*`, `learning_data_*` | Patrón `%Y%m%d_%H%M%S` |

## Notas para la reescritura
- Gráficos dependen de **matplotlib + seaborn** (`matplotlib.use('Agg', force=True)`
  para backend sin display; `sns.set_style("darkgrid")`; `plt.rcParams['figure.figsize'] =
  (12, 6)`). Sin ellos el sistema degrada: los plots devuelven `None` y el HTML
  simplemente no incluye imágenes.
- En otro lenguaje, los gráficos se pueden emular con librerías de charting
  (Chart.js, Plotly, SVG) o generar SVG/PNG.
- El informe HTML es una plantilla f-string con CSS embebido; fácil de portar.
- `export_json` usa `default=str` para serializar datetimes (en JSON puro hay que
  convertir a ISO antes).
- El "accuracy" aparece con dos significados distintos: en `_update_accuracy`/
  `live_stats` es % de éxitos (`>= 0.5`); en `export_json.summary` es la **media**
  de feedback. No son equivalentes.

## Advertencias / puntos de riesgo
- `get_summary` devuelve `accuracy: 0` y `avg_feedback: 0` fijos (campos no
  implementados, pese a estar en el return). Usar `live_stats` o `export_json` para
  valores reales.
- Los plots requieren ≥2 puntos de accuracy o `None` (no lanza error).
- Los gráficos se guardan con rutas relativas; `_generate_html_report` usa
  `os.path.basename(path)` para las imágenes, así que el HTML debe abrirse en el
  mismo directorio que las PNG.
- Sin matplotlib instalado, `MATPLOTLIB_AVAILABLE = False` y `_init_` salta el estilo;
  los métodos de plot devuelven `None` (no fallan).
- `_decision_history` guarda `decision` como `str(decision)` y `timestamp` como
  objeto `datetime` (se serializa con `.isoformat()` en exports).
- El historial crece sin límite en memoria (no hay poda); para carreras largas
  conviene compactar o exportar periódicamente.

→ Volver al [índice](README.md)