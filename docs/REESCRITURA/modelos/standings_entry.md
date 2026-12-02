# Entrada de clasificación (`models/standings_entry.py`)

## Propósito
Define `StandingsEntry`, una dataclass con la fila mínima de una tabla de
clasificación (14 campos) y un método `normalize_class()` que normaliza la
clase de coche aplicando un mapeo local de nombres (variantes LMU/REST a
canónico).

## Rol en el sistema
- Es un DTO plano para filas de tabla de clasificación; lo consumen
  servicios/UI que solo necesitan esa fila.
- Se ejecuta bajo demanda; sin hilos.
- Dependencias: solo stdlib (`dataclasses`). No usa `ClassMapper` a pesar de
  que la funcionalidad de `normalize_class` se solapa con él.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `StandingsEntry` | Dataclass de 14 campos (`slot_id`, `driver_name`, `car_class`, `position`, `laps_completed`, `last_lap_time`, `best_lap_time`, `lap_distance`, `sector`, `pitting`, `penalties`, `vehicle_name`, `vehicle_filename`) + `normalize_class()`. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `StandingsEntry.normalize_class()` | Normaliza `self.car_class` a su nombre canónico. | — | `str` |

## Funciones esenciales (explicación detallada)

### `StandingsEntry.normalize_class()`
- **Qué hace**: traduce el nombre de clase recibido a su canónico.
- **Algoritmo/pasos**:
  1. `upper = self.car_class.upper().strip()` (o "" si None).
  2. Búsqueda en `class_map` (dict local); si no coincide, devuelve el valor
     original.
- **Mapeo local completo**:
  `HYPERCAR`/`HYPERC`/`HYPER`/`LMUHYPERCAR` → "Hypercar";
  `LMP2`/`LMULMP2` → "LMP2"; `LMP2_ELMS`/`ELMS` → "LMP2_ELMS";
  `LMP3`/`LMULMP3` → "LMP3"; `GTE`/`LMUGTE` → "GTE";
  `GT3`/`GT3PRO`/`GT3PROAM`/`LMUGT3` → "GT3".
- **Por qué es imprescindible**: los nombres que manda LMU por REST contienen
  prefijos ("LMU...", "GT3PRO", etc.); la UI asume nombres canónicos.
- **Efectos secundarios**: ninguno.

## Constantes / config relevante
- Dict `class_map` (mencionado arriba) — **duplica** intencionadamente parte de
  `ClassMapper._CLASS_ALIASES`.

## Notas para la reescritura
- Es un módulo de datos + una tabla de mapeo; en otro lenguaje equivale a un
  record + función pura (o tabla lookup).
- El mapeo está duplicado respecto a `models/class_mapper.py` (aunque con
  variantes distintas: aquí son variantes en mayúsculas tipo "LMU*").
- Decidir en la reescritura si unificar con `ClassMapper.normalize()` o
  mantener la copia local (riesgo de divergencia).

## Advertencias / puntos de riesgo
- La búsqueda usa `upper().strip()` como clave del dict (aunque el paso anterior
  ya hace upper), así que las variantes en minúsculas también normalizan.
- Diálogo "LMUHYPERCAR" y "LMUGT3" solo están cubiertos porque se listan
  explícitamente; añadir nuevas variantes requiere tocar este dict (y no el de
  `ClassMapper`).

→ Volver al [índice](README.md)