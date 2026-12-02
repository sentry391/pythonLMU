# Módulo Class Focus Tracker (`autopilot/class_focus_tracker.py`)

## Propósito
Mide cuánto tiempo ha estado enfocada cada clase de coche (Hypercar, LMP2, GT3, etc.)
y aplica una compensación (penalización por sobre-enfoque / bonificación por abandono)
para balancear la cobertura de cámara entre clases durante la carrera.

## Rol en el sistema
- **Qué consume**: solo `dataclasses`, `typing`, `datetime`, `loguru`.
- **Quién lo consume**: `driver_autopilot_core.py` instancia `ClassFocusTracker()`;
  `driver_autopilot.py` lo usa en los métodos de actualización: `register_classes`,
  `update_compensations(classes, delta_seconds)`, `get_adjustment(car_class)`,
  `on_focus_changed(new_class, previous_class)`, `freeze_accumulation`,
  `unfreeze_accumulation` (líneas 327–341, 499–514, 1019–1021).
  `scoring/enhanced_scorer.py` lo usa igualmente (líneas 64–153) y llama
  `get_adjustment` como factor del score por clase.
- **Cuándo se ejecuta**: al cambiar de foco (`on_focus_changed`) y cada tick de
  actualización con el `delta_seconds` transcurrido.
- **Dependencias importantes**: ninguna externa.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ClassFocusData` | Dataclass por clase: `car_class`, `focus_time_seconds` (tiempo enfocado actual), `accumulated_seconds` (compensación acumulada, se suma a los scores), `freeze_accumulation` (congela el conteo, p. ej. durante FCY). |
| `ClassFocusTracker` | Registro de clases estándar, normalización de nombres, gestión del foco actual, penalizaciones/compensaciones y consultas de ajuste. |

## Inventario completo de funciones
### `ClassFocusTracker`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__()` | Inicializa clases estándar y constantes de penalización/compensación | — | — |
| `_initialize_default_classes()` | Crea `ClassFocusData` para `STANDARD_CLASSES` | — | `None` |
| `_normalize_class_name(car_class)` | Normaliza cualquier nombre a una clase estándar (coincidencia por subcadena) | `str` | `str` |
| `register_class(car_class)` | Registra clase solo si es estándar | `str` | `None` |
| `register_classes(classes)` | Registra múltiples clases | `List[str]` | `None` |
| `on_focus_changed(new_class, previous_class)` | Cierra el conteo de la clase previa y marca la nueva como enfocada | `Optional[str], Optional[str]` | `None` |
| `freeze_accumulation(car_class)` | Pone `freeze_accumulation=True` en la clase | `str` | `None` |
| `unfreeze_accumulation(car_class)` | Pone `freeze_accumulation=False` en la clase | `str` | `None` |
| `update_compensations(classes, delta_seconds)` | Registra clases presentes, acumula tiempo y compensaciones por clase | `List[str], float` | `None` |
| `get_adjustment(car_class)` | Ajuste de compensación de una clase | `str` | `float` |
| `get_debug_info()` | Estado legible con marcadores FOCUSED/FROZEN | — | `str` |
| `get_all_adjustments()` | `{clase: accumulated_seconds}` para todas las clases | — | `Dict[str,float]` |
| `get_focus_percentages()` | Porcentaje de tiempo de foco por clase sobre el total | — | `Dict[str,float]` |
| `reset()` | Restaura tiempos, ajustes y flags de todas las clases | — | `None` |
| `get_summary()` | Resumen `% focus | adjustment` por clase estándar | — | `str` |

## Funciones esenciales (explicación detallada)

### `_normalize_class_name(car_class)`
- **Qué hace**: convierte cualquier variante de nombre a una clase estándar.
- **Algoritmo**: `car_class.upper().strip()`; recorre un mapa fijo y devuelve el valor
  de la **primera** clave que es **subcadena** de la cadena normalizada (iteración en
  orden dict):
  - Hypercar ← `HYPERCAR`, `HYPERC`, `HYPER`, `LMUHYPERCAR`
  - LMP2_ELMS ← `LMP2_ELMS`, `ELMS`
  - LMP2 ← `LMP2`, `LMULMP2`
  - LMP3 ← `LMP3`, `LMULMP3`
  - GTE ← `GTE`, `LMUGTE`, `GTE_PRO`
  - GT3 ← `GT3`, `GT3PRO`, `GT3PROAM`, `LMUGT3`
  - Si nada coincide, `car_class.capitalize()`.
- **Por qué es imprescindible**: unifica los nombres reales del juego con las 6 clases canónicas.

### `update_compensations(classes, delta_seconds)`
- **Qué hace**: avanza el reloj de foco y calcula la compensación acumulada.
- **Algoritmo**:
  1. Registra clases presentes que sean estándar.
  2. Para cada clase estándar, si `freeze_accumulation` → se salta.
  3. Si es la clase enfocada: `focus_time_seconds += delta` y
     `accumulated_seconds += delta * _penalty_per_1s` (`-0.01` por segundo). Penaliza.
  4. Si NO es la enfocada: `compensation_intervals = int(delta / 0.8)` y
     `accumulated_seconds += intervals * _compensation_per_800ms` (`+0.01` por cada 0.8 s). Compensa.
  5. Clamp `accumulated_seconds` a `[_max_penalty=-0.15, _max_compensation=0.25]`.
- **Por qué es imprescindible**: describe el deseo de cobertura equilibrada (factor que se suma al score).
- **Efectos secundarios**: muta `_class_focus_times`.

### `on_focus_changed(new_class, previous_class)`
- **Qué hace**: cierra el bloque de foco anterior y abre el nuevo.
- **Algoritmo**: si `new_class` no es estándar → `_currently_focused_class = None`.
  Si hay clase previa (y está registrada), suma su `focus_time_seconds` a
  `accumulated_seconds` (en realidad, al historial de tiempo) y pone a cero
  `focus_time_seconds`. Marca `_currently_focused_class = normalized_new`.

## Constantes / config relevante
- `STANDARD_CLASSES = ["Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GTE", "GT3"]`.
- Penalización: `_penalty_per_1s = -0.01` (por segundo de foco continuo).
- Compensación: `_compensation_per_800ms = 0.01` (cada 0.8 s SIN foco).
- Límites: `_max_penalty = -0.15`, `_max_compensation = 0.25`.
- `_reset_percentage = 0.30` (constante definida pero **no usada** en el código).

## Notas para la reescritura
- Solo stdlib + `loguru`.
- El ajuste final (`accumulated_seconds`) se añade como bonus/penalización al score de un coche por clase (consumido vía `get_adjustment`).
- `get_focus_percentages` usa `focus_time_seconds` (no `accumulated_seconds`); solo muestra presupuesto de pantalla instantáneo.
- `_reset_percentage` es código muerto (candidato a eliminar).

## Advertencias / puntos de riesgo
- Mapa de normalización por subcadena: `LMP2_ELMS` coincide antes que `LMP2` gracias al orden del dict, pero variantes como `"GT3AM"` no serían estándar (`GT3`, `GT3PRO`, `GT3PROAM`, `LMUGT3` no coinciden).
- Si la clase enfocada deja de estar en la lista de candidatos, `on_focus_changed(None)` limpia el foco y la clase anterior nunca se "cierra" con el tiempo acumulado si aún había `focus_time_seconds`.
- `update_compensations` redondea hacia abajo con `int(delta/0.8)`: con `delta` pequeños (<0.8 s) no se acumula compensación.
- Claves del dict son nombres estándar normalizados; cualquier clase desconocida recibe `0.0` en `get_adjustment`.

→ Volver al [índice](README.md)