# Datos de clasificación (`models/scoring_data.py`)

## Propósito
Define dos dataclasses mínimas para representar la clasificación de la sesión:
`ScoringData` (cronómetro de sesión + lista de vehículos) y `VehicleInfo`
(datos individuales de un vehículo en la parrilla).

## Rol en el sistema
- Es un modelo de datos plano (resumen de clasificación) que usan servicios
  que necesitan solo unos pocos campos por coche (id, nombre, posición,
  vueltas y mejor tiempo).
- Se ejecuta bajo demanda; sin hilos.
- Dependencias: solo stdlib (`dataclasses`, `typing`). La anotación
  `List['VehicleInfo']` usa el tipo declarado con forward reference.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `ScoringData` | `session_time` (`float`) + `vehicles` (`List[VehicleInfo]`), lista vacía por defecto con `field(default_factory=list)`. |
| `VehicleInfo` | `id` (`int`), `driver_name` (`str`), `place` (`int`), `total_laps` (`int`), `best_lap_time` (`float`). |

## Inventario completo de funciones
No hay funciones ni methods propios (solo constructor de dataclass; `VehicleInfo`
es referenciado por `ScoringData` como forward reference).

## Funciones esenciales (explicación detallada)
- **`ScoringData`**: contenedor de lista. El `field(default_factory=list)`
  evita compartir la misma lista mutable entre instancias.
- **`VehicleInfo`**: registro plano; todos los campos con default 0/"".
- No existe lógica de conversión en el módulo: quien construya estos objetos
  debe mapear desde `VehicleScoringData`/scoring de shared memory o de la API
  externamente.

## Constantes / config relevante
- Ninguna.

## Notas para la reescritura
- El módulo es *trivially pequeño*: en otros lenguajes equivale a dos records
  o structs de solo datos.
- La forward reference (`List['VehicleInfo']`) está resuelta gracias a que
  `VehicleInfo` se define después; al portar basta con declarar el tipo antes.
- `session_time` y `best_lap_time` son `float` (segundos), sin formato.

## Advertencias / puntos de riesgo
- `ScoringData.vehicles` usa `field(default_factory=list)` (no `= []`): crucial
  en Python para evitar listas mutables compartidas; no perderlo en el port.
- No hay validación ni normalización: campos nulos/negativos se aceptan.

→ Volver al [índice](README.md)