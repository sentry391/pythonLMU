# SDK LMU (`sharedmemory/lmu_sdk.py`)

## Propósito
Replica byte a byte, con `ctypes` y `#pragma pack(4)`, las estructuras C++
del LMU Plugin SDK (`InternalsPlugin.hpp` y `SharedMemoryInterface.hpp`).
El bloque completo de memoria compartida es un único `SharedMemoryObjectOut`:
mapear la vista y volcarla a esta estructura da acceso exacto a todos los campos
del SDK. Incluye aserciones de tamaño que verifican el layout en tiempo de import.

## Rol en el sistema
- Lo consume `lmu_shared_memory_reader.py` (y cualquier otro lector) para leer
  secciones por offset fijo.
- Se evalúa una vez al importarse (define constantes y ejecuta `assert`s).
- Dependencias: solo `ctypes` (stdlib). Sin hilos ni eventos.
- Definición de layout, no de lógica: si LMU actualiza su SDK, solo hay que
  cambiar este archivo.

## Clases y objetos
| Clase | Rol / responsabilidad |
|---|---|
| `TelemVect3` | Vector 3D de 3 `double` (24 B). |
| `TelemWheelV01` | Telemetría de una rueda (260 B). |
| `TelemInfoV01` | Telemetría completa de un vehículo (1888 B). |
| `VehicleScoringInfoV01` | Scoring de un vehículo (584 B). |
| `ScoringInfoV01` | Info de sesión/clasificación (548 B). |
| `ApplicationStateV01` | Estado de la aplicación/ventana (260 B). |
| `SharedMemoryGeneric` | Cabecera genérica con eventos + versión + FFB + appInfo (332 B). |
| `SharedMemoryPathData` | Rutas de usuario del juego (1300 B). |
| `SharedMemoryScoringData` | Sección de scoring: info + stream + N vehículos (126828 B). |
| `SharedMemoryTelemetryData` | Sección de telemetría: cabecera + N vehículos (196356 B). |
| `SharedMemoryObjectOut` | Estructura raíz del bloque completo (324816 B). |

## Inventario completo de funciones
| Función | Propósito | Parámetros | Devuelve |
|---|---|---|---|
| `ctypes.sizeof(...)` (usado en `assert`s) | Verifica el layout contra los tamaños C++ esperados. | estructura | — (lanza `AssertionError` si no coincide) |

No hay funciones propias; el módulo es declarativo (estructuras + constantes +
aserciones). Los tamaños confirmados por los `assert` son:

| Estructura | Tamaño (bytes) |
|---|---|
| `TelemVect3` | 24 |
| `TelemWheelV01` | 260 |
| `TelemInfoV01` | 1888 |
| `VehicleScoringInfoV01` | 584 |
| `ScoringInfoV01` | 548 |
| `ApplicationStateV01` | 260 |
| `SharedMemoryGeneric` | 332 |
| `SharedMemoryPathData` | 1300 |

Tamaños derivados (no hay `assert` en el código pero se computan igual):

| Estructura | Tamaño (bytes) | Notas |
|---|---|---|
| `SharedMemoryScoringData` | 126828 | `ScoringInfoV01` (548) + `scoringStreamSize` (8) + 104×`VehicleScoringInfoV01` (60736) + `scoringStream` (65536). `scoringStream.offset = 61292`, `vehScoringInfo.offset = 556`. |
| `SharedMemoryTelemetryData` | 196356 | Cabecera 4 B + 104×`TelemInfoV01` (196352). `telemInfo.offset = 4`. |
| `SharedMemoryObjectOut` | 324816 | `generic` offset 0, `paths` offset 332, `scoring` offset 1632, `telemetry` offset 128460. |

## Estructuras detalladas (campos y tipos)

### `TelemVect3` (24 B)
`x`, `y`, `z` — `double`.

### `TelemWheelV01` (260 B)
`mSuspensionDeflection`, `mRideHeight`, `mSuspForce`, `mBrakeTemp`,
`mBrakePressure`, `mRotation`, `mLateralPatchVel`, `mLongitudinalPatchVel`,
`mLateralGroundVel`, `mLongitudinalGroundVel`, `mCamber`, `mLateralForce`,
`mLongitudinalForce`, `mTireLoad`, `mGripFract`, `mPressure`, `mTemperature`
(`double[3]`), `mWear`, `mTerrainName` (`char[16]`), `mSurfaceType` (`uint8`),
`mFlat` (`bool`), `mDetached` (`bool`), `mStaticUndeflectedRadius` (`uint8`),
`mVerticalTireDeflection`, `mWheelYLocation`, `mToe`, `mTireCarcassTemperature`,
`mTireInnerLayerTemperature` (`double[3]`), `mOptimalTemp` (`float`),
`mCompoundIndex` (`uint8`), `mCompoundType` (`uint8`), `mExpansion` (`uint8[18]`).

### `TelemInfoV01` (1888 B)
- **Identificación**: `mID` (`long`), `mDeltaTime`, `mElapsedTime` (`double`),
  `mLapNumber` (`long`), `mLapStartET` (`double`), `mVehicleName` (`char[64]`),
  `mTrackName` (`char[64]`).
- **Cinética**: `mPos`, `mLocalVel`, `mLocalAccel` (`TelemVect3`),
  `mOri` (`TelemVect3[3]`), `mLocalRot`, `mLocalRotAccel` (`TelemVect3`).
- **Motor y controles**: `mGear` (`long`), `mEngineRPM`, `mEngineWaterTemp`,
  `mEngineOilTemp`, `mClutchRPM` (`double`), `mUnfilteredThrottle/Brake/
  Steering/Clutch` (`double`), `mFilteredThrottle/Brake/Steering/Clutch`
  (`double`), `mSteeringShaftTorque`, `mFront3rdDeflection`, `mRear3rdDeflection`,
  `mFrontWingHeight`, `mFrontRideHeight`, `mRearRideHeight`, `mDrag`,
  `mFrontDownforce`, `mRearDownforce`, `mFuel`, `mEngineMaxRPM` (`double`),
  `mScheduledStops` (`uint8`), `mOverheating` (`bool`), `mDetached` (`bool`),
  `mHeadlights` (`bool`), `mDentSeverity` (`uint8[8]`), `mLastImpactET`,
  `mLastImpactMagnitude` (`double`), `mLastImpactPos` (`TelemVect3`),
  `mEngineTorque` (`double`), `mCurrentSector` (`long`), `mSpeedLimiter`
  (`uint8`), `mMaxGears` (`uint8`), `mFrontTireCompoundIndex` (`uint8`),
  `mRearTireCompoundIndex` (`uint8`), `mFuelCapacity` (`double`),
  `mFrontFlapActivated`, `mRearFlapActivated`, `mRearFlapLegalStatus`,
  `mIgnitionStarter` (`uint8`), `mFrontTireCompoundName` (`char[18]`),
  `mRearTireCompoundName` (`char[18]`), `mSpeedLimiterAvailable` (`uint8`),
  `mAntiStallActivated` (`uint8`), `mUnused` (`uint8[2]`),
  `mVisualSteeringWheelRange` (`float`), `mRearBrakeBias`, `mTurboBoostPressure`
  (`double`), `mPhysicsToGraphicsOffset` (`float[3]`),
  `mPhysicalSteeringWheelRange` (`float`), `mDeltaBest` (`double`),
  `mBatteryChargeFraction`, `mElectricBoostMotorTorque`,
  `mElectricBoostMotorRPM`, `mElectricBoostMotorTemperature`,
  `mElectricBoostWaterTemperature` (`double`), `mElectricBoostMotorState`
  (`uint8`), `mLapInvalidated` (`bool`), `mABSActive` (`bool`), `mTCActive`
  (`bool`), `mSpeedLimiterActive` (`bool`), `mWiperState` (`uint8`),
  `mTC`, `mTCMax`, `mTCSlip`, `mTCSlipMax`, `mTCCut`, `mTCCutMax`,
  `mABS`, `mABSMax`, `mMotorMap`, `mMotorMapMax`, `mMigration`,
  `mMigrationMax`, `mFrontAntiSway`, `mFrontAntiSwayMax`, `mRearAntiSway`,
  `mRearAntiSwayMax`, `mLiftAndCoastProgress`, `mTrackLimitsSteps` (`uint8`),
  `mRegen`, `mSoC`, `mVirtualEnergy`, `mTimeGapCarAhead`, `mTimeGapCarBehind`,
  `mTimeGapPlaceAhead`, `mTimeGapPlaceBehind` (`float`), `mVehicleModel`
  (`char[30]`), `mVehicleClass` (`uint8`), `mVehicleChampionship` (`uint8`),
  `mExpansion` (`uint8[20]`), `mWheel` (`TelemWheelV01[4]`).

### `VehicleScoringInfoV01` (584 B)
`mID` (`long`), `mDriverName` (`char[32]`), `mVehicleName` (`char[64]`),
`mTotalLaps` (`short`), `mSector` (`int8`), `mFinishStatus` (`int8`),
`mLapDist`, `mPathLateral`, `mTrackEdge`, `mBestSector1`, `mBestSector2`,
`mBestLapTime`, `mLastSector1`, `mLastSector2`, `mLastLapTime`, `mCurSector1`,
`mCurSector2` (`double`), `mNumPitstops` (`short`), `mNumPenalties` (`short`),
`mIsPlayer` (`bool`), `mControl` (`int8`), `mInPits` (`bool`), `mPlace`
(`uint8`), `mVehicleClass` (`char[32]`), `mTimeBehindNext`, `mLapsBehindNext`
(`long`), `mTimeBehindLeader`, `mLapsBehindLeader` (`long`), `mLapStartET`
(`double`), `mPos`, `mLocalVel`, `mLocalAccel` (`TelemVect3`), `mOri`
(`TelemVect3[3]`), `mLocalRot`, `mLocalRotAccel` (`TelemVect3`),
`mHeadlights`, `mPitState`, `mServerScored`, `mIndividualPhase` (`uint8`),
`mQualification` (`long`), `mTimeIntoLap`, `mEstimatedLapTime` (`double`),
`mPitGroup` (`char[24]`), `mFlag` (`uint8`), `mUnderYellow` (`bool`),
`mCountLapFlag` (`uint8`), `mInGarageStall` (`bool`), `mUpgradePack`
(`uint8[16]`), `mPitLapDist`, `mBestLapSector1`, `mBestLapSector2` (`float`),
`mSteamID` (`ulonglong`), `mVehFilename` (`char[32]`), `mAttackMode` (`short`),
`mFuelFraction` (`uint8`), `mDRSState` (`bool`), `mExpansion` (`uint8[4]`).

### `ScoringInfoV01` (548 B)
`mTrackName` (`char[64]`), `mSession` (`long`), `mCurrentET`, `mEndET`
(`double`), `mMaxLaps` (`long`), `mLapDist` (`double`), `mResultsStream`
(`void*`, NO desreferenciar), `mNumVehicles` (`long`), `mGamePhase` (`uint8`),
`mYellowFlagState` (`int8`), `mSectorFlag` (`int8[3]`), `mStartLight`
(`uint8`), `mNumRedLights` (`uint8`), `mInRealtime` (`bool`), `mPlayerName`
(`char[32]`), `mPlrFileName` (`char[64]`), `mDarkCloud`, `mRaining`,
`mAmbientTemp`, `mTrackTemp` (`double`), `mWind` (`TelemVect3`),
`mMinPathWetness`, `mMaxPathWetness` (`double`), `mGameMode` (`uint8`),
`mIsPasswordProtected` (`bool`), `mServerPort` (`ushort`), `mServerPublicIP`
(`ulong`), `mMaxPlayers` (`long`), `mServerName` (`char[32]`), `mStartET`
(`float`), `mAvgPathWetness` (`double`), `mSessionTimeRemaining` (`float`),
`mTimeOfDay` (`float`), `mIsFixedSetup` (`bool`), `mTrackGripLevel` (`uint8`),
`mCloudCoverage` (`uint8`), `mTrackLimitsStepsPerPenalty` (`uint8`),
`mTrackLimitsStepsPerPoint` (`uint8`), `mExpansion` (`uint8[187]`),
`mVehicle` (`void*`, NO desreferenciar).

### `ApplicationStateV01` (260 B)
`mAppWindow` (`void*`), `mWidth`, `mHeight`, `mRefreshRate`, `mWindowed`
(`ulong`), `mOptionsLocation` (`uint8`), `mOptionsPage` (`char[31]`),
`mExpansion` (`uint8[204]`).

### `SharedMemoryGeneric` (332 B)
`events` (`long[16]`, índices `SharedMemoryEvent::SME_MAX == 16`),
`gameVersion` (`long`), `FFBTorque` (`float`), `appInfo` (`ApplicationStateV01`).

### `SharedMemoryPathData` (1300 B)
`userData`, `customVariables`, `stewardResults`, `playerProfile`,
`pluginsFolder` — 5 rutas de `char[260]` cada una.

### `SharedMemoryScoringData` (126828 B)
`scoringInfo` (`ScoringInfoV01`), `scoringStreamSize` (`c_size_t`, offset 548),
`vehScoringInfo` (`VehicleScoringInfoV01[104]`, offset 556),
`scoringStream` (`char[65536]`, offset 61292).

### `SharedMemoryTelemetryData` (196356 B)
`activeVehicles` (`uint8`), `playerVehicleIdx` (`uint8`), `playerHasVehicle`
(`bool`), `telemInfo` (`TelemInfoV01[104]`, offset 4).

### `SharedMemoryObjectOut` (324816 B)
`generic` (`SharedMemoryGeneric`), `paths` (`SharedMemoryPathData`),
`scoring` (`SharedMemoryScoringData`), `telemetry` (`SharedMemoryTelemetryData`).

## Funciones esenciales (explicación detallada)

No hay lógica imperativa; lo esencial es el **layout binario**:
- `_pack_ = 4` en todas las estructuras (alineación a 4 bytes).
- Arrays `c_char[N]` para cadenas C (terminadas en nulo; el lector trunca en `b'\x00'`).
- `c_bool` y `c_uint8` son de 1 byte.
- Los `mExpansion`/`mUnused` son *padding reservado* del SDK: deben conservarse
  para mantener los offsets (p. ej. `mResultsStream` y `mVehicle` están en
  posiciones fijas gracias a ellos).
- Las aserciones finales son la red de seguridad: si el juego cambia el SDK y
  alguien edita los campos sin actualizar tamaños, el import falla.

## Constantes / config relevante
- `MAX_VEHICLES = 104` (tamaño de los arrays `vehScoringInfo`/`telemInfo`).
- `SCORING_STREAM_SIZE = 65536` (tamaño de `scoringStream`, el *results stream*).
- Índices de eventos `SharedMemoryEvent`: `SME_ENTER = 0`, `SME_EXIT = 1`,
  `SME_STARTUP = 2`, `SME_SHUTDOWN = 3`, `SME_LOAD = 4`, `SME_UNLOAD = 5`,
  `SME_START_SESSION = 6`, `SME_END_SESSION = 7`, `SME_ENTER_REALTIME = 8`,
  `SME_EXIT_REALTIME = 9`, `SME_UPDATE_SCORING = 10`,
  `SME_UPDATE_TELEMETRY = 11`, `SME_INIT_APPLICATION = 12`,
  `SME_UNINIT_APPLICATION = 13`, `SME_SET_ENVIRONMENT = 14`, `SME_FFB = 15`.
- Aserciones de tamaño (valores concretos en la tabla de arriba).

## Notas para la reescritura
- Solo usa `ctypes`; en otros lenguajes con FFI (C# `Marshal`, Rust `repr(C)`,
  C++ `#pragma pack(4)`) hay que replicar cada struct con la MISMA alineación.
- Los `void*` (`mResultsStream`, `mVehicle`, `mAppWindow`) deben declararse como
  punteros pero **nunca** leerse: apuntan al proceso del plugin.
- `c_long` es de 4 bytes en Windows (es lo que coincide con el C++ del SDK);
  en lenguajes donde `long` sea de 8 bytes hay que usar `int32`.
- Si el SDK se actualiza, la prioridad es mantener los `mExpansion` para no
  romper offsets; revisar también `MAX_VEHICLES` y `SCORING_STREAM_SIZE`.

## Advertencias / puntos de riesgo
- Cualquier cambio en el orden/tamaño de campos rompe TODAS las lecturas sin
  error explícito (solo las aserciones de tamaño de las 8 estructuras mayores
  lo detectan; `SharedMemoryScoringData`, `SharedMemoryTelemetryData` y
  `SharedMemoryObjectOut` no tienen assert propio).
- `c_size_t` en `SharedMemoryScoringData` es de 8 bytes en x64; con `pack(4)`
  se alinea a 4, así que su offset (548) no cambia respecto a C++.
- El módulo importa sin errores incluso con el juego cerrado: las aserciones
  solo validan tamaños, no datos.

→ Volver al [índice](README.md)
