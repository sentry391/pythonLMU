# Coche de carrera (`models/race_car.py`)

## Propósito
Define el modelo de datos principal de un coche/piloto en carrera (`RaceCar`),
junto con enums de clase/estado, dataclasses auxiliares (posición, velocidad,
attack mode), un `RaceCarProtocol`, un adaptador (`RaceCarAdapter`) y una
función de conversión (`adapt_to_race_car`). Aporta propiedades calculadas de
presentación vía mixins y helpers de estado (en pista, pits, garage, etc.).

## Rol en el sistema
- Es el modelo central que producen los servicios de datos (REST LMU y shared
  memory) y consumen UI, autopilotos y motor de incidentes.
- Se ejecuta bajo demanda (objetos de datos, sin hilos).
- Dependencias: `models.base_mixins` (6 mixins), `models.class_mapper`
  (`ClassMapper`). Solo stdlib (`dataclasses`, `typing`, `enum`, `re`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `RaceCarProtocol` | `Protocol` con los 16 atributos mínimos + `safe_get()` que todo "RaceCar" debe exponer. |
| `CarClass` | Enum de clases: `HYPERCAR`, `LMP2_ELMS`, `LMP2`, `LMP3`, `GTE`, `GT3`, `PACE_CAR`, `UNKNOWN`. |
| `PitState` | Enum de estado de pits: `NONE`, `PITTING`, `ENTERING`, `IN_PIT`, `EXITING`, `STOPPED`. |
| `ElectricMotorState` | Enum del motor eléctrico: `NA`, `INACTIVE`, `IMPULSION`, `REGENERATION`. |
| `CarVelocity` | Vector velocidad `x/y/z` + `velocity`, con `speed_kmh = velocity * 3.6`. |
| `CarPosition` | Vector posición `x/y/z`. |
| `AttackMode` | `total_count`, `remaining_count`, `time_remaining` (modo ataque/boost). |
| `RaceCar` | Dataclass principal con ~100 campos + propiedades calculadas por mixins y locales. |
| `RaceCarAdapter` | Envuelve un dict u objeto no conforme y lo expone como `RaceCar` (lectura `safe_get`). |

## Inventario completo de funciones

### `RaceCar`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__post_init__()` | Normaliza clase, determina pit state y valida rangos. | — | — |
| `_validate()` | Recorta a 0 los valores negativos; `fuel_fraction` se acota a [0,1]. | — | — |
| `_normalize_class(car_class)` | Convierte una clase canónica a `CarClass` vía `ClassMapper.normalize`. | `car_class` | `CarClass` |
| `_determine_pit_state()` | Devuelve `PITTING` si `pitting` es True, si no `NONE`. | — | `PitState` |
| `safe_get(attr, default=None)` | Lee un atributo devolviendo el default si es None. | `attr`, `default` | `Any` |

Properties: `car_class`, `pit_state`, `is_pitting`, `is_in_garage`,
`is_out_of_race`, `is_still_racing`, `is_problematic`, `dorsal`,
`car_class_order`, `gap_to_leader_formatted`, `gap_to_next_formatted`,
`position_change_formatted`, `fuel_capacity_liters`, `is_on_track`,
`is_in_pit`, `PositionInClass`, `BestLapFormatted`, `cuts_formatted`,
`has_cuts`, `consistency_value`, `consistency_formatted`,
`estimated_laps_formatted`, `status_formatted` — ver sección esencial.

### `RaceCarAdapter`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__init__(data)` | Guarda el objeto/dict fuente. | `data` | — |
| `safe_get(attr, default=None)` | Lee del dict (`get`) u objeto (`getattr`); si el atributo está en `DEFAULT_VALUES` usa su default. | `attr`, `default` | `Any` |
| Properties `slot_id`…`sector` | Devuelven cada campo con su default (16 campos del protocolo). | — | tipo del campo |
| `car_class` | `ClassMapper.normalize(car_class_raw)`. | — | `str` |
| `is_pitting` | True si `pitting` o el sector contiene "PIT"/"PITS". | — | `bool` |
| `is_problematic` | True si finish_status indica fuera, pitting o `lap_distance <= 0`. | — | `bool` |

### Funciones de módulo
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `adapt_to_race_car(data)` | Convierte a `RaceCar`: si ya es `RaceCar` lo devuelve; si es dict lo construye con los 16 campos del protocolo; si tiene `safe_get` lo devuelve tal cual; si no, lo envuelve en `RaceCarAdapter`. | `data` | `RaceCar` (o compatible) |

## Funciones esenciales (explicación detallada)

### `RaceCar.__post_init__()` y `_validate()`
- **Qué hace**: al crear el objeto normaliza `car_class`, fija `_pit_state` y
  valida rangos.
- **Algoritmo/pasos**: `_car_class = _normalize_class(car_class_raw)`;
  `_pit_state = _determine_pit_state()`; `_validate()` recorta a 0 `slot_id`,
  `position`, `laps_completed`, tiempos, gaps, `speed`, `fuel_fraction`,
  `lap_distance`, `penalties`, `cuts`, y acota `fuel_fraction` a ≤ 1.0.
- **Por qué es imprescindible**: evita datos corruptos (p. ej. vueltas
  negativas) que romperían la UI y el ordenado.
- **Efectos secundarios**: ninguno (solo muta el objeto).

### Properties de estado (`is_pitting`, `is_in_garage`, `is_out_of_race`, `is_still_racing`, `is_on_track`, `is_problematic`)
- `is_pitting`: True si `pitting`, o si `sector` contiene "PIT"/"PITS" (upper).
- `is_in_garage`: `finish_status` en ("DNF","DNS","RETIRED") o `lap_distance <= 0`.
- `is_out_of_race`: `finish_status` (lower) contiene dnf/dns/retired/accident/
  disqualified/dq/engine/gearbox/mechanical/collision/excluded.
- `is_still_racing`: no está en garage ni fuera y `lap_distance > 0`.
- `is_on_track`: `not in_garage_stall`, `not is_pitting_general` y
  `is_still_racing`.
- `is_problematic`: `not is_on_track`.

### Formateo de tiempos y gaps
- `gap_to_leader_formatted` / `gap_to_next_formatted`: posición 1 → "Leader";
  gap ≤ 0 → "-"; < 60 s → `+{:.1f}s`; si no `+M:SS.m` (`{seconds:04.1f}`).
- `position_change_formatted`: 0 → "=", positivo → "+N", si no el número.
- `dorsal`: extrae `#(\d+)` de `vehicle_name`; si no, el primer token numérico de
  `vehicle_filename` (split `_`); si no, `str(slot_id)`.

### Consistencia y combustible
- `consistency_value`: `(last_lap - best) / best * 100` (0 si algún tiempo ≤ 0).
- `consistency_formatted`: color por umbral — `<0.5` 🟢, `<1.5` 🟡, `<3.0` 🟠,
  si no 🔴.
- `fuel_capacity_liters`: `ClassMapper.get_fuel_capacity(car_class_raw)`.
- `estimated_laps_formatted`: `(fuel_fraction * capacity) / 3.5`; < 3 🔴, < 6 🟡,
  si no 🟢; "--" si `fuel_fraction <= 0` o `best_lap_time <= 0`.
- `status_formatted`: prioridad — si no sigue corriendo mapea finish_status a
  "[END]"/"DNF"/"DQ"/"ACC" (incluye prefijos `fstat_*`); luego "→PIT"
  (entrando), "[BOX]PIT" (en box), "PIT→" (saliendo), "[BOX] PIT" (pitting),
  "Garaje" (garage), "✓" (en pista).

### `adapt_to_race_car(data)`
- **Qué hace**: unifica cualquier fuente de datos al tipo `RaceCar`.
- **Algoritmo/pasos**: (1) `RaceCar` → se devuelve; (2) dict → `RaceCar(...)`
  mapeando los 16 campos del protocolo con defaults; (3) objeto con `safe_get`
  → se devuelve tal cual; (4) resto → `RaceCarAdapter`.
- **Por qué es imprescindible**: permite que el resto del sistema trate por
  igual datos de REST, shared memory o mocks.

## Constantes / config relevante
- `DEFAULT_VALUES`: dict con los 16 defaults del protocolo (0/0.0/""/False).
- Enum `CarClass` y `PitState` (valores de cadena arriba).
- Emojis de estado/consistencia/combustible (🟢🟡🟠🔴, ✓) — dependen de la UI.

## Notas para la reescritura
- Solo stdlib; el único patrón propio de Python es el mixin múltiple de
  dataclasses y el `Protocol` estructural. En otro lenguaje se puede sustituir
  por interfaces + composición.
- `consistency_formatted` y `estimated_laps_formatted` emiten emojis: la
  reescritura debería separar lógica (valor) de presentación (símbolo).
- La dataclass tiene campos duplicados declarados dos veces (`lap_distance`,
  `track_edge`, `path_lateral`, `is_player`, `pit_lap_distance`, `ve_fraction`,
  `upgrade_pack`); al portar hay que deduplicarlos.
- `import re` se hace dentro de las functions (`dorsal`, `car_model_only`).

## Advertencias / puntos de riesgo
- `_validate()` recorta en silencio (sin log); datos fuera de rango se silencian.
- `is_pitting` hace `upper()` sobre `sector` con guardas para tipos raros.
- `RaceCarAdapter.is_problematic` tiene una lista de estados distinta a la de
  `RaceCar.is_out_of_race`; comportamientos pueden divergir según la fuente.
- `estimated_laps_formatted` usa un consumo fijo de `3.5` L/vuelta (valor mágico).

→ Volver al [índice](README.md)
