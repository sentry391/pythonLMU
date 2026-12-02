# Posición de piloto (`models/driver_standing.py`)

## Propósito
Define `DriverStanding`, una dataclass con la clasificación de un piloto que
hereda los mismos 6 mixins que `RaceCar`. Es el punto de conversión entre
`RaceCar` y `DriverStanding` (`from_race_car` / `to_race_car`) y aporta
properties extra de presentación (color de clase, dorsal, indicador de batalla).

## Rol en el sistema
- Lo producen los servicios de clasificación (standings) y lo consumen la UI de
  tablas/overlays y el ordenado por posición.
- Se ejecuta bajo demanda; sin hilos.
- Dependencias: `models.race_car` (`RaceCar`, `CarClass`, `CarVelocity`,
  `CarPosition`, `AttackMode`), `models.base_mixins` (6 mixins),
  `models.class_mapper` (`ClassMapper`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `DriverStanding` | Dataclass con los campos de clasificación de un piloto + properties calculadas. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__post_init__()` | Calcula `_car_class_order` y `_dorsal`, y valida rangos. | — | — |
| `_validate()` | Recorta negativos y acota `fuel_fraction` a [0,1]. | — | — |
| `_extract_dorsal()` | Busca `(\d+)` en `vehicle_name` o `vehicle_filename`; si no, `str(slot_id)`. | — | `str` |
| `from_race_car(car, position_in_class=0)` | Classmethod: construye un `DriverStanding` desde un `RaceCar`. | `car`, `position_in_class` | `DriverStanding` |
| `to_race_car()` | Convierte de vuelta a `RaceCar` copiando todos los campos. | — | `RaceCar` |
| `car_class_order` (property) | Orden de clase calculado. | — | `int` |
| `class_color` (property) | Color hex de la clase (`ClassMapper.get_color`). | — | `str` |
| `display_car_number` (property) | Dorsal extraído. | — | `str` |
| `time_behind_leader_formatted` / `time_behind_next_formatted` | Gaps formateados (pos 1 → "Leader"; <60 s → `+{:.1f}`; si no `+M:SS.m`). | — | `str` |
| `position_change_formatted` | 0 → "=", positivo → "+N", si no el número. | — | `str` |
| `pit_state` | `pit_status` si existe, si no "PIT" si `pitting`, si no "". | — | `str` |
| `battle_indicator` | "BATTLE" si `0 < time_behind_next < 2.0`, si no "". | — | `str` |
| `is_on_track` | True si sigue corriendo, `lap_distance > 0` y no en pits. | — | `bool` |
| `is_problematic` | `not is_on_track`. | — | `bool` |
| `PositionInClass` | `position_in_class`. | — | `int` |
| `BestLapFormatted` | `best_lap_time_formatted` (mixin). | — | `str` |
| `is_still_racing` | False si finish_status (lower) en (dnf, dns, retired, accident, disqualified, dq). | — | `bool` |
| `cuts_formatted` / `has_cuts` | Cadena con nº de cortes si > 0 / bool. | — | `str` / `bool` |
| `status_formatted` | Igual esquema que `RaceCar.status_formatted` ("[END]"/"DNF"/"DQ"/"ACC", "→PIT", "[BOX]PIT", "PIT→", "[BOX] PIT", "Garaje", "✓"). | — | `str` |

(El resto de properties vienen del mixin `FormattedTimesMixin`, `GapMixin`,
`PitStateMixin`, `StatusMixin`, `TireInfoMixin`, `BatteryMixin`,
`ClassInfoMixin` — ver `base_mixins.md`.)

## Funciones esenciales (explicación detallada)

### `from_race_car(car, position_in_class=0)`
- **Qué hace**: adapta un `RaceCar` a `DriverStanding`.
- **Algoritmo/pasos**: copia los campos de clasificación
  (slot, nombre, posición, vueltas, tiempos, distancia, sector, pits,
  penalizaciones, vehículo, equipo, stint, velocidad, gaps, delta, cambio de
  posición, finish_status). `car_class = car.car_class.value` si existe el enum,
  si no `car_class_raw`. `position_in_class` se pasa por parámetro.
  NOTA: no copia los campos API extendidos ni datos de telemetría; se pierden.
- **Por qué es imprescindible**: es la entrada de la tabla de clasificación en
  la UI desde un `RaceCar`.

### `to_race_car()`
- **Qué hace**: convierte el `DriverStanding` de vuelta a `RaceCar`.
- **Algoritmo/pasos**: construye un `RaceCar` copiando los campos de
  clasificación y, además, TODOS los campos API extendidos y de telemetría que
  `DriverStanding` haya conservado (steam_id, car_number, flags, posición,
  velocity, attack_mode, batería, motor eléctrico, neumáticos, sectores, cuts,
  pits/stint, estado del piloto, penalizaciones, híbrido/ERS, tyres,
  aceleraciones, wetness, etc.). `car_class_raw = self.car_class` y mapea
  `tire_compound_name_front/rear` a `tire_compound_front/rear`.
- **Por qué es imprescindible**: permite pasar de la tabla de clasificación
  (UI) de vuelta al modelo completo de carrera.
- **Efectos secundarios**: ninguno; crea un objeto nuevo.

### `_extract_dorsal()` y `_validate()`
- `_extract_dorsal`: primer número de `vehicle_name` o `vehicle_filename`;
  fallback `str(slot_id)`. A diferencia de `RaceCar.dorsal`, no usa `#` ni
  split por `_`, solo `re.search(r'(\d+)', nombre)`.
- `_validate`: igual que `RaceCar._validate` (recorta negativos, acota
  `fuel_fraction`).

## Constantes / config relevante
- Umbral de `battle_indicator`: `time_behind_next < 2.0` s.
- Lista de estados fuera de carrera en `is_still_racing`.

## Notas para la reescritura
- `DriverStanding` reimplementa localmente un subconjunto de lo que ya
  ofrecen los mixins (`is_still_racing`, `status_formatted`, `is_on_track`,
  `time_*_formatted`, `position_change_formatted`), con diferencias sutiles
  (p. ej. `is_still_racing` local no incluye `fstat_*` ni "retired" como el
  mixin `StatusMixin`). En la reescritura conviene unificar.
- El campo `car_class` es `str` (no `CarClass` enum) en `DriverStanding`.
- `pit_state` property devuelve string pero en `RaceCar` hay un enum `PitState`;
  no son intercambiables sin conversión.

## Advertencias / puntos de riesgo
- `from_race_car` descarta campos API extendidos y telemetría: si se usa en un
  pipeline que después espera `RaceCar` completo (vía `to_race_car`), los
  valores perdidos vuelven a defaults; solo `to_race_car` con un
  `DriverStanding` poblado por otra vía los conserva.
- `is_still_racing` (local) y `StatusMixin.is_still_racing` difieren en los
  estados contemplados: revisar cuál aplica según la clase que lo invoque.
- `dorsal` se calcula una sola vez en `__post_init__`; si `vehicle_name` cambia
  después, no se recalcula.

→ Volver al [índice](README.md)