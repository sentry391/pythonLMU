"""Incident detection engine configuration (port of broadcast/IncidentConfig.h).

All thresholds, debounce times and score weights live here so there are no
magic numbers scattered across the detectors. Values mirror the C++ reference
implementation exactly.
"""

# ---------------------------------------------------------------------------
# Master activation gate (spec 2-6). Official ScoringInfoV01::mGamePhase:
#   5 = Green flag  -> ONLY phase that opens the incident engine.
#   6 = FCY / safety car -> does NOT open the engine.
# ---------------------------------------------------------------------------
GREEN_FLAG_PHASE = 5
SAFETY_CAR_PHASE = 6

# ---------------------------------------------------------------------------
# ImpactDetector
# ---------------------------------------------------------------------------
# mLastImpactMagnitude lives on the game's raw scale. Live telemetry shows a
# light tap around ~2 and a hard hit well above ~100 (e.g. 543), so the buckets
# are calibrated to that raw range instead of a 0..1 UI scale.
IMPACT_MIN_MAGNITUDE = 1.0
IMPACT_LIGHT_MAX = 10.0
IMPACT_MODERATE_MAX = 50.0
IMPACT_SEVERE_MAX = 200.0
IMPACT_HYSTERESIS_SECONDS = 0.25
IMPACT_CORRELATION_WINDOW = 0.5
IMPACT_FRESH_SECONDS = 2.0

# ---------------------------------------------------------------------------
# OffTrackDetector (surface based, uses mSurfaceType per wheel)
# ---------------------------------------------------------------------------
OFFTRACK_DEBOUNCE_FRAMES = 10
OFFTRACK_DEBOUNCE_SECONDS = 1.5
OFFTRACK_PARTIAL_WHEELS = 2.0
OFFTRACK_EXCURSION_WHEELS = 3.0

# ---------------------------------------------------------------------------
# SpinDetector
# ---------------------------------------------------------------------------
SPIN_YAW_RATE_CORRECTION = 0.6
SPIN_YAW_RATE_OVERSTEER = 1.2
SPIN_YAW_RATE_SEMI = 2.0
SPIN_YAW_RATE_FULL = 3.5
SPIN_HEADING_DELTA_SEMI = 1.6
SPIN_HEADING_DELTA_FULL = 4.5
SPIN_DEBOUNCE_SECONDS = 2.0
SPIN_MIN_SPEED = 15.0
SPIN_PRIMARY_MIN_MAGNITUDE = 0.7

# ---------------------------------------------------------------------------
# SuddenStopDetector (ACCIDENT source) + StoppedCarDetector corroboration
# ---------------------------------------------------------------------------
MECH_STOPPED_SPEED = 8.0
MECH_STOPPED_SECONDS = 8.0
MECH_DAMAGE_SEVERE = 12.0

# ---------------------------------------------------------------------------
# MultiCarDetector (grouping)
# ---------------------------------------------------------------------------
GROUPING_TIME_WINDOW = 0.5
COLLISION_SPAN = 1.5  # seconds, only with a physical link or close impact sites
SECONDARY_IMPACT_METERS = 10.0
GROUPING_DISTANCE_METERS = 30.0
GROUPING_TIME = 0.5
GROUPING_DISTANCE = 30.0
MULTICAR_MIN_CARS = 2

# ---------------------------------------------------------------------------
# Incident Score Engine - weights
# ---------------------------------------------------------------------------
SCORE_WEIGHT_IMPACT = 1.0
SCORE_WEIGHT_DAMAGE = 1.0
SCORE_WEIGHT_DETACHED = 1.0
SCORE_WEIGHT_OFFTRACK = 1.0
SCORE_WEIGHT_STOPPED = 1.0
SCORE_WEIGHT_SPIN = 1.0
SCORE_WEIGHT_WHEEL_LOCK = 1.0
SCORE_WEIGHT_TRACK_BLOCKING = 1.0

SCORE_MINOR_MAX = 20.0
SCORE_INCIDENT_MAX = 40.0
SCORE_ACCIDENT_MAX = 60.0
SCORE_SEVERE_MAX = 80.0

# ---------------------------------------------------------------------------
# Replay Priority Engine - base priorities per incident type
# ---------------------------------------------------------------------------
REPLAY_PRIORITY_MULTICAR = 100.0
REPLAY_PRIORITY_CRITICAL = 95.0
REPLAY_PRIORITY_MAJOR = 90.0
REPLAY_PRIORITY_SEVERE = 90.0
REPLAY_PRIORITY_ACCIDENT = 80.0
REPLAY_PRIORITY_SPIN = 70.0
REPLAY_PRIORITY_MAJOR_OFFTRACK = 60.0
REPLAY_PRIORITY_OFFTRACK = 40.0
REPLAY_PRIORITY_PARTIAL_OFFTRACK = 30.0
REPLAY_PRIORITY_MECHANICAL = 30.0
REPLAY_PRIORITY_MINOR = 20.0
REPLAY_PRIORITY_WHEEL_LOCK = 20.0
REPLAY_PRIORITY_PIT = 25.0

# ---------------------------------------------------------------------------
# v3 Primary-event pipeline (Surface/Damage/Stopped/Mechanical) + Classifier
# ---------------------------------------------------------------------------
SURFACE_DEBOUNCE_FRAMES = 6
SURFACE_DEBOUNCE_MS = 400
SURFACE_DEBOUNCE_SECONDS = 1.5
SURFACE_PARTIAL_WHEELS = 2
SURFACE_EXCURSION_WHEELS = 3
SURFACE_PARTIAL_SEVERITY = 0.5
SURFACE_EXCURSION_SEVERITY = 0.7
SURFACE_GRAVEL_SEVERITY = 0.8
SURFACE_FULL_SEVERITY = 0.9

DAMAGE_DENT_SEVERE = 2
DAMAGE_DENT_MODERATE_ZONES = 2
DAMAGE_DENT_SEVERE_ZONES = 4
DAMAGE_DEBOUNCE_SECONDS = 2.0
DAMAGE_MAGNITUDE_DETACHED = 0.5
DAMAGE_MAGNITUDE_DENT = 0.3

STOPPED_SPEED = 8.0
STOPPED_DURATION = 3.0
STOPPED_MAGNITUDE = 0.5

STOPPED_CAR_SPEED = 10.0
STOPPED_CAR_DURATION = 3.0
STOPPED_CAR_FROZEN_TRACK_DELTA = 0.1
STOPPED_CAR_FROZEN_SECONDS = 3.0

MECHANICAL_SLOW_SPEED = 45.0
MECHANICAL_SLOW_DURATION = 5.0
MECHANICAL_RACING_SPEED = 80.0
MECHANICAL_DEBOUNCE_SECONDS = 8.0
MECHANICAL_MAGNITUDE_DETACHED = 0.9
MECHANICAL_MAGNITUDE_SLOW = 0.6

SUDDEN_STOP_DROP_THRESHOLD = 80.0
SUDDEN_STOP_PEAK_RESET_SPEED = 30.0
SUDDEN_STOP_PEAK_TIMEOUT = 8.0
SUDDEN_STOP_STOPPED_MAX = 30.0
SUDDEN_STOP_CONFIRM_SECONDS = 0.20  # first-to-third sample at the former 10 Hz cadence
HISTORY_WINDOW_SECONDS = 2.0
HISTORY_MAX_SAMPLES = 160

WHEEL_LOCK_RATIO = 0.45
WHEEL_LOCK_MIN_SPEED = 30.0
WHEEL_LOCK_MIN_BRAKE = 0.2
WHEEL_LOCK_WHEEL_RADIUS = 0.32
WHEEL_LOCK_DEBOUNCE_SECONDS = 3.0

# IncidentClassifier rules.
IMPACT_TIMEOUT = 10.0
MECHANICAL_IMPACT_EXCLUSION_SECONDS = 10.0
ACCIDENT_CORROBORATION_DAMAGE = 0.15
EPISODE_MIN_INTERVAL = 6.0
PRIMARY_PRIORITY_ACCIDENT = 1
PRIMARY_PRIORITY_OFFTRACK = 2
PRIMARY_PRIORITY_MECHANICAL = 3
PRIMARY_PRIORITY_SPIN = 4
