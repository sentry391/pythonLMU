# Cliente REST de LMU (`services/lmu_client.py`)

## Propósito
Cliente HTTP para la API REST de broadcast de Le Mans Ultimate. Emula la API
`LMUBroadcasting` de C# y expone endpoints de sesión, clasificación, cámara,
replay y control de overlays. Todas las URLs se construyen sobre una base
`http://localhost:6397`.

## Rol en el sistema
- Lo consumen: `RaceDataService` (encuesta `get_standings()` y `get_session_info()`
  a 2 Hz), `OverlayServerService`, `IncidentReplayController`, los autopilotos y
  la UI para cambiar cámara/enfoque/overlays.
- Se ejecuta bajo demanda (llamadas síncronas bloqueantes) dentro del hilo del
  consumidor; no tiene hilo propio.
- Depende de: `requests` (sesión reutilizada `requests.Session()`), modelos
  `SessionInfo`, `DriverStanding`, `CarVelocity`, `CarPosition`, `AttackMode`,
  y `ClassMapper` para normalizar clases.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `LmuClient` | Envuelve toda la API REST de LMU; mantiene la sesión HTTP y el último slot enfocado. |

## Inventario completo de funciones — conexión y sesión
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `LmuClient.__init__(base_url="http://localhost:6397")` | Configura `base_url` (sin barra final), crea `requests.Session()` con header `Accept: application/json`, `_timeout = 5`, `_last_focused_slot_id` en `None`. | `base_url` (str) | — |
| `LmuClient.connect()` | "Inicializa" la sesión (solo loguea). | — | `None` |
| `LmuClient.disconnect()` | Cierra la sesión HTTP y loguea. | — | `None` |
| `LmuClient.__enter__` / `__exit__` | Soporte `with`; `__exit__` llama a `disconnect()`. | estándar | — |
| `LmuClient.last_focused_slot_id` (property) | Último `slot_id` sobre el que se pidió foco. | — | `Optional[int]` |

## Inventario completo de funciones — datos de sesión/carrera
| Función | Propósito | Método + endpoint | Devuelve |
|---|---|---|---|
| `get_session_info()` | Obtiene la info de sesión actual. | `GET {base}/rest/watch/sessioninfo` | `Optional[SessionInfo]` (`None` si error o no 200) |
| `get_standings()` | Obtiene clasificación; además **calcula `position_in_class`** agrupando por clase y ordenando por posición. Filtra entradas con `slot_id <= 0` o sin `driver_name`. | `GET {base}/rest/watch/standings` | `List[DriverStanding]` (vacía si error) |
| `_normalize_class(car_class)` (staticmethod) | Normaliza la clase de coche con `ClassMapper.normalize()`. | — (uso interno) | `str` |
| `get_current_focused()` | Slot enfocado actualmente. | `GET {base}/rest/watch/focus` | `Optional[int]` (del cuerpo de texto si es dígito) |
| `get_focused_car_id()` | Ídem; devuelve `0` si no hay un dígito. | `GET {base}/rest/watch/focus` | `int` |
| `is_in_watch_mode()` | `true` si el estado del juego es `"watch"` o `"replay"`. | `GET {base}/rest/sessions/GetGameState` | `bool` |

## Inventario completo de funciones — enfoque y cámara
| Función | Propósito | Método + endpoint | Devuelve |
|---|---|---|---|
| `focus_driver(slot_id)` | Cambia el foco a un piloto (y guarda `_last_focused_slot_id`). | `PUT {base}/rest/watch/focus/{slot_id}` | `bool` (200/204) |
| `change_camera(camera_type, slot_id=1, cycle=False)` | Cambia cámara; si `camera_type` es `str`, lo mapea vía `CAMERA_MAPPING` (default `1`). | `PUT {base}/rest/watch/focus/{camera}/{slot_id}/{cycle}` | `bool` |

## Inventario completo de funciones — replay vía REST
| Función | Propósito | Método + endpoint | Devuelve |
|---|---|---|---|
| `toggle_replay_active()` | Activa/desactiva modo replay. | `POST {base}/rest/replay/toggleactive` | `bool` |
| `is_replay_active()` | Comprueba si el replay está activo (cuerpo de texto `"true"` / `"false"`). | `GET {base}/rest/replay/isActive` | `bool` |
| `set_replay_time(seconds)` | Salta a un instante del replay (tiempo en segundos). | `PUT {base}/rest/watch/replaytime/{seconds}` | `bool` |

## Inventario completo de funciones — control de overlays (broadcast)
| Función | Propósito | Método + endpoint | Devuelve |
|---|---|---|---|
| `overlay_control_url` (property) | URL del panel de control de overlays. | `{base}/overlays/controlpanel.html` | `str` |
| `overlay_display_url` (property) | URL de la pantalla de overlays. | `{base}/overlays/overlays.html` | `str` |
| `toggle_overlay(overlay_name, visible=True)` | Muestra/oculta un overlay por nombre (`PUT` si visible, `DELETE` si no). | `PUT/DELETE {base}/rest/broadcast/toggleOverlay/{name}` | `bool` |
| `set_overlay_visibility(overlay_name, visible)` | Alias de `toggle_overlay`. | Ídem | `bool` |
| `toggle_session_overlay(visible=True)` | Overlay `sessionInfo`. | Ídem | `bool` |
| `toggle_standings_tower(visible=True)` | Overlay `standingsTower`. | Ídem | `bool` |
| `toggle_driver_info(visible=True)` | Overlay `driverInfo` (Detail Panel). | Ídem | `bool` |
| `toggle_onboard_box(visible=True)` | Overlay `onboardDriverBox`. | Ídem | `bool` |
| `toggle_onboard_hud(visible=True)` | Overlay `onboardHud`. | Ídem | `bool` |
| `toggle_battle_box(visible=True)` | Overlay `battleBox` (1v1). | Ídem | `bool` |
| `toggle_starting_order(visible=True)` | Overlay `startingOrder`. | Ídem | `bool` |
| `toggle_session_results(visible=True)` | Overlay `sessionResults`. | Ídem | `bool` |
| `toggle_midrace_results(visible=True)` | Overlay `midraceResults`. | Ídem | `bool` |
| `toggle_code_80(enabled=True)` | FCY (Code 80). | `PUT/DELETE {base}/rest/broadcast/toggleCode80` | `bool` |
| `toggle_safety_car(enabled=True)` | Safety Car. | `PUT/DELETE {base}/rest/broadcast/toggleSafetyCar` | `bool` |
| `refresh_overlays_page()` | Refresca la página de overlays. | `PUT {base}/rest/broadcast/refreshOverlaysPage` | `bool` |
| `hide_ingame_panels(hide=True)` | Muestra/oculta paneles in-game. | `PUT/DELETE {base}/rest/broadcast/hideIngamePanels` | `bool` |
| `set_car_class_filter(car_class, visible=True)` | Filtro de clase en overlays (cuerpo JSON `{"carClass":..., "visible":...}`). | `PUT {base}/rest/broadcast/setCarClassFilter` (json body) | `bool` |
| `set_starting_order()` | Fija la parrilla actual como orden de salida. | `PUT {base}/rest/broadcast/setStartingOrder` | `bool` |
| `get_broadcast_settings()` | Ajustes de broadcast actuales. | `GET {base}/rest/broadcast/getSettings` | `Dict[str, Any]` (vacío si error) |

## Funciones esenciales (explicación detallada)

### `get_session_info()`
- **Qué hace**: descarga la sesión y la convierte en `SessionInfo`.
- **Algoritmo/pasos**:
  1. `GET {base}/rest/watch/sessioninfo` con timeout 5 s.
  2. Si `status_code != 200` devuelve `None`.
  3. Construye `SessionInfo(...)` con TODOS los campos mapeados uno a uno desde el
     JSON, casi todos con `data.get("campo", valorPorDefecto)` (defaults: `""` para
     strings, `0` para números, `False`/`{}` donde toca). Campos destacados:
     `session`, `currentEventTime`, `endEventTime`, `gamePhase`, `ambientTemp`,
     `trackTemp`, `raining`, `numberOfVehicles`, `trackName`, `gameMode`,
     `yellowFlagState`, `numberOfPlayers`, `maxPlayers`, `lapDistance`,
     `averagePathWetness`, `maxPathWetness`, `minPathWetness`, `windSpeed` (dict),
     `inRealtime`, `passwordProtected`, `serverName`, `serverPort`, `playerName`,
     `playerFileName`. Nota: `raining_intensity` se rellena SIEMPRE con
     `data.get("raining", 0)` (mismo valor que `raining`).
  4. Cualquier excepción se captura, se loguea `warning` y devuelve `None`.
- **Por qué es imprescindible**: todos los datos de sesión (tiempo, pista, clima)
  que usan autopilotos, overlays y la UI salen de aquí.
- **Efectos secundarios**: solo loguea warning ante fallos.

### `get_standings()`
- **Qué hace**: descarga la clasificación y construye `DriverStanding` completos.
- **Algoritmo/pasos**:
  1. `GET {base}/rest/watch/standings` con timeout 5 s.
  2. Si `200`, itera sobre cada entrada de la lista JSON.
  3. Parseos anidados opcionales: `carVelocity` → `CarVelocity(x,y,z,velocity)`;
     `carPosition` → `CarPosition(x,y,z)`; `attackMode` → `AttackMode(total_count,
     remaining_count, time_remaining)`.
  4. Normaliza `carClass` con `_normalize_class()`.
  5. Construye `DriverStanding` con decenas de campos (ver lista en el código):
     slot_id (acepta `slotId` o `slotID`), `driverName`, `carClass`, `position`,
     `lapsCompleted`, `lastLapTime`, `bestLapTime`, `lapDistance`, `sector`,
     `pitting`, `penalties`, `vehicleName`, `vehicleFilename`, `steamID`,
     `carNumber`, `hasFocus`, `inControl`, `pitState`, `inGarageStall`,
     `lapsBehindNext`, `lapsBehindLeader`, `timeBehindLeader`, `timeBehindNext`,
     `lapStartET`, `estimatedLapTime`, `pitGroup`, `flag`, `underYellow`,
     `countLapFlag`, `serverScored`, `gamePhase`, `qualification`, `timeIntoLap`,
     `carId`, `headlights`, `drsActive`, `fullTeamName`, híbrido
     (`batteryPercent`, `batteryValue`, `maxBattery`, `electricMotorState`,
     `electricMotorTorque`, `electricMotorRPM`), neumáticos (temp/presión/desgaste
     delante y detrás), sectores (best/last/current S1 y S2), `cuts`,
     `cutsPoints`, `nationality`, pit-stops (`totalPitStops`,
     `lastPitStopTime`, `pitStopTime`, `exitPitLocation`, `stintTimeRemaining`,
     `forcedPitStop`), status del piloto (`driverStatus`, `suspended`,
     `disconnected`), `startPosition`, penalizaciones (`codePenalty`, `warnings`),
     ERS (`boostActive`, `boostAmount`, `hybridSystemState`), neumáticos extra
     (`currentTyreSet`, `actualTyreCompound`), física (`trackEdge`, `pathLateral`,
     aceleración XYZ + `velocity` si existe `carAcceleration`, `pitLapDistance`,
     `veFraction`, `upgradePack`), gap de clase (`lapsBehindClassLeader`,
     `timeBehindClassLeader`), `finishStatus`, `focus`, `player`.
  6. `speed` se calcula como `carVelocity.velocity * 3.6` (m/s → km/h); 0 si no hay
     `carVelocity`.
  7. Filtra entradas con `standing.slot_id > 0 and standing.driver_name`.
  8. **Cálculo de `position_in_class`**: agrupa por `car_class`, ordena cada grupo
     por `position` ascendente y asigna `1..N`.
  9. Excepción → warning y devuelve lista vacía.
- **Por qué es imprescindible**: es la única fuente de los `DriverStanding` de los
  que se derivan los `RaceCar` (vía `to_race_car()` en `RaceDataService`).
- **Efectos secundarios**: solo lectura de red + cálculo en memoria.

### `focus_driver(slot_id)` y `change_camera(...)`
- **Qué hace**: controlan cámara/enfoque.
- **Algoritmo/pasos**:
  - `focus_driver`: `PUT /rest/watch/focus/{slot_id}`; si 200/204 guarda
    `_last_focused_slot_id` y loguea info.
  - `change_camera`: si recibe `str` lo traduce con `CAMERA_MAPPING.upper()`;
    construye `PUT {base}/rest/watch/focus/{camera}/{slot_id}/{cycle}` con
    `cycle` en `"true"/"false"`.
- **Por qué es imprescindible**: los autopilotos y el incident replay dependen de
  estos dos métodos para dirigir la cámara.
- **Efectos secundarios**: actualizan `_last_focused_slot_id` (solo `focus_driver`).

### Métodos de replay vía REST
- `is_replay_active()` compara el cuerpo de texto plano (`resp.text.lower() == "true"`),
  no JSON. `toggle_replay_active()` es un `POST` sin cuerpo. `set_replay_time()`
  interpola `{seconds}` en la URL (nótese: el valor puede ir con decimales).

### `toggle_overlay()` (familia)
- **Qué hace**: patrón común de control de overlays con semántica RESTful:
  `visible=True` → `PUT`; `visible=False` → `DELETE`. `toggle_code_80` y
  `toggle_safety_car` y `hide_ingame_panels` siguen el mismo patrón pero con
  endpoints propios. Todas devuelven `bool` según 200/204.

### `get_broadcast_settings()`
- **Qué hace**: `GET /rest/broadcast/getSettings`; en 200 devuelve el JSON crudo
  (`resp.json()`), en caso contrario `{}`.

## Constantes / config relevante
- `CAMERA_MAPPING` (dict): nombres de cámara (español/inglés) → ID numérico:
  `PILOTO/COCKPIT→1`, `PARACHOQUES→2`, `PERSECUCION/SWINGMAN→3`,
  `CIRCUITO/TRACKING→4`, `LIBRE/HELICOPTERO/PITSTOP/PITLANE→5`, `NARIZ/NOSECAM→6`,
  `TRASERA→8`, `SEGURIDAD→4`.
- `_timeout = 5` segundos en toda la sesión.
- Header global `Accept: application/json` en la sesión.
- Base URL por defecto `http://localhost:6397`.

## Notas para la reescritura
- Dependencia única relevante: `requests`. En otros lenguajes equivale a
  `HttpClient` (C#/.NET), `fetch`/`axios` (Node), `http.Client` (Go).
- Uso de `requests.Session()`: reutiliza conexión TCP y cabeceras. Equivalencia
  directa con un `HttpClient` único reutilizado.
- El cuerpo de algunas respuestas es texto plano (focus, isActive, replaytime),
  lo que obliga a intentar parsear dígitos (`isdigit()`) en lugar de asumir JSON.
- Los nombres de overlay en las URL son `camelCase` (ej. `standingsTower`,
  `onboardDriverBox`); etc. deben conservarse tal cual.

## Advertencias / puntos de riesgo
- `raining_intensity` se rellena con `raining` (mismo valor); parece un bug o
  placeholder si la API real envía otro campo.
- El cálculo de `position_in_class` sobrescribe el valor de la API con un cálculo
  propio: en la reescritura hay que decidir si se mantiene.
- `speed` se deriva en el cliente (km/h = m/s × 3.6) y NO es un campo de la API;
  duplicado en `get_standings()` en dos sitios (campo `speed` y `carVelocity`).
- `set_replay_time()` interpola `{seconds}` sin sanitizar (flotante); mantener el
  mismo formato de URL.
- Todos los métodos devuelven valores por defecto silenciosos ante error (lista
  vacía, `{}`, `False`, `None`); los consumidores no distinguen "error" de "vacío".

→ Volver al [índice](README.md)