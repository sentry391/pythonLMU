# Tipo de cámara (`models/camera_type.py`)

## Propósito
Define `CameraType`, una dataclass que representa una cámara de emisión con
nombre, descripción y prioridad, y `Cameras`, una clase contenedora con las
6 cámaras predefinidas del broadcast (circuito, piloto, pit stop, parachoques,
persecución y swingman) y métodos de búsqueda.

## Rol en el sistema
- Lo consumen el autopilot de cámara y la UI de control de cámaras (para
  nombrar y priorizar las vistas).
- Se ejecuta bajo demanda; sin hilos.
- Dependencias: solo stdlib (`dataclasses`, `typing`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `CameraType` | Dataclass de cámara: `name`, `description`, `priority`; con `__str__`/`__eq__` que la hacen comparable con `str` por el nombre. |
| `Cameras` | Contenedor con las cámaras predefinidas (`CIRCUIT`, `ONBOARD`, `PIT_STOP`, `PARACHOQUES`, `PERSECUCION`, `SWINGMAN`), `ALL`, y classmethods de búsqueda. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `CameraType.__str__` | Devuelve `name`. | — | `str` |
| `CameraType.__eq__(other)` | Si `other` es `str`, compara `self.name == other`; si no, `super().__eq__`. | `other` | `bool` |
| `Cameras.get_all_names()` | Lista de nombres de todas las cámaras. | — | `List[str]` |
| `Cameras.from_name(name)` | Busca una cámara por nombre (comparando `name.upper()`); si no existe crea una genérica con `priority=99`. | `name` | `CameraType` |

## Funciones esenciales (explicación detallada)

### Predefinidas (`Cameras`)
- `CIRCUIT = CameraType("CIRCUITO", "Circuit View", 1)`
- `ONBOARD = CameraType("Piloto", "Pilot Camera", 2)`
- `PIT_STOP = CameraType("PITSTOP", "Pit Stop", 3)`
- `PARACHOQUES = CameraType("Parachoques", "Bumper Camera", 4)`
- `PERSECUCION = CameraType("Persecucion", "Chase Camera", 5)`
- `SWINGMAN = CameraType("SWINGMAN", "Swingman Broadcast", 6)`
- `ALL` contiene las 6 en ese orden. Los nombres están en español/mixto como
  los manda LMU a la UI (p. ej. "CIRCUITO", "Piloto").

### `Cameras.from_name(name)`
- Compara `cam.name == name.upper()` contra cada cámara de `ALL`; si ninguna
  coincide devuelve `CameraType(name, name, 99)` (cámara desconocida con
  máxima prioridad numérica = 99, o sea menor prioridad).

## Constantes / config relevante
- Prioridades: 1 a 6 en orden de circuite→swingman; desconocida = 99.
- Nombres exactos: "CIRCUITO", "Piloto", "PITSTOP", "Parachoques",
  "Persecucion", "SWINGMAN".

## Notas para la reescritura
- `__eq__` con `str` es inusual: permite comparar `camera == "Piloto"`. Al
  portar, decidir si mantener esa semántica o usar métodos explícitos.
- `from_name` usa `name.upper()` pero NO normaliza los nombres españoles con
  acentos/mayúsculas de las predefinidas (p. ej. "parachoques".upper() ==
  "PARACHOQUES" pero el nombre predefinido es "Parachoques"); la comparación
  solo coincide si el nombre ya viene en MAYÚSCULAS como "PARACHOQUES".
- Los nombres se pueden externalizar si otro sistema (UI web) los comparte.

## Advertencias / puntos de riesgo
- `from_name` no encontrará cámaras cuyo `name` tenga mezcla de mayúsculas
  (p. ej. "Piloto", "Parachoques", "Persecucion") salvo que se pase ya en
  mayúsculas o se normalice igual.
- `priority=99` como convención de "sin prioridad" — valor mágico.

→ Volver al [índice](README.md)