# Módulo Utils (`autopilot/utils.py`)

## Propósito
Conjunto de funciones auxiliares thread-safe y de validación para el Autopilot:
acceso seguro a atributos, división segura, estado compartido con locks, callbacks
seguros, estadísticas, logging, gestión de cooldowns/focus, scoring básico de
posición y proximidad, snapshots de telemetría y exportación de datos de
aprendizaje.

## Rol en el sistema
- **Consumidores**: `driver_autopilot.py`, `driver_autopilot_learning.py`,
  `driver_autopilot_core.py` y `driver_autopilot_v2.py` importan las funciones helper
  (`safe_getattr`, `safe_divide`, `validate_car_data`, `calculate_position_score`,
  `calculate_proximity_score`, `safe_getattr_safe`). Las clases `ThreadSafeState`,
  `SafeCallbacks`, `ThreadSafeStats`, `SafeLogger` y `safe_publish_event` /
  `safe_subscribe_event` son la interfaz con el `EventBus`.
- **Quién lo consume**: es una librería de utilidades; no se ejecuta en hilo propio.
  Se llama bajo demanda desde los bucles del autopilot.
- **Dependencias**: `threading`, `time`, `datetime`, `os`, `typing`, `loguru.logger`.
  No depende de otros módulos `autopilot`, solo de `loguru`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ThreadSafeState` | Diccionario `key -> value` protegido con `threading.Lock` (get/set/delete/copy/contains). |
| `SafeCallbacks` | Lista de callables protegida por lock; registrar, quitar, invocar todos con aislamiento de excepciones. |
| `ThreadSafeStats` | Contadores/medias thread-safe con un diccionario de 8 claves fijas de telemetría de decisiones. |
| `SafeLogger` | Envoltorio de `loguru` que nunca lanza: formatea el mensaje con prefijo `[DriverAutopilot]`. |

## Inventario completo de funciones
### Funciones de seguridad / validación
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `safe_divide(a, b, default=0.0)` | División con comprobación de cero | `float, float, float` | `a/b` si `b != 0`, si no `default` |
| `safe_getattr(obj, attr_name, default=None)` | `getattr` seguro | `Any, str, Any` | valor del atributo o `default` |
| `safe_setattr(obj, attr_name, value)` | `setattr` seguro | `Any, str, Any` | `bool` (éxito) |
| `safe_getattr_safe(obj, attr_name, default=None)` | `getattr` seguro capturando cualquier excepción | `Any, str, Any` | valor o `default` |
| `safe_call_with_fallback(func, fallback=None, *args, **kwargs)` | Ejecuta `func` y devuelve `fallback` si lanza excepción | `callable, Any, *args, **kwargs` | resultado o `fallback` |
| `safe_execute(func, error_handler=None)` | Ejecuta `func()`; si falla, llama `error_handler(e)` (opcional) | `callable, callable=None` | resultado o `None` |
| `validate_car_data(car)` | Valida que el coche tenga `slot_id`, `driver_name`, `position`, `car_class_raw` y que `slot_id`/`position` no sean `None` | `Any` (car) | `bool` |
| `safe_get_car_by_slot(race_data, slot_id)` | Llama `race_data.get_car_by_slot(slot_id)` con try/except | `Any, int` | `Optional[Any]` |
| `safe_update_focus_car(safe, race_data, slot_id)` | Comprueba que existe el coche del slot (no actualiza nada realmente) | `Any, Any, int` | `bool` |
| `safe_extract_telemetry(telemetry_data, slot_id)` | Devuelve `telemetry_data[slot_id]` u `{}` si no existe | `Dict, int` | `Dict` |
| `check_replay_active(client, timeout=1.0)` | Comprueba si hay replay activo (el timeout no se usa) | `Any, float` | `bool` |

### Cooldown / tiempos
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `calculate_cooldown_status(current_time, last_focused_time, cooldown_seconds)` | True si sigue en cooldown (tiempo transcurrido < cooldown) | `datetime, datetime, float` | `bool` (False si sin dato o error) |
| `get_cooldown_time_remaining(current_time, last_focused_time, cooldown_seconds)` | Segundos restantes de cooldown | `datetime, datetime, float` | `float` (≥ 0; `cooldown_seconds` si sin dato) |

Ambas convierten `last_focused_time` a timestamp con `.timestamp()` si lo posee
(sino lo usan tal cual), capturan `AttributeError/TypeError/OverflowError`.

### EventBus
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `safe_publish_event(event_bus, event_type, data, source)` | Publica evento con try/except, loguea en debug si falla | `Any, str, Dict, str` | `bool` |
| `safe_subscribe_event(event_bus, event_type, callback, source=None)` | Suscribe callback con try/except | `Any, str, callable, str=None` | `bool` |

### Scoring
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `calculate_position_score(car, cars, phase=None)` | Score de posición normalizado | `Any, List[Any], str=None` | `float` |
| `calculate_proximity_score(car, cars)` | Score de proximidad al coche más cercano | `Any, List[Any]` | `float` |

### Telemetría y datos de aprendizaje
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `safe_create_telemetry_snapshot(client, race_data, pinned_car_service)` | Crea snapshot `{timestamp, human_selected_slot_id, human_selected_driver, cars_data[], autopilot_candidates[], race_phase}` | `Any, Any, Any` | `Optional[Dict[str, Any]]` (`None` si sin coches/coche humano) |
| `safe_export_learning_data(decision_history, filepath)` | Exporta CSV `timestamp,slot_id,position,battle_intensity,feedback` | `List[Dict], str` | `bool` |

## Funciones esenciales (explicación detallada)

### `calculate_position_score(car, cars, phase=None)`
- **Qué hace**: score de posición (0–100). Calcula `normalized_pos = safe_divide(car_pos, max_position) * 100`, donde `positions = sorted([c.position for c in cars])`.
- **Algoritmo**: si no hay coches → 0.0. Si `max_position == min_position` → 100.0 (todos empatados). Si no, divide la posición del coche entre la posición máxima y multiplica por 100. `phase` se acepta pero **no se usa**.
- **Por qué es imprescindible**: base del scoring por posición usado en la selección de pilotos.
- **Efectos secundarios**: ninguno; captura `AttributeError/TypeError` → 0.0.

### `calculate_proximity_score(car, cars)`
- **Qué hace**: score de proximidad (máx 100) al coche más cercano por hueco temporal.
- **Algoritmo**: si el `slot_id` del coche no está en la lista → 0.0. Entre todos los demás coches busca el `min_gap` de `abs(time_behind_leader)` (ignora gaps ≤ 0). Si `min_gap <= 0` → 50.0 ("directamente detrás"). Si no: `proximity = safe_divide(3.0, min_gap) * 50`, limitado a `min(100, proximity)`. Constantes clave: factor 3.0 y escala 50, tope 100.
- **Por qué es imprescindible**: cuantifica la intensidad de batalla por cercanía.
- **Efectos secundarios**: ninguno.

### `safe_export_learning_data(decision_history, filepath)`
- **Qué hace**: escribe CSV con cabecera fija y una fila por decisión.
- **Algoritmo**: si `decision_history` vacío → warning y `False`. Crea directorio con `os.makedirs(... exist_ok=True)`. Escribe cabecera `timestamp,slot_id,position,battle_intensity,feedback` y por cada elemento lee con `safe_getattr` esos 5 campos (no usa `.get()`, usa `getattr`), saltando errores.
- **Por qué es imprescindible**: alimenta el dataset de entrenamiento del sistema de aprendizaje.
- **Efectos secundarios**: escribe archivo en disco; logging de errores.

### Clase `ThreadSafeStats`
- **Qué hace**: almacén de estadísticas con 8 claves fijas: `total_decisions`, `ml_decisions`, `fallback_decisions`, `early_switches`, `avg_feedback`, `evaluations_done`, `overtakes_captured`, `time_improvements`.
- **Algoritmo**: `increment(key)` suma 1 si existe; `set_avg`/`set` fijan valor si existe; `reset` restaura el dict base.
- **Por qué es imprescindible**: métricas de rendimiento del autopilot compartidas entre hilos.

## Constantes / config relevante
- Claves de `ThreadSafeStats` (dict base, valores iniciales): `total_decisions=0`, `ml_decisions=0`, `fallback_decisions=0`, `early_switches=0`, `avg_feedback=0.0`, `evaluations_done=0`, `overtakes_captured=0`, `time_improvements=0`.
- Formato CSV de exportación: cabecera `timestamp,slot_id,position,battle_intensity,feedback`.
- `calculate_cooldown_status`: umbral en segundos pasado como parámetro.
- `calculate_proximity_score`: constantes mágicas `3.0` (factor), `50` (escala), tope `100`, valor directo `50.0` cuando gap ≤ 0.
- `SafeLogger` prefijo por defecto `"[DriverAutopilot]"`.

## Notas para la reescritura
- Dependencias: solo `threading`, `time`, `datetime`, `os`, `loguru`. `loguru.logger` aporta `.info/.debug/.error/.warning` y `opt(exception=True)`.
- `threading.Lock` se usa para sincronizar dicts/listas; en C# usará `lock`/`Monitor`, en C++ `std::mutex`, en Go `sync.Mutex`.
- Payload de `safe_create_telemetry_snapshot`: el parámetro `client` y `pinned_car_service` se pasan pero **no se usan** dentro.
- Cuidado con el formato `.format(*args, **kwargs)` de `SafeLogger`: lanza si el mensaje no contiene placeholders y hay args → se captura y se loguea warning.

## Advertencias / puntos de riesgo
- `safe_update_focus_car` no ejecuta ninguna escritura real a pesar del nombre: solo verifica la existencia del coche y devuelve `bool`.
- `check_replay_active` recibe `timeout` pero no lo aplica (valor muerto).
- `safe_getattr` y `safe_getattr_safe` son casi idénticas; la segunda captura `Exception` genérica.
- Varios `except Exception` silenciosos: problemas difíciles de depurar en producción.
- Las fechas pueden ser `datetime` o números (timestamp); se resuelven con `hasattr(last_focused_time, 'timestamp')`.

→ Volver al [índice](README.md)