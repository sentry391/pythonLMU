# Lector de memoria compartida LMU (`sharedmemory/lmu_shared_memory_reader.py`)

## Propósito
Lee en tiempo real los datos de telemetría y clasificación (*scoring*) que el
juego Le Mans Ultimate escribe en un bloque de memoria compartida de Windows,
usando el layout oficial del LMU Plugin SDK. Expone una API de "snapshot"
consistente (copia local de todo el bloque) y, además, construye un
`incidents.models.GameState` con `DriverInfo` completos para el motor de
incidentes.

## Rol en el sistema
- Lo consumen los servicios de telemetría, el `HybridDataService` y el motor de
  incidentes (vía `get_game_state()` / `check_impacts()`).
- Se ejecuta bajo demanda (polling): cada llamada a `get_all_vehicle_telemetry()`,
  `get_all_vehicle_scoring()` o `get_game_state()` hace un *snapshot* sincronizado
  con el evento del juego; no tiene hilo propio.
- Dependencias: `ctypes` + Win32 API (`kernel32`), `sharedmemory.lmu_sdk`
  (estructuras ctypes), `incidents.models` (`GameState`, `DriverInfo`,
  `Category`, `DriverStatus`, `RacePhase`, `SurfaceType`, `Vector3`).

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `SharedMemoryLock` | Espejo Python del `SharedMemoryLock` C++ del SDK: spinlock + evento con Interlocked* para serializar escritores/lectores. |
| `VehicleTelemetryData` | Dataclass con la telemetría parseada de un vehículo (un `TelemInfoV01`). |
| `VehicleScoringData` | Dataclass con el scoring parseado de un vehículo (un `VehicleScoringInfoV01`). |
| `ScoringInfo` | Dataclass con la info de sesión (un `ScoringInfoV01`). |
| `LMUSharedMemoryReader` | Clase principal: conecta, copia el bloque y parsea todas las secciones. |
| `MockSharedMemoryReader` | Subclase para pruebas: simula datos sin juego abierto. |

## Inventario completo de funciones

### Funciones de módulo y helpers de bajo nivel
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `_configure_kernel32()` | Declara `restype`/`argtypes` de las funciones de `kernel32` que se usan (evita truncado de HANDLEs de 64 bits). | — | `ctypes.WinDLL` configurado |
| `_install_interlocked()` | Inyecta en memoria ejecutable (VirtualAlloc) los stubs x64 de `InterlockedCompareExchange/Increment/Decrement/Exchange`, que en x64 no se exportan por `kernel32` (son intrinsics del compilador). | — | `dict` con las direcciones de memoria de los 4 stubs |
| `interlocked_compare_exchange(address, exchange, comparand)` | Llama al stub x64 `lock cmpxchg [rcx], edx`. | `address`, `exchange`, `comparand` (int) | `int` (valor anterior) |
| `interlocked_increment(address)` | Llama al stub x64 `lock xadd [rcx], eax; inc eax`. | `address` | `int` (nuevo valor) |
| `interlocked_decrement(address)` | Llama al stub x64 `lock xadd [rcx], eax; dec eax`. | `address` | `int` (nuevo valor) |
| `interlocked_exchange(address, value)` | Llama al stub x64 `xchg [rcx], edx`. | `address`, `value` | `int` (valor anterior) |

### `SharedMemoryLock`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `init()` | Crea/abre el mapping `LMU_SharedMemoryLockData` y el evento `LMU_SharedMemoryLockEvent`. | — | `bool` |
| `_reset()` | Pone `waiters=0` y `busy=0` en el LockData (solo si el mapping se creó nuevo, no ya existente). | — | — |
| `_interlocked_*()` | Delegados a las funciones de módulo (los usa el lock). | | |
| `lock(timeout_ms=INFINITE)` | Spinea `MAX_SPINS` (4000) veces con compare-exchange sobre `busy`; si falla, incrementa `waiters` y bloquea en `WaitForSingleObject`. | `timeout_ms` | `bool` |
| `unlock()` | `interlocked_exchange(busy, 0)` y, si hay `waiters > 0`, `SetEvent`. | — | — |
| `close()` | Cierra evento, desmapea y cierra mapping. | — | — |

### `LMUSharedMemoryReader`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `is_connected` (property) | Estado de conexión. | — | `bool` |
| `connect()` | `OpenFileMappingW` + `MapViewOfFile` + `OpenEventW` sobre `LMU_Data`. Idempotente. | — | `bool` |
| `disconnect()` | Desmapea vista, cierra handles y limpia caches. | — | — |
| `copy_shared_memory_obj(timeout_ms=0)` | Espera el evento (opcional) y copia sección a sección al snapshot local bajo el lock. | `timeout_ms` | `bool` |
| `_copy_from_mapped()` | `memcpy` por secciones del mapping al snapshot local (equivale a `CopySharedMemoryObj` C++). | — | — |
| `_sync()` | Snapshot no bloqueante: `copy_shared_memory_obj(0)`. | — | `bool` |
| `get_all_vehicle_telemetry()` | Snapshot y parseo de toda la sección de telemetría. | — | `Dict[int, VehicleTelemetryData]` |
| `get_all_vehicle_scoring()` | Snapshot y parseo de toda la sección de scoring. | — | `Dict[int, VehicleScoringData]` |
| `get_scoring_info()` | Devuelve el último `ScoringInfo` cachead. | — | `Optional[ScoringInfo]` |
| `get_graphics_data()` | Datos de gráficos (compatibilidad, casi vacío). | — | `Optional[Dict]` |
| `get_realtime_data()` | Datos en tiempo real del coche del jugador (compatibilidad). | — | `Optional[Dict]` |
| `_read_memory(offset, size)` | Lee un chunk de la copia local. | `offset`, `size` | `Optional[bytes]` |
| `_read_struct(offset, struct_type)` | Parsea una estructura ctypes desde un offset. | `offset`, `struct_type` | `Optional[Any]` |
| `_validate_telemetry_data(data)` | Rangos de cordura (velocidad, RPM, combustible, marcha). | `data` | `bool` |
| `_validate_scoring_data(data)` | Rangos de cordura (posición, vueltas, tiempos, pits). | `data` | `bool` |
| `_read_telemetry_section(offset)` | Lee cabecera de telemetría + N vehículos. | `offset` | `Dict[int, VehicleTelemetryData]` |
| `_read_single_telemetry(offset)` | Parsea un `TelemInfoV01` a `VehicleTelemetryData`. | `offset` | `Optional[VehicleTelemetryData]` |
| `_read_scoring_section(offset)` | Lee `ScoringInfoV01` + N `VehicleScoringInfoV01`. | `offset` | `tuple` `(Dict, ScoringInfo)` |
| `_read_single_vehicle_scoring(offset)` | Parsea un `VehicleScoringInfoV01` a `VehicleScoringData`. | `offset` | `Optional[VehicleScoringData]` |
| `get_game_state()` | Lee ambas secciones y construye un `GameState`. | — | `Optional[GameState]` |
| `build_game_state(scoring, scoring_info, telemetry)` | Monta el `GameState` con `DriverInfo` por slot. | 3 dicts/infos | `GameState` |
| `_driver_from_scoring(sc, tv)` | Convierte un par scoring+telemetría en `DriverInfo`. | `sc`, `tv` | `Optional[DriverInfo]` |
| `_weather_name(info)` | Nombre de clima a partir de `raining` y `dark_cloud`. | `info` | `str` |
| `_race_phase(info)` | Fase de carrera (`RacePhase`) a partir de `game_phase`/tiempos. | `info` | `RacePhase` |
| `_status(sc)` | Estado del piloto (`DriverStatus`) con lógica de pit. | `sc` | `DriverStatus` |
| `_category(car_class, class_index)` | Categoría (`Category`) por índice de clase o nombre. | `car_class`, `class_index` | `Category` |
| `_class_position(d, drivers)` | Posición dentro de su clase. | `d`, `drivers` | `int` |
| `check_impacts(race_event_time=0.0)` | Detecta impactos (legacy, para el servicio de telemetría). | `race_event_time` | `List[Dict]` |

### `MockSharedMemoryReader`
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `connect()` | Simula conexión correcta. | — | `bool` (siempre `True`) |
| `get_realtime_data()` | Datos sintéticos fijos de un coche (slot 1). | — | `Dict` |
| `get_game_state()` | `GameState` sintético con 2 coches Hypercar. | — | `GameState` |
| `check_impacts(race_event_time=0.0)` | Genera un impacto sintético cada 8 s. | `race_event_time` | `List[Dict]` |

## Funciones esenciales (explicación detallada)

### `connect()` / `disconnect()`
- **Qué hace**: abre los objetos de memoria compartida de Windows y los mapea.
- **Algoritmo/pasos**:
  1. `SharedMemoryLock.init()` (best-effort; si falla solo se avisa por log).
  2. `OpenFileMappingW(FILE_MAP_READ, False, "LMU_Data")` — nombre exacto del
     mapping creado por el juego.
  3. `MapViewOfFile(handle, FILE_MAP_READ, 0, 0, 0)` (todo el bloque).
  4. `OpenEventW(SYNCHRONIZE, False, "LMU_Data_Event")`.
  5. Marca `_connected = True`.
- **Por qué es imprescindible**: sin el mapping no hay datos.
- **Efectos secundarios**: `disconnect()` desmapea y limpia todas las caches
  (`_last_telemetry`, `_last_scoring`, `_slot_identity`, `_player_slot_id`).

### `copy_shared_memory_obj(timeout_ms=0)` y `_copy_from_mapped()`
- **Qué hace**: replica el `CopySharedMemoryObj` C++ del SDK: copia solo las
  secciones cuyo *event flag* está activo, bajo el spinlock compartido.
- **Algoritmo/pasos**:
  1. `WaitForSingleObject(LMU_Data_Event, timeout_ms)` — por defecto 0 (poll no
     bloqueante); un resultado `WAIT_FAILED` aborta.
  2. `_sm_lock.lock(1000)` — timeout acotado de 1 s para no quedarse colgado si
     LMU se bloquea teniendo el lock.
  3. `_copy_from_mapped()`:
     - `generic`: siempre se copia (`memmove` de `sizeof(generic)` = 332 B).
     - `scoring`: solo si `generic.events[SME_UPDATE_SCORING]` está activo. Copia
       `ScoringInfoV01` (548 B) + `mNumVehicles * sizeof(VehicleScoringInfoV01)`
       vehículos (validando `0 <= num <= MAX_VEHICLES`) + `scoringStream`
       (máx. `SCORING_STREAM_SIZE` = 65536 B). Después re-apunta
       `mResultsStream` y `mVehicle` a direcciones de la copia local
       (nunca se desreferencian).
     - `telemetry`: solo si `generic.events[SME_UPDATE_TELEMETRY]` está activo.
       Copia todo `SharedMemoryTelemetryData`.
     - `paths`: solo si hay eventos `SME_ENTER`, `SME_EXIT` o `SME_SET_ENVIRONMENT`.
  4. Pone `_has_copied = True`.
- **Por qué es imprescindible**: garantiza que todas las lecturas posteriores
  sean de un snapshot coherente (la "copiedMem" C++), no del bloque vivo.
- **Efectos secundarios**: adquiere/libera el lock compartido con el juego
  (`LMU_SharedMemoryLockData`); escribe sobre `self._data`.

### `_read_telemetry_section(offset)` + `_read_single_telemetry(offset)`
- **Qué hace**: parsea la sección de telemetría a `VehicleTelemetryData`.
- **Algoritmo/pasos**:
  1. Lee la cabecera (`TELEMETRY_HEADER_SIZE` = offset de `telemInfo` = 4 B):
     byte 0 = `activeVehicles`, byte 1 = `playerVehicleIdx` (→ `_player_slot_id`).
  2. Si `activeVehicles == 0` o `> MAX_VEHICLES` (104), descarta la sección.
  3. Para cada vehículo: `_read_struct(offset + 4 + i*1888, TelemInfoV01)`.
  4. En `_read_single_telemetry`: calcula `speed = sqrt(vx²+vy²+vz²) * 3.6`
     (norma de `mLocalVel` en km/h); copia posición, aceleraciones locales,
     `mGear`, `mEngineRPM`, throttles/brakes sin filtrar, `mFuel`,
     `mFuelCapacity`, `mLastImpactET/Magnitude`, `mBatteryChargeFraction`,
     `mDeltaBest`, `mVehicleClass`, nombres (`mVehicleName`, `mTrackName`,
     compuestos de neumáticos) truncados en el byte nulo.
  5. Ruedas (índices 0=FL, 1=FR, 2=RL, 3=RR): superficie, flat, detached,
     rotación, presión de freno, velocidad de parche longitudinal y radio
     estático (`mStaticUndeflectedRadius / 100.0` cm→m).
  6. Daños: `dent_severity = list(mDentSeverity)` (8 bytes), `mDetached`,
     `mSpeedLimiterActive`.
  7. Valida con `_validate_telemetry_data` (slot 0..104, velocidad ≤ 450 km/h,
     RPM ≤ 25000, combustible ≤ 200 L, marcha -2..16).
- **Por qué es imprescindible**: es la única fuente de telemetría de alta
  frecuencia del juego.

### `_read_scoring_section(offset)` + `_read_single_vehicle_scoring(offset)`
- **Qué hace**: parsea la sección de scoring a `Dict[int, VehicleScoringData]`
  y `ScoringInfo`.
- **Algoritmo/pasos**:
  1. `_read_struct(offset, ScoringInfoV01)` (548 B) y mapea sus campos:
     `mTrackName`, `mSession`, `mCurrentET`, `mEndET`, `mMaxLaps`, `mLapDist`,
     `mNumVehicles`, `mGamePhase`, `mYellowFlagState`, `mSectorFlag` (lista de 3),
     `mStartLight`, `mNumRedLights`, `mInRealtime`, `mPlayerName`, `mAmbientTemp`,
     `mTrackTemp`, `mRaining`, `mDarkCloud`, `mWind` (x/y/z), wetness
     (min/max/avg), `mSessionTimeRemaining`, `mTimeOfDay`, `mTrackGripLevel`,
     `mCloudCoverage`.
  2. Si `mNumVehicles` fuera de rango (0..104), avisa y devuelve lo leído.
  3. Por cada vehículo parsea `VehicleScoringInfoV01` (584 B):
     `mID`, `mDriverName`, `mVehicleName`, `mVehicleClass`, `mTotalLaps`,
     `mSector`, `mFinishStatus`, `mLapDist`, `mPathLateral`, `mTrackEdge`,
     `mBestLapTime`, `mLastLapTime`, `mNumPitstops`, `mNumPenalties`, `mIsPlayer`,
     `mControl`, `mInPits`, `mPlace` (posición), `mTimeBehindNext`,
     `mLapsBehindNext`, `mTimeBehindLeader`, `mLapsBehindLeader`, `mPitState`,
     `mHeadlights` (>0), `mFuelFraction` (`/255.0`), `mDRSState`, `mLapStartET`,
     `mPitGroup`, `mUnderYellow`, `mInGarageStall`, `mFlag == 5` → `is_pace_car`,
     posición, velocidad (norma `mLocalVel` * 3.6) y aceleraciones locales.
- **Por qué es imprescindible**: proporciona la tabla de clasificación y estado
  de sesión que alimenta toda la UI y el autopilot.

### `build_game_state(...)` + `_driver_from_scoring(...)`
- **Qué hace**: traduce los dicts parseados a un `GameState` del motor de
  incidentes con `DriverInfo` enriquecidos.
- **Algoritmo/pasos**:
  1. Rellena `GameState`: `game_time = current_et`, `session_time_remaining`,
     `session_laps`, `game_phase`, `track_name`, `session` (str), temperaturas,
     `is_raining = raining > 0.05`, `is_yellow_flag` (cualquier sector flag == 1
     o `yellow_flag_state >= 1`), `is_full_course_yellow`/`is_safety_car`
     (`game_phase == 6`), `weather = _weather_name()`, `race_phase = _race_phase()`.
  2. Por cada slot de scoring, crea un `DriverInfo` con `_driver_from_scoring`,
     fusionando datos de telemetría si existen para ese slot (combustible,
     compuestos, batería, RPM, marcha, inputs, yaw rate, G's, ruedas, daños).
     Velocidad: usa la de scoring si > 0, si no la de telemetría.
     `is_control_underway = tv.speed > 5.0 and not is_pitting`.
  3. Calcula `position_class` con `_class_position` (ordena por posición dentro
     de cada categoría).
  4. Detecta *resets de slot*: si el nombre del piloto de un slot cambió
     respecto al frame anterior (`_slot_identity`), añade el id a
     `state.slot_resets` (los consumidores deben limpiar su estado por slot).
  5. `state.drivers = drivers`.
- **Por qué es imprescindible**: es la entrada del motor de incidentes; sin él no
  hay detección.
- **Efectos secundarios**: actualiza `_slot_identity` y las caches
  `_last_telemetry/_last_scoring/_last_scoring_info`.

### `_race_phase(info)`, `_status(sc)`, `_category(...)`, `_weather_name(...)`
- `_race_phase`: `game_phase` 0-3 → `COUNTDOWN`; 4 → `START`; 7-8 → `FINISH`;
  si `end_et - current_et < 60` y hay tiempo → `CLOSING_LAPS`; si no `MID_RACE`.
- `_status`: `_FINISH_TO_STATUS` (0/1→RUNNING, 2→DNF, 3→DSQ); si sigue
  corriendo pero está en pits (`in_pits` o `pit_state` en {2,3,4}) → `PIT`.
- `_category`: primero por índice `mVehicleClass` (`_CLASS_TO_CATEGORY`:
  0x00→HYPERCAR, 0x02/0x03→LMP2, 0x04→LMP3, 0x05→LMGTE, 0x06→LMGT3,
  0x08→UNKNOWN/PaceCar); si no, por substring del nombre de clase.
- `_weather_name`: `raining >= 1.0` → "Heavy Rain"; `>= 0.5` → "Rain";
  `> 0.05` → "Light Rain"; si no, por `dark_cloud` (>= 0.6 "Overcast",
  >= 0.3 "Cloudy", si no "Clear").

### `check_impacts(race_event_time=0.0)`
- **Qué hace**: detección de impactos (legacy) sobre `_last_telemetry`.
- **Algoritmo/pasos**:
  1. `g_total = sqrt(gx²+gy²+gz²) / 9.81`.
  2. Cooldown por slot (`_impact_cooldown` = 2 s).
  3. Tres vías, en orden: (a) si `last_impact_magnitude` del SDK crece →
     impacto tipo `lmu_collision` (magnitud `min(mag/100, 1)`); (b) caída de
     velocidad > `_speed_drop_threshold` (60 km/h) con velocidad previa > 50 →
     tipo `speed_drop`; (c) `g_total > _g_force_threshold` (4.5 G) con salto
     `> 1.5 G` → tipo `g_force_impact`.
  4. Cada impacto actualiza `_last_impact_times` y registra log con
     `logger.info`.

## Constantes / config relevante
- Nombres de memoria compartida (SDK LMU): `LMU_Data`, evento `LMU_Data_Event`,
  lock `LMU_SharedMemoryLockData`, evento del lock `LMU_SharedMemoryLockEvent`.
- Flags Win32: `FILE_MAP_ALL_ACCESS = 0x000F001F`, `FILE_MAP_READ = 0x6`,
  `SYNCHRONIZE = 0x00100000`, `PAGE_READWRITE = 0x04`, `WAIT_OBJECT_0 = 0`,
  `WAIT_TIMEOUT = 0x00000102`, `WAIT_FAILED = 0xFFFFFFFF`, `INFINITE = 0xFFFFFFFF`,
  `INVALID_HANDLE_VALUE = -1`, `ERROR_ALREADY_EXISTS = 183`.
- `MAX_SPINS = 4000` (vueltas de spinlock antes de bloquear en evento).
- Offsets de sección (derivados de `lmu_sdk`): `generic` offset 0 (332 B),
  `paths` offset 332 (1300 B), `scoring` offset 1632, `telemetry` offset 128460.
  Cabecera telemetría: 4 B. Tamaño `TelemInfoV01` = 1888 B.
- Umbrales de validación: `MAX_REASONABLE_SPEED_KPH = 450.0`,
  `MAX_REASONABLE_G_FORCE = 20.0`, `MAX_REASONABLE_RPM = 25000.0`,
  `MAX_REASONABLE_FUEL_LITERS = 200.0`, `MAX_REASONABLE_POSITION = MAX_VEHICLES`.
- Detección de impactos: `_impact_cooldown = 2.0`,
  `_speed_drop_threshold = 60.0`, `_g_force_threshold = 4.5`, salto G = 1.5.
- Lookups: `_SURFACE_LOOKUP` (0-6 → `SurfaceType`), `_CLASS_TO_CATEGORY`,
  `_FINISH_TO_STATUS`, `_PIT_STATE_PITTING = {2, 3, 4}`.

## Notas para la reescritura
- **Obligatorio Windows + Win32**: `OpenFileMappingW`, `MapViewOfFile`,
  `OpenEventW`, `WaitForSingleObject`, `SetEvent`, `CloseHandle`, `UnmapViewOfFile`.
  En Linux/macOS habría que mapear a shared memory POSIX u otro IPC, pero el
  juego escribe estos objetos concretos.
- Los Interlocked* de x64 NO están en `kernel32` (son intrinsics del compilador);
  este código los inyecta como stubs de máquina ejecutables vía `VirtualAlloc`.
  En otro lenguaje usar la primitiva nativa equivalente (p. ej. `InterlockedCompareExchange`).
- Toda la aritmética de offsets se deriva de las estructuras ctypes de
  `lmu_sdk.py` con `#pragma pack(4)`; los nombres y tamaños deben replicarse
  byte a byte.
- Los punteros `mResultsStream`/`mVehicle` de `ScoringInfoV01` son direcciones
  del proceso del plugin y NO deben desreferenciarse; los arrays se leen por
  offset fijo.
- `ctypes.c_bool` y `c_uint8` son de 1 byte; cuidado con padding (pack=4).
- El hilo/threading: `_data_lock` (Locks) protege la copia local; `_impact_lock`
  protege el estado compartido de impactos cuando el lector lo usan varios hilos.

## Advertencias / puntos de riesgo
- El lock compartido es *best-effort*: puede no existir en todas las builds de
  LMU; si falla `init()`, se copia sin lock. El timeout de `lock(1000)` evita
  bloqueos eternos si LMU muere con el lock cogido.
- `mResultsStream`/`mVehicle` apuntan a memoria del plugin: desreferenciarlos
  provoca acceso inválido. Tras copiar se re-apuntan a la copia local pero solo
  por compatibilidad, nunca se leen.
- Velocidad en la telemetría se calcula como norma del vector de velocidad
  local; en scoring se usa la misma fórmula. `get_realtime_data()` recalcula
  `speed` a partir de g si `telem.speed <= 0`.
- `mFuelFraction` es `uint8` (0-255) y se normaliza `/255.0`.
- `is_pace_car` depende del valor mágico `mFlag == 5`.
- `MockSharedMemoryReader` devuelve un `GameState` con solo 2 coches y sin
  `slot_resets`; si un detector asume más, fallará en tests.
- `check_impacts()` depende de `_last_telemetry`; si nadie llama antes a
  `get_all_vehicle_telemetry()` (o `get_game_state()`), no detecta nada.

→ Volver al [índice](README.md)
