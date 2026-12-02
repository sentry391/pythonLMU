# Mapeador de clases (`models/class_mapper.py`)

## Propósito
Normalización centralizada de la clase de coche: convierte cualquier cadena
bruta (de la API o de la memoria compartida) a un nombre canónico, asigna
orden/peso de clase, capacidad de combustible, colores hexadecimales y tests de
categoría (hypercar/prototipo/GT). Elimina la duplicación entre `RaceCar`,
`DriverStanding` y otros módulos.

## Rol en el sistema
- Lo consumen `models.race_car`, `models.driver_standing`, los mixins
  (`ClassInfoMixin`, `StatusMixin`), el autopilot y la UI de classificación.
- Se ejecuta bajo demanda (métodos de clase estáticos; sin estado por instancia).
- Dependencias: solo stdlib (`enum`, `typing`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `CarClassOrder` | `IntEnum` con el orden de clases: `PACE_CAR=0`, `HYPERCAR=1`, `LMP2_ELMS=2`, `LMP2=2`, `LMP3=3`, `GT3=4`, `GTE=5`, `UNKNOWN=99`. |
| `ClassMapper` | Clase con métodos `@classmethod` estáticos de normalización/multi­conó. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ClassMapper.normalize(raw_class)` | Normaliza una cadena a nombre canónico (o "Unknown"). | `raw_class` | `str` |
| `ClassMapper.get_order(class_name)` | Valor de orden (menor = más rápido). | `class_name` | `int` |
| `ClassMapper.get_fuel_capacity(class_name)` | Capacidad de combustible en litros. | `class_name` | `float` |
| `ClassMapper.is_hypercar(class_name)` | ¿Es Hypercar (híbrido)? | `class_name` | `bool` |
| `ClassMapper.is_prototype(class_name)` | ¿Es prototipo LMP? | `class_name` | `bool` |
| `ClassMapper.is_gt(class_name)` | ¿Es GT (GT3/GTE)? | `class_name` | `bool` |
| `ClassMapper.get_display_name(class_name)` | Nombre legible por humanos. | `class_name` | `str` |
| `ClassMapper.get_all_canonical()` | Lista de nombres canónicos. | — | `list` |
| `ClassMapper.get_sorted_classes()` | Clases ordenadas por velocidad (misma lista que `get_all_canonical`). | — | `list` |
| `ClassMapper.get_color(class_name)` | Color hex RGB de la clase. | `class_name` | `str` |

## Funciones esenciales (explicación detallada)

### `ClassMapper.normalize(raw_class)`
- **Qué hace**: convierte el texto bruto del juego a un nombre canónico.
- **Algoritmo/pasos**:
  1. Si `raw_class` es vacío → "Unknown".
  2. Búsqueda directa en `_CLASS_ALIASES` (case-sensitive).
  3. Búsqueda en minúsculas (después de `strip().lower()`).
  4. Subcadena: si un alias está **contenido** en el texto o el texto en el
     alias → se devuelve su canónico (primera coincidencia por orden del dict).
  5. Si nada → "Unknown".
- **Por qué es imprescindible**: LMU entrega la clase con formatos inconsistentes
  ("lmp2_elms", "LMP2 ELMS", "oreca07", "gt3 evo ii", "LMUHYPERCAR"...); todo el
  ordenado y coloreado depende de este mapeo.
- **Efectos secundarios**: ninguno.

### `ClassMapper.get_order(...)` / `get_fuel_capacity(...)` / `get_color(...)`
- `get_order`: `CarClassOrder[normalized.upper()].value` si existe el miembro,
  si no `UNKNOWN` (99). Nota: `normalized.upper()` de "PaceCar" → "PACECAR",
  que NO es miembro (el miembro es `PACE_CAR`), por lo que devuelve 99.
- `get_fuel_capacity`: capacidad por clase (Hypercar 105.0, LMP2/LMP2_ELMS
  110.0, LMP3 90.0, GT3 120.0, GTE 105.0, PaceCar 0.0, fallback "Unknown" 120.0).
- `get_color`: `CLASS_COLORS` canónico o "UNKNOWN" (`#888888`).
- `is_prototype`: canónico en (LMP2, LMP2_ELMS, LMP3). `is_gt`: en (GT3, GTE).

## Constantes / config relevante
- Orden de enum `CarClassOrder` (valores arriba; nótese `LMP2_ELMS` y `LMP2`
  NO son alias, ambos valen 2; `UNKNOWN = 99`).
- `CLASS_COLORS`: Hypercar `#1a1a1a`, LMP2/LMP2_ELMS `#00a651`, LMP3 `#ff6600`,
  GT3 `#ffcc00`, GTE `#0066cc`, PaceCar `#ffffff`, UNKNOWN `#888888`.
- `_CLASS_ALIASES`: todas las variantes conocidas (listadas en el código, ~40).
- `_FUEL_CAPACITY`: ver tabla anterior.

## Notas para la reescritura
- Modelo *estático* (classmethods): en otro lenguaje puede ser un objeto
  singleton o tabla de datos + funciones puras.
- El matching de subcadena del paso 4 es frágil y dependiente del orden del
  dict (primer match). En un port, priorizar la tabla directa y las variantes
  normalizadas exactas; el "contains" puede dar falsos positivos.
- Los colores (hex) y capacidades son datos de dominio que conviene externalizar
  (JSON/config) si otro sistema los comparte.

## Advertencias / puntos de riesgo
- "PaceCar" normalizado → `PACECAR` no está en `CarClassOrder` → orden 99
  (aunque `CarClass.PACE_CAR` sí existe en `race_car.py`). Inconsistencia entre
  ambos módulos.
- `normalize` con alias anidados (`gt3 evo ii` contiene `gt3`) funciona por
  coincidencia de subcadena, pero `gt` coincide con `gt3`/`gte`/`gt evo` según
  el orden del dict (los últimos).
- El valor "Unknown" (mayúscula en `normalize`) vs `UNKNOWN` (constante de color)
  no son la misma clave en el dict de capacidades/costos.

→ Volver al [índice](README.md)