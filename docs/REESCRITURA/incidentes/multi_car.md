# MultiCarDetector (`incidents/multi_car.py`)

## Propósito
Agrupa incidentes ocurridos casi al mismo tiempo y en lugares cercanos en un único
incidente multi-coche. Exige proximidad **temporal y espacial** a la vez para no
fusionar accidentes sin relación en sectores distintos. Es un *port* de
`broadcast/MultiCarDetector.h/cpp`.

## Rol en el sistema
- Lo consume `IncidentDetector.analyze()` después del `classifier.process()` y
  antes de asignar prioridades/IDs.
- Consume la lista de incidentes ya clasificados y `config` para los umbrales.
- Se ejecuta bajo demanda, una vez por frame.
- Depende de: `config`, `models`.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `MultiCarDetector` | Agrupa incidentes próximos en tiempo y espacio. |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `MultiCarDetector.group(incidents)` | Agrupación por clústeres temporales y espaciales. | `incidents: List[Incident]` | `List[Incident]` |

## Funciones esenciales (explicación detallada)

### `MultiCarDetector.group(incidents)`
- **Qué hace**: devuelve la lista de incidentes con los que comparten evento
  fundidos en uno solo.
- **Algoritmo/pasos**:
  1. Si `incidents` está vacío devuelve `[]`.
  2. Ordena por `game_time`. Crea `used = [False] * n`.
  3. Para cada `i` no usado crea un `cluster = [incidents[i]]` y lo marca usado.
  4. Para cada `j > i` no usado comprueba con `a = incidents[i]`, `b = incidents[j]`:
     - `same_time = abs(a.game_time - b.game_time) < GROUPING_TIME_WINDOW (0.5)`.
     - `near = length(a.world_pos - b.world_pos) < GROUPING_DISTANCE_METERS (30)`.
     - Solo si ambas se añade `b` al clúster y se marca usado.
  5. Si `len(cluster) >= MULTICAR_MIN_CARS (2)`:
     - Copia el incidente primario (`cluster[0]`) a una copia nueva
       (`kept`, copia superficial de campos + listas copiadas con `list(...)`)
       para no mutar los objetos fuente.
     - Si algún miembro del clúster es `ACCIDENT`, `kept.type = ACCIDENT`; si la
       descripción no contiene `"Accident:"`, la antepone `"Accident: "`; rompe.
     - `kept.involved_drivers` = ids de los demás coches del clúster (distintos
       del primario).
     - Descripción final: `f"{kept.description} ({len(cluster)} cars involved)"`.
     - Magnitud: el máximo entre los miembros; si el que gana tiene
       `world_pos` con longitud, actualiza `kept.world_pos`.
     - `game_time`: el mínimo del clúster.
     - Añade `kept` a `result`.
  6. Si el clúster es de 1 coche: añade los miembros tal cual (sin fusión).
  7. Devuelve `result`.
- **Por qué es imprescindible**: sin agrupar, un accidente T1 con 3 coches
  produciría 3 alertas/replays separados y ninguno reflejaría el contexto global.
- **Efectos secundarios**: muta la descripción/tipo/magnitud/tiempo del incidente
  copiado (no el original).

## Constantes / config relevante
- `GROUPING_TIME_WINDOW = 0.5` (segundos).
- `GROUPING_DISTANCE_METERS = 30.0` (metros); hay alias sin uso
  `GROUPING_TIME = 0.5` y `GROUPING_DISTANCE = 30.0`.
- `MULTICAR_MIN_CARS = 2`.

## Notas para la reescritura
- Solo stdlib (`typing`, `List`) y paquete `incidents`.
- Algoritmo O(n²) con `used[]`; para grids grandes considerar `bounding boxes`
  por tiempo+distancia.
- `length` es la norma euclídea de `models.Vector3` (`math.sqrt(x²+y²+z²)`).

## Advertencias / puntos de riesgo
- La agrupación usa solo el incidente raíz `incidents[i]` como referencia espacial
  (`a.world_pos`) para todos los `j`: dos miembros del clúster que estuvieran lejos
  entre sí pero cerca del raíz seguirían agrupándose.
- `world_pos` por defecto es `(0,0,0)`; `length(0,0,0) == 0 < 30` de modo que dos
  incidentes con posición no rellenada en el mismo frame pueden agruparse en falso.
- La descripción "Accident:" solo se antepone una vez (flag por contenido de string).

→ Volver al [índice](README.md)