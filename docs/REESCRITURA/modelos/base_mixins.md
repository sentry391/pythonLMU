# Mixins base (`models/base_mixins.py`)

## Propósito
Proporciona 6 mixins con properties computadas de presentación que comparten
`RaceCar`, `DriverStanding` y clases similares: tiempos formateados, gaps,
estado de pits, estado/fin de carrera, neumáticos, batería e información de
clase. Evita duplicar lógica entre modelos.

## Rol en el sistema
- Los consumen `models.race_car` y `models.driver_standing` (herencia múltiple).
- Se ejecuta bajo demanda (properties calculadas en cada acceso).
- Dependencias: `models.class_mapper` (import diferido *dentro* de properties,
  no a nivel de módulo), `re` (import diferido). Solo stdlib en el import top.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `FormattedTimesMixin` | Formatea mejor/última vuelta, velocidad, sector times y delta. |
| `GapMixin` | Propiedades de diferencia con el líder y el siguiente (tiempo/vueltas). |
| `PitStateMixin` | Estado de pits a partir de `pitting`/`pit_status`/`pit_state`. |
| `StatusMixin` | Estado de carrera, finish_status formateado y estimaciones de combustible. |
| `TireInfoMixin` | Formatea temperatura, presión y desgaste de neumáticos. |
| `BatteryMixin` | Formatea batería (Hypercar) y estado del motor eléctrico. |
| `ClassInfoMixin` | Order/clasificación de clase, badges de posición y nombres de coche. |

## Inventario completo de funciones

### `FormattedTimesMixin`
Atributos requeridos: `best_lap_time`, `last_lap_time`, `speed`,
`best_sector_time_1`, `best_sector_time_2`, `last_sector_time_1`,
`last_sector_time_2`.

| Función | Propósito | Devuelve |
|---|---|---|
| `best_lap_time_formatted` | `M:SS.mmm` (6 dígitos decimales) o "-:--.---" si ≤ 0. | `str` |
| `last_lap_time_formatted` | Igual sobre `last_lap_time`. | `str` |
| `speed_formatted` | `speed` entero, o "---" si ≤ 0. | `str` |
| `speed_kmh` | `car_velocity.velocity * 3.6` si hay `car_velocity`; si no `speed * 3.6`. | `float` |
| `speed_kmh_formatted` | `speed_kmh` entero, o "---". | `str` |
| `best_lap_s1_formatted` | `best_sector_time_1` con 3 decimales o "-.---". | `str` |
| `best_lap_s2_formatted` | Ídem con `best_sector_time_2`. | `str` |
| `best_lap_s3_formatted` | S3 = `best_lap_time - best_sector_time_2` (si s2 > 0, si no - s1). | `str` |
| `last_lap_s1_formatted` | `last_sector_time_1` con 3 decimales o "-.---". | `str` |
| `last_lap_s2_formatted` | `last_sector_time_2 - last_sector_time_1`. | `str` |
| `last_lap_s3_formatted` | `last_lap_time - last_sector_time_2`. | `str` |
| `lap_delta_calc` | `last_lap - best` si ambos > 0, si no 0. | `float` |
| `lap_delta_formatted` | delta con signo y 3 decimales ("0.000" si |delta| < 0.001). | `str` |
| `is_delta_positive` | `lap_delta_calc > 0.05`. | `bool` |
| `is_delta_negative` | `lap_delta_calc < -0.05`. | `bool` |

### `GapMixin`
Atributos requeridos: `time_behind_leader`, `time_behind_next`,
`laps_behind_leader`, `laps_behind_next`.

| Función | Propósito | Devuelve |
|---|---|---|
| `time_ahead_next` | `-time_behind_next` (o 0). | `float` |
| `laps_behind_leader_formatted` | `-NL` si > 0, si no "". | `str` |
| `laps_behind_next_formatted` | `-NL` si > 0, si no "". | `str` |
| `gap_formatted` | `-NL` si vueltas; si no `+{:.1f}` si tiempo > 0; si no "". | `str` |
| `is_gap_close` | `0 < time_behind_next < 1.0`. | `bool` |

### `PitStateMixin`
Atributos requeridos: `pitting`, `pit_status` (o `pit_state`), `in_garage_stall`.

| Función | Propósito | Devuelve |
|---|---|---|
| `pit_status_value` | `pit_status` o `pit_state` como string (respeta enum con `.value`). | `str` |
| `is_entering_pit_lane` | `pit_status_value.upper() == "ENTERING"`. | `bool` |
| `is_in_pit_box` | estado en ("STOPPED", "PITTING"). | `bool` |
| `is_exiting_pit_lane` | `== "EXITING"`. | `bool` |
| `is_pitting_general` | `pitting` o estado en (ENTERING, STOPPED, PITTING, EXITING). | `bool` |
| `is_in_pit` | alias de `is_pitting_general`. | `bool` |

### `StatusMixin`
Atributos requeridos: `finish_status`, `fuel_fraction`, `best_lap_time`,
`car_class_raw`.

| Función | Propósito | Devuelve |
|---|---|---|
| `is_still_racing` | False si finish_status (lower) en (dnf, dns, retired, accident, disqualified, dq, fstat_dnf, fstat_dq, fstat_accident). | `bool` |
| `status_formatted` | Mapeo "[END]"/"DNF"/"DQ"/"ACC" para no-corriendo; si no "→PIT"/"[BOX]PIT"/"PIT→"/"[BOX] PIT"/"Garaje"/"✓". | `str` |
| `finish_status_formatted` | Español: "Finalizado", "DNF", "Descalificado", "Accidente"; prefijos `fstat_*` normalizados. | `str` |
| `is_fuel_low` | `0 < fuel_fraction < 0.15`. | `bool` |
| `is_fuel_critical` | `0 < fuel_fraction < 0.08`. | `bool` |
| `fuel_liters_formatted` | `fuel_fraction * capacidad` (de `ClassMapper`) con 1 decimal + " L". | `str` |
| `estimated_laps_formatted` | `(fuel_fraction * capacidad) / 3.5`; —, 🔴 <3, 🟡 <6, 🟢. | `str` |

### `TireInfoMixin`
Atributos requeridos: `tire_temp_front/rear`, `tire_pressure_front/rear`,
`tire_wear_front/rear`.

| Función | Propósito | Devuelve |
|---|---|---|
| `tire_temp_front_formatted` / `tire_temp_rear_formatted` | `{:.0f}°` si > 0, si no "-". | `str` |
| `tire_pressure_front_formatted` / `tire_pressure_rear_formatted` | `{:.1f}` si > 0, si no "-". | `str` |
| `tire_wear_front_formatted` / `tire_wear_rear_formatted` | `{:.0%}` si > 0, si no "-". | `str` |

### `BatteryMixin`
Atributos requeridos: `battery_percent`, `battery_value`, `max_battery`,
`electric_motor_state`.

| Función | Propósito | Devuelve |
|---|---|---|
| `battery_percent_formatted` | `{:.0f}%` si > 0, si no "". | `str` |
| `battery_exact_formatted` | `valor/max kWh` (1 decimal) si `max_battery > 0`. | `str` |
| `is_battery_low` | `0 < battery_percent < 20`. | `bool` |
| `is_battery_critical` | `0 < battery_percent < 10`. | `bool` |
| `electric_motor_state_formatted` | mapeo 0→"N/A", 1→"Inactivo", 2→"Impulsión", 3→"Regeneración", otro→"Desconocido". | `str` |

### `ClassInfoMixin`
Atributos requeridos: `car_class_raw`, `position_in_class`, `position`,
`vehicle_name`.

| Función | Propósito | Devuelve |
|---|---|---|
| `car_class_order` | `ClassMapper.get_order(car_class_raw)`. | `int` |
| `class_position_badge` | `P{position_in_class}` si > 0. | `str` |
| `position_badge` | `P{position}` si > 0. | `str` |
| `is_hypercar` | `ClassMapper.is_hypercar(car_class_raw)`. | `bool` |
| `is_prototype` | `ClassMapper.is_prototype(...)`. | `bool` |
| `is_gt` | `ClassMapper.is_gt(...)`. | `bool` |
| `car_model_only` | Saca prefijos de clase (`ELM\d{2,4}`, `LMP[23]`, `GTE`, `GT3`, `Hypercar`) y año `\s+20\d{2}$` de `vehicle_name`. | `str` |
| `vehicle_short_name` | Abrevia marcas: "Ferrari "→"F ", "Mercedes "→"M ", "Porsche "→"P ", "Aston Martin "→"AM ", "BMW "→"BMW ", "McLaren "→"McL ", "Lamborghini "→"Lamb ", "Toyota "→"Toy ", "Chevrolet "→"Chevy ", "Ford "→"Ford ". | `str` |

## Funciones esenciales (explicación detallada)

### Formato de tiempos (`FormattedTimesMixin`)
- **Qué hace**: convierte tiempos en segundos a cadenas de reloj.
- **Algoritmo/pasos**: `mins = int(t // 60)`, `secs = t % 60`;
  `f"{mins}:{secs:06.3f}"` (p. ej. `1:23.456`); si t ≤ 0 → `-:--.---`.
  S3 se **deriva** (no existe campo): `best_lap_time - best_sector_time_2`
  (o `- best_sector_time_1` si s2 es 0).
- **Por qué es imprescindible**: la UI muestra estos formatos en toda la
  parrilla.
- **Efectos secundarios**: ninguno.

### `StatusMixin.estimated_laps_formatted`
- **Qué hace**: estima vueltas restantes con el combustible.
- **Algoritmo/pasos**: `capacity = ClassMapper.get_fuel_capacity(car_class_raw)`;
  `estimated = (fuel_fraction * capacity) / 3.5` (consumo fijo de 3.5 L/vuelta);
  "--" si `fuel_fraction <= 0` o `best_lap_time <= 0`; 🔴 si < 3, 🟡 si < 6, 🟢.
- **Por qué es imprescindible**: es la base de la estrategia mostrada al
  broadcaster.
- **Advertencia**: `RaceCar` reimplementa una copia exacta de esta property;
  `DriverStanding` no (no tiene `car_class_raw`).

### `car_model_only` / `vehicle_short_name` (`ClassInfoMixin`)
- Primer regex quita prefijos de clase del nombre del vehículo y un año de 4
  dígitos al final; el segundo aplica reemplazos de marca → abreviatura.
- Utilizado por la UI de overlays para nombres cortos de fábrica.

## Constantes / config relevante
- Umbrales: delta ±0.05 s; gap cercano < 1.0 s; fuel bajo 0.15 / crítico 0.08;
  batería baja 20% / crítica 10%; consumo fijo `3.5` L/vuelta.
- Mapeos de `electric_motor_state` (0-3) y de `status_formatted`/`finish_status_formatted`.
- Mapeo de abreviaturas de marcas en `vehicle_short_name`.

## Notas para la reescritura
- Los imports de `ClassMapper` y `re` son **diferidos** (dentro de properties)
  para evitar ciclos de import; en la reescritura evitar import circular.
- Emojis en `estimated_laps_formatted` y `status_formatted` (🟢🟡🔴, ✓): separar
  presentación de lógica.
- Mixins esperan atributos concretos (duck typing); un port a lenguajes con
  interfaces fuertes debería declararlos.
- `last_lap_s2_formatted`/`last_lap_s3_formatted` calculan *incrementos* (no
  tiempos absolutos), a diferencia de los `best_lap_s*_formatted`.

## Advertencias / puntos de riesgo
- `StatusMixin.is_still_racing` y `DriverStanding.is_still_racing` (local)
  difieren en los estados contemplados ("retired" y `fstat_*`).
- `pit_status_value` traduce enums a `.value`: si el enum cambia los nombres,
  los checks `upper()` se rompen.
- S3 derivado puede dar negativo si los sectores son incoherentes (se muestra
  "-.---").
- `car_model_only` asume formato de nombre de coche LMU; nombres atípicos
  pueden quedar sin limpiar.

→ Volver al [índice](README.md)