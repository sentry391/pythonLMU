# Información de sesión (`models/session_info.py`)

## Propósito
Define `SessionInfo`, una dataclass con la información global de la sesión de
carrera: tiempos (actual/fin/restante), fase del juego, temperaturas, lluvia,
flags de sector, datos de la pista y del servidor, y propiedades calculadas de
tiempo restante, clima y estado de pista.

## Rol en el sistema
- Lo producen los servicios de datos de sesión (combinando la API REST de LMU y
  la sección de scoring de memoria compartida) y lo consume la UI de estado
  (timer, clima, banderas) y el autopilot.
- Se ejecuta bajo demanda; sin hilos.
- Dependencias: solo stdlib (`dataclasses`, `typing`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `SessionInfo` | Dataclass única con todos los campos de sesión + properties calculadas. |

## Inventario completo de funciones

| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `__post_init__()` | Inicializa `sector_flags`/`race_completion`/`wind_speed` a listas/dicts vacíos si son None. | — | — |
| `is_racing` (property) | `game_phase == 5`. | — | `bool` |
| `is_countdown` (property) | `game_phase in (1, 2, 3, 4)`. | — | `bool` |
| `remaining_time` (property) | `max(0, time_remaining_in_game_phase)`. | — | `float` |
| `remaining_time_formatted` (property) | "FINISH" si ≤ 0; `Hh Mm` si hay horas; si no `Mm Ss`. | — | `str` |
| `weather_status` (property) | "Heavy Rain"/"Rain"/"Light Rain"/"Dry" según `raining`. | — | `str` |
| `track_condition` (property) | "Hot"/"Optimal"/"Cool"/"Cold" según `track_temp`. | — | `str` |
| `race_completion_percent` (property) | `race_completion['timeCompletion'] * 100`. | — | `float` |
| `wind_speed_kmh` (property) | `wind_speed['velocity'] * 3.6`. | — | `float` |

## Funciones esenciales (explicación detallada)

### `remaining_time_formatted`
- **Qué hace**: formatea el tiempo restante para la UI.
- **Algoritmo/pasos**: si `remaining_time <= 0` → "FINISH"; horas = `t // 3600`,
  minutos = `(t % 3600) // 60`, segundos = `t % 60`; si horas > 0 → `"{h}h {m}m"`,
  si no `"{m}m {s}s"`.
- **Por qué es imprescindible**: es el cronómetro de la emisión.

### `weather_status` / `track_condition`
- `weather_status`: `raining > 0.5` → "Heavy Rain"; `> 0.2` → "Rain"; `> 0` →
  "Light Rain"; si no "Dry".
- `track_condition`: `track_temp > 40` → "Hot"; `> 25` → "Optimal"; `> 15` →
  "Cool"; si no "Cold".
- Deterministas (sin estado), base del HUD de condiciones.

### `race_completion_percent` / `wind_speed_kmh`
- Leen claves concretas de los dicts (`'timeCompletion'`, `'velocity'`) tratados
  como *mapas*; si faltan, devuelven 0.0 (usando `.get`).

## Constantes / config relevante
- Fases: `is_racing` con `game_phase == 5`; `is_countdown` con `1..4`.
- Umbrales de lluvia: 0.5 / 0.2 / 0. Temperatura: 40 / 25 / 15 °C.

## Notas para la reescritura
- Solo stdlib. Los campos `race_completion` y `wind_speed` son dicts con claves
  con nombre de convención de la API REST LMU (`timeCompletion`, `velocity`);
  conservar esos nombres en el mapeo.
- `raining` en shared memory se escribe como `double`; los umbrales comparan con
  flotantes — no hay conversión a int.
- Separar la lógica de "estado" (`is_racing`, `is_countdown`) de la de
  "presentación" (`*_formatted`, `weather_status`) al portar.

## Advertencias / puntos de riesgo
- `game_phase` es el valor *sin mapear* de la API (no confundir con la fase de
  carrera del motor de incidentes `RacePhase`).
- `race_completion_percent` y `wind_speed_kmh` dependen de que el consumidor
  rellene los dicts con las claves exactas; si no, devuelven 0.

→ Volver al [índice](README.md)