# Coche híbrido (`models/hybrid_race_car.py`)

## Propósito
Define `HybridRaceCar`, una dataclass que **fusiona** datos de dos fuentes: los
campos de clasificación que vienen de la API REST de LMU (~5 Hz) y los de
telemetría que vienen de la memoria compartida (~50-100 Hz), más estado de
penalizaciones, combustible, batería y flags de carrera, con métodos de
actualización específicos por fuente. El nombre "híbrido" hace referencia a la
mezcla de datos, además del sistema híbrido/Hypercar que modela parcialmente.

## Rol en el sistema
- Lo produce y mantiene `HybridDataService` (que fusiona `RaceDataService` +
  lector de shared memory) y lo consume la UI/overlays de estado de coche.
- Se ejecuta bajo demanda; sin hilos; se actualiza mediante llamadas
  `update_from_api(...)` / `update_from_shared_memory(...)`.
- Dependencias: solo stdlib (`dataclasses`, `typing`, `enum`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `LMU_PenaltyTypes` | Enum de penalizaciones: `NO_PENALTY`, `DRIVE_THROUGH`, `STOP_AND_GO`, `TIME_PENALTY`, `PENALTY_35`, `PENALTY_45`, `WARNING`, `SLOW_DOWN`. |
| `HybridRaceCar` | Dataclass que combina API + shared memory + estado. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `update_from_api(api_car)` | Copia los campos de clasificación desde un objeto API (usa `api_car.pitting`, `api_car.car_class`, `api_car.dorsal`, ...). | `api_car` | — |
| `update_from_shared_memory(sm_data)` | Copia desde un dict de telemetría (`speed`, `rpm`, `throttle`, `brake`, `steer`, `gear`, `penalty`, `cuts`, `fuel_liters`, `fuel_percent`, `battery_*`, compuestos). Crea la instancia de `LMU_PenaltyTypes` con `LMU_PenaltyTypes(sm_data.get('penalty', 'NoPenalty'))`. | `sm_data` (dict) | — |
| `get_penalty_description()` | Descripción legible de la penalización actual (español/inglés según valor). | — | `str` |
| `position_change` (getter/setter) | Acceso al campo privado `_position_change`. | `value` (en setter) | `int` |

Nota: `update_from_api` y `update_from_shared_memory` **no devuelven nada**;
mutan el objeto.

## Funciones esenciales (explicación detallada)

### `update_from_api(api_car)`
- **Qué hace**: recibe cualquier objeto con interface tipo API
  (`position`, `laps_completed`, `best_lap_time`, ..., `dorsal`) y copia esos
  campos. No valida tipos.
- **Figura clave**: el objeto fuente usa `api_car.car_class` y `api_car.dorsal`
  (property de `RaceCar`), así que el productor esperado es `RaceCar` (o un
  adaptador compatible).
- **Por qué es imprescindible**: solo la API aporta posición/vueltas/tiempos
  de vuelta a ~5 Hz.
- **Efectos secundarios**: muta los campos de clasificación.

### `update_from_shared_memory(sm_data)`
- **Qué hace**: recibe un dict con `speed`, `rpm`, `throttle`, `brake`, `steer`,
  `gear` (telemetría cruda m/s o km/h según quien lo rellene), `penalty` (str),
  `cuts`, `fuel_liters`, `fuel_percent`, `battery_percent`, `battery_value`,
  `max_battery` y los compuestos `front_tire_compound`/`rear_tire_compound`.
- **Algoritmo/pasos**: asigna cada valor con `.get(clave, default)`;
  `self.current_penalty = LMU_PenaltyTypes(sm_data.get('penalty', 'NoPenalty'))`
  — debe ser una cadena válida del enum, si no lanza `ValueError`;
  los compuestos solo se sobrescriben si el dict trae un valor no vacío
  (`if sm_data.get('front_tire_compound')`).
- **Por qué es imprescindible**: aporta la telemetría de alta frecuencia.

### `get_penalty_description()`
- Mapa `LMU_PenaltyTypes → str`: "Sin penalización", "Drive Through",
  "Stop & Go", "Penalización de tiempo", "35s penalty", "45s penalty",
  "Advertencia", "Slow Down"; por defecto `str(current_penalty.value)`.

## Constantes / config relevante
- Fuentes: API ~5 Hz vs shared memory ~50-100 Hz (comentado en el código).
- Flags de estado por defecto: `is_in_pit=False`, `is_on_track=True`,
  `is_still_racing=True`.
- `position_change` privado (inicial 0) con property.

## Notas para la reescritura
- Los defaults son valores 0/vacíos; es un "coche vacío" hasta que se llaman los
  `update_*`. En otro lenguaje, plantear creación inmutable o patrón builder.
- El dict de telemetría (shared memory) es un mapeo plano; la reescritura puede
  tiparlo con un DTO dedicado.
- `LMU_PenaltyTypes(cadena)` lanza error si el juego manda un valor no listado.
- Las descripciones mezclan español e inglés (dato de presentación).

## Advertencias / puntos de riesgo
- `update_from_api` depende de properties de `RaceCar` (`dorsal`, `pitting`,
  `car_class`); si el objeto fuente no las tiene, falla con `AttributeError`.
- `update_from_shared_memory` asigna `speed` tal cual; si el productor manda
  m/s en vez de km/h, el valor queda incorrecto sin conversión.
- Los campos `is_in_pit`/`is_on_track`/`is_still_racing` **no se actualizan**
  por ningún `update_*`: deben rellenarse externamente o quedar en su default.

→ Volver al [índice](README.md)