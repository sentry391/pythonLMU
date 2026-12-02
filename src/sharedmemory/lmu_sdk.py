"""Official LMU Plugin SDK structures (ctypes, #pragma pack(4)).

Replicates, byte-for-byte, the struct layouts declared in InternalsPlugin.hpp
and SharedMemoryInterface.hpp from the LMU Plugin SDK. The whole shared memory
block is a single SharedMemoryObjectOut; casting the mapped view to this
structure gives exact, SDK-verified field access.

IMPORTANT: never dereference the pointer members (ScoringInfoV01.mResultsStream
/ mVehicle). They are plugin-process addresses written into the mapping and are
meaningless in this process. All array data is read at its fixed offset.
"""
import ctypes

# LMU uses the Windows LLP64 ABI: C long is 32 bits even on x64.
# Explicit widths preserve the SDK layout on other 64-bit test hosts.


class TelemVect3(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("x", ctypes.c_double),
        ("y", ctypes.c_double),
        ("z", ctypes.c_double),
    ]


class TelemWheelV01(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("mSuspensionDeflection", ctypes.c_double),
        ("mRideHeight", ctypes.c_double),
        ("mSuspForce", ctypes.c_double),
        ("mBrakeTemp", ctypes.c_double),
        ("mBrakePressure", ctypes.c_double),
        ("mRotation", ctypes.c_double),
        ("mLateralPatchVel", ctypes.c_double),
        ("mLongitudinalPatchVel", ctypes.c_double),
        ("mLateralGroundVel", ctypes.c_double),
        ("mLongitudinalGroundVel", ctypes.c_double),
        ("mCamber", ctypes.c_double),
        ("mLateralForce", ctypes.c_double),
        ("mLongitudinalForce", ctypes.c_double),
        ("mTireLoad", ctypes.c_double),
        ("mGripFract", ctypes.c_double),
        ("mPressure", ctypes.c_double),
        ("mTemperature", ctypes.c_double * 3),
        ("mWear", ctypes.c_double),
        ("mTerrainName", ctypes.c_char * 16),
        ("mSurfaceType", ctypes.c_uint8),
        ("mFlat", ctypes.c_bool),
        ("mDetached", ctypes.c_bool),
        ("mStaticUndeflectedRadius", ctypes.c_uint8),
        ("mVerticalTireDeflection", ctypes.c_double),
        ("mWheelYLocation", ctypes.c_double),
        ("mToe", ctypes.c_double),
        ("mTireCarcassTemperature", ctypes.c_double),
        ("mTireInnerLayerTemperature", ctypes.c_double * 3),
        ("mOptimalTemp", ctypes.c_float),
        ("mCompoundIndex", ctypes.c_uint8),
        ("mCompoundType", ctypes.c_uint8),
        ("mExpansion", ctypes.c_uint8 * 18),
    ]


class TelemInfoV01(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("mID", ctypes.c_int32),
        ("mDeltaTime", ctypes.c_double),
        ("mElapsedTime", ctypes.c_double),
        ("mLapNumber", ctypes.c_int32),
        ("mLapStartET", ctypes.c_double),
        ("mVehicleName", ctypes.c_char * 64),
        ("mTrackName", ctypes.c_char * 64),
        ("mPos", TelemVect3),
        ("mLocalVel", TelemVect3),
        ("mLocalAccel", TelemVect3),
        ("mOri", TelemVect3 * 3),
        ("mLocalRot", TelemVect3),
        ("mLocalRotAccel", TelemVect3),
        ("mGear", ctypes.c_int32),
        ("mEngineRPM", ctypes.c_double),
        ("mEngineWaterTemp", ctypes.c_double),
        ("mEngineOilTemp", ctypes.c_double),
        ("mClutchRPM", ctypes.c_double),
        ("mUnfilteredThrottle", ctypes.c_double),
        ("mUnfilteredBrake", ctypes.c_double),
        ("mUnfilteredSteering", ctypes.c_double),
        ("mUnfilteredClutch", ctypes.c_double),
        ("mFilteredThrottle", ctypes.c_double),
        ("mFilteredBrake", ctypes.c_double),
        ("mFilteredSteering", ctypes.c_double),
        ("mFilteredClutch", ctypes.c_double),
        ("mSteeringShaftTorque", ctypes.c_double),
        ("mFront3rdDeflection", ctypes.c_double),
        ("mRear3rdDeflection", ctypes.c_double),
        ("mFrontWingHeight", ctypes.c_double),
        ("mFrontRideHeight", ctypes.c_double),
        ("mRearRideHeight", ctypes.c_double),
        ("mDrag", ctypes.c_double),
        ("mFrontDownforce", ctypes.c_double),
        ("mRearDownforce", ctypes.c_double),
        ("mFuel", ctypes.c_double),
        ("mEngineMaxRPM", ctypes.c_double),
        ("mScheduledStops", ctypes.c_uint8),
        ("mOverheating", ctypes.c_bool),
        ("mDetached", ctypes.c_bool),
        ("mHeadlights", ctypes.c_bool),
        ("mDentSeverity", ctypes.c_uint8 * 8),
        ("mLastImpactET", ctypes.c_double),
        ("mLastImpactMagnitude", ctypes.c_double),
        ("mLastImpactPos", TelemVect3),
        ("mEngineTorque", ctypes.c_double),
        ("mCurrentSector", ctypes.c_int32),
        ("mSpeedLimiter", ctypes.c_uint8),
        ("mMaxGears", ctypes.c_uint8),
        ("mFrontTireCompoundIndex", ctypes.c_uint8),
        ("mRearTireCompoundIndex", ctypes.c_uint8),
        ("mFuelCapacity", ctypes.c_double),
        ("mFrontFlapActivated", ctypes.c_uint8),
        ("mRearFlapActivated", ctypes.c_uint8),
        ("mRearFlapLegalStatus", ctypes.c_uint8),
        ("mIgnitionStarter", ctypes.c_uint8),
        ("mFrontTireCompoundName", ctypes.c_char * 18),
        ("mRearTireCompoundName", ctypes.c_char * 18),
        ("mSpeedLimiterAvailable", ctypes.c_uint8),
        ("mAntiStallActivated", ctypes.c_uint8),
        ("mUnused", ctypes.c_uint8 * 2),
        ("mVisualSteeringWheelRange", ctypes.c_float),
        ("mRearBrakeBias", ctypes.c_double),
        ("mTurboBoostPressure", ctypes.c_double),
        ("mPhysicsToGraphicsOffset", ctypes.c_float * 3),
        ("mPhysicalSteeringWheelRange", ctypes.c_float),
        ("mDeltaBest", ctypes.c_double),
        ("mBatteryChargeFraction", ctypes.c_double),
        ("mElectricBoostMotorTorque", ctypes.c_double),
        ("mElectricBoostMotorRPM", ctypes.c_double),
        ("mElectricBoostMotorTemperature", ctypes.c_double),
        ("mElectricBoostWaterTemperature", ctypes.c_double),
        ("mElectricBoostMotorState", ctypes.c_uint8),
        ("mLapInvalidated", ctypes.c_bool),
        ("mABSActive", ctypes.c_bool),
        ("mTCActive", ctypes.c_bool),
        ("mSpeedLimiterActive", ctypes.c_bool),
        ("mWiperState", ctypes.c_uint8),
        ("mTC", ctypes.c_uint8),
        ("mTCMax", ctypes.c_uint8),
        ("mTCSlip", ctypes.c_uint8),
        ("mTCSlipMax", ctypes.c_uint8),
        ("mTCCut", ctypes.c_uint8),
        ("mTCCutMax", ctypes.c_uint8),
        ("mABS", ctypes.c_uint8),
        ("mABSMax", ctypes.c_uint8),
        ("mMotorMap", ctypes.c_uint8),
        ("mMotorMapMax", ctypes.c_uint8),
        ("mMigration", ctypes.c_uint8),
        ("mMigrationMax", ctypes.c_uint8),
        ("mFrontAntiSway", ctypes.c_uint8),
        ("mFrontAntiSwayMax", ctypes.c_uint8),
        ("mRearAntiSway", ctypes.c_uint8),
        ("mRearAntiSwayMax", ctypes.c_uint8),
        ("mLiftAndCoastProgress", ctypes.c_uint8),
        ("mTrackLimitsSteps", ctypes.c_uint8),
        ("mRegen", ctypes.c_float),
        ("mSoC", ctypes.c_float),
        ("mVirtualEnergy", ctypes.c_float),
        ("mTimeGapCarAhead", ctypes.c_float),
        ("mTimeGapCarBehind", ctypes.c_float),
        ("mTimeGapPlaceAhead", ctypes.c_float),
        ("mTimeGapPlaceBehind", ctypes.c_float),
        ("mVehicleModel", ctypes.c_char * 30),
        ("mVehicleClass", ctypes.c_uint8),
        ("mVehicleChampionship", ctypes.c_uint8),
        ("mExpansion", ctypes.c_uint8 * 20),
        ("mWheel", TelemWheelV01 * 4),
    ]


class VehicleScoringInfoV01(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("mID", ctypes.c_int32),
        ("mDriverName", ctypes.c_char * 32),
        ("mVehicleName", ctypes.c_char * 64),
        ("mTotalLaps", ctypes.c_short),
        ("mSector", ctypes.c_int8),
        ("mFinishStatus", ctypes.c_int8),
        ("mLapDist", ctypes.c_double),
        ("mPathLateral", ctypes.c_double),
        ("mTrackEdge", ctypes.c_double),
        ("mBestSector1", ctypes.c_double),
        ("mBestSector2", ctypes.c_double),
        ("mBestLapTime", ctypes.c_double),
        ("mLastSector1", ctypes.c_double),
        ("mLastSector2", ctypes.c_double),
        ("mLastLapTime", ctypes.c_double),
        ("mCurSector1", ctypes.c_double),
        ("mCurSector2", ctypes.c_double),
        ("mNumPitstops", ctypes.c_short),
        ("mNumPenalties", ctypes.c_short),
        ("mIsPlayer", ctypes.c_bool),
        ("mControl", ctypes.c_int8),
        ("mInPits", ctypes.c_bool),
        ("mPlace", ctypes.c_uint8),
        ("mVehicleClass", ctypes.c_char * 32),
        ("mTimeBehindNext", ctypes.c_double),
        ("mLapsBehindNext", ctypes.c_int32),
        ("mTimeBehindLeader", ctypes.c_double),
        ("mLapsBehindLeader", ctypes.c_int32),
        ("mLapStartET", ctypes.c_double),
        ("mPos", TelemVect3),
        ("mLocalVel", TelemVect3),
        ("mLocalAccel", TelemVect3),
        ("mOri", TelemVect3 * 3),
        ("mLocalRot", TelemVect3),
        ("mLocalRotAccel", TelemVect3),
        ("mHeadlights", ctypes.c_uint8),
        ("mPitState", ctypes.c_uint8),
        ("mServerScored", ctypes.c_uint8),
        ("mIndividualPhase", ctypes.c_uint8),
        ("mQualification", ctypes.c_int32),
        ("mTimeIntoLap", ctypes.c_double),
        ("mEstimatedLapTime", ctypes.c_double),
        ("mPitGroup", ctypes.c_char * 24),
        ("mFlag", ctypes.c_uint8),
        ("mUnderYellow", ctypes.c_bool),
        ("mCountLapFlag", ctypes.c_uint8),
        ("mInGarageStall", ctypes.c_bool),
        ("mUpgradePack", ctypes.c_uint8 * 16),
        ("mPitLapDist", ctypes.c_float),
        ("mBestLapSector1", ctypes.c_float),
        ("mBestLapSector2", ctypes.c_float),
        ("mSteamID", ctypes.c_ulonglong),
        ("mVehFilename", ctypes.c_char * 32),
        ("mAttackMode", ctypes.c_short),
        ("mFuelFraction", ctypes.c_uint8),
        ("mDRSState", ctypes.c_bool),
        ("mExpansion", ctypes.c_uint8 * 4),
    ]


class ScoringInfoV01(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("mTrackName", ctypes.c_char * 64),
        ("mSession", ctypes.c_int32),
        ("mCurrentET", ctypes.c_double),
        ("mEndET", ctypes.c_double),
        ("mMaxLaps", ctypes.c_int32),
        ("mLapDist", ctypes.c_double),
        ("mResultsStream", ctypes.c_void_p),
        ("mNumVehicles", ctypes.c_int32),
        ("mGamePhase", ctypes.c_uint8),
        ("mYellowFlagState", ctypes.c_int8),
        ("mSectorFlag", ctypes.c_int8 * 3),
        ("mStartLight", ctypes.c_uint8),
        ("mNumRedLights", ctypes.c_uint8),
        ("mInRealtime", ctypes.c_bool),
        ("mPlayerName", ctypes.c_char * 32),
        ("mPlrFileName", ctypes.c_char * 64),
        ("mDarkCloud", ctypes.c_double),
        ("mRaining", ctypes.c_double),
        ("mAmbientTemp", ctypes.c_double),
        ("mTrackTemp", ctypes.c_double),
        ("mWind", TelemVect3),
        ("mMinPathWetness", ctypes.c_double),
        ("mMaxPathWetness", ctypes.c_double),
        ("mGameMode", ctypes.c_uint8),
        ("mIsPasswordProtected", ctypes.c_bool),
        ("mServerPort", ctypes.c_ushort),
        ("mServerPublicIP", ctypes.c_uint32),
        ("mMaxPlayers", ctypes.c_int32),
        ("mServerName", ctypes.c_char * 32),
        ("mStartET", ctypes.c_float),
        ("mAvgPathWetness", ctypes.c_double),
        ("mSessionTimeRemaining", ctypes.c_float),
        ("mTimeOfDay", ctypes.c_float),
        ("mIsFixedSetup", ctypes.c_bool),
        ("mTrackGripLevel", ctypes.c_uint8),
        ("mCloudCoverage", ctypes.c_uint8),
        ("mTrackLimitsStepsPerPenalty", ctypes.c_uint8),
        ("mTrackLimitsStepsPerPoint", ctypes.c_uint8),
        ("mExpansion", ctypes.c_uint8 * 187),
        ("mVehicle", ctypes.c_void_p),
    ]


class ApplicationStateV01(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("mAppWindow", ctypes.c_void_p),
        ("mWidth", ctypes.c_uint32),
        ("mHeight", ctypes.c_uint32),
        ("mRefreshRate", ctypes.c_uint32),
        ("mWindowed", ctypes.c_uint32),
        ("mOptionsLocation", ctypes.c_uint8),
        ("mOptionsPage", ctypes.c_char * 31),
        ("mExpansion", ctypes.c_uint8 * 204),
    ]


class SharedMemoryGeneric(ctypes.Structure):
    # SharedMemoryEvent is a plain enum; each entry is a long (4 bytes).
    _pack_ = 4
    _fields_ = [
        ("events", ctypes.c_int32 * 16),  # SharedMemoryEvent::SME_MAX == 16
        ("gameVersion", ctypes.c_int32),
        ("FFBTorque", ctypes.c_float),
        ("appInfo", ApplicationStateV01),
    ]


class SharedMemoryPathData(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("userData", ctypes.c_char * 260),
        ("customVariables", ctypes.c_char * 260),
        ("stewardResults", ctypes.c_char * 260),
        ("playerProfile", ctypes.c_char * 260),
        ("pluginsFolder", ctypes.c_char * 260),
    ]


MAX_VEHICLES = 104
SCORING_STREAM_SIZE = 65536


class SharedMemoryScoringData(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("scoringInfo", ScoringInfoV01),
        ("scoringStreamSize", ctypes.c_size_t),
        ("vehScoringInfo", VehicleScoringInfoV01 * MAX_VEHICLES),
        ("scoringStream", ctypes.c_char * SCORING_STREAM_SIZE),
    ]


class SharedMemoryTelemetryData(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("activeVehicles", ctypes.c_uint8),
        ("playerVehicleIdx", ctypes.c_uint8),
        ("playerHasVehicle", ctypes.c_bool),
        ("telemInfo", TelemInfoV01 * MAX_VEHICLES),
    ]


class SharedMemoryObjectOut(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("generic", SharedMemoryGeneric),
        ("paths", SharedMemoryPathData),
        ("scoring", SharedMemoryScoringData),
        ("telemetry", SharedMemoryTelemetryData),
    ]


# SharedMemory event indices (SharedMemoryEvent enum order).
SME_ENTER = 0
SME_EXIT = 1
SME_STARTUP = 2
SME_SHUTDOWN = 3
SME_LOAD = 4
SME_UNLOAD = 5
SME_START_SESSION = 6
SME_END_SESSION = 7
SME_ENTER_REALTIME = 8
SME_EXIT_REALTIME = 9
SME_UPDATE_SCORING = 10
SME_UPDATE_TELEMETRY = 11
SME_INIT_APPLICATION = 12
SME_UNINIT_APPLICATION = 13
SME_SET_ENVIRONMENT = 14
SME_FFB = 15

# Verify the computed layout matches the C++ #pragma pack(4) expectations.
assert ctypes.sizeof(TelemVect3) == 24, ctypes.sizeof(TelemVect3)
assert ctypes.sizeof(TelemWheelV01) == 260, ctypes.sizeof(TelemWheelV01)
assert ctypes.sizeof(TelemInfoV01) == 1888, ctypes.sizeof(TelemInfoV01)
assert ctypes.sizeof(VehicleScoringInfoV01) == 584, ctypes.sizeof(VehicleScoringInfoV01)
assert ctypes.sizeof(ScoringInfoV01) == 548, ctypes.sizeof(ScoringInfoV01)
assert ctypes.sizeof(ApplicationStateV01) == 260, ctypes.sizeof(ApplicationStateV01)
assert ctypes.sizeof(SharedMemoryGeneric) == 332, ctypes.sizeof(SharedMemoryGeneric)
assert ctypes.sizeof(SharedMemoryPathData) == 1300, ctypes.sizeof(SharedMemoryPathData)
