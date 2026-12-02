"""Constantes globales del sistema LMU Broadcasting."""

# ============ AUTOPILOT ============
DEFAULT_DRIVER_INTERVAL = 10
DEFAULT_CAMERA_INTERVAL = 15
DEFAULT_RANDOM_INTERVAL = (8, 15)

# Umbrales de cambio
MIN_STAY_TIMES = {
    "Start": 2.0,
    "MidRace": 4.0,
    "ClosingLaps": 6.0,
    "Finish": 10.0,
    "PostRace": 3.0
}

CHANGE_RATIOS = {
    "Start": 1.10,
    "MidRace": 1.25,
    "ClosingLaps": 1.15,
    "Finish": 1.30,
    "DEFAULT": 1.20
}

# ============ SCORING ============
SCORING_WEIGHTS = {
    "battle": 1.0,
    "overtake": 1.0,
    "position": 0.8,
    "pace": 0.6,
    "storyline": 0.5,
    "cluster_bonus": 0.7,
    "trending": 0.5,
    "proximity": 1.3,
    "prediction": 1.3,
    "closing_laps": 1.2,
    "urgency": 1.0,
    "fuel": 0.5,
    "consistency": 0.5,
    "volatility": 0.5
}

SCORING_BASE = {
    "min_score": 0,
    "max_score": 100,
    "default_score": 50
}

# ============ BATTLE TRACKER ============
BATTLE_THRESHOLD_SECONDS = 1.5
BATTLE_INTENSE_THRESHOLD = 0.5
BATTLE_HISTORY_LENGTH = 20

# ============ OVERTAKE PREDICTOR ============
MAX_LAP_HISTORY = 5
OVERTAKE_PREDICTION_LIKELIHOOD = {
    "imminent": 0.9,
    "close": 0.75,
    "medium": 0.5,
    "slow": 0.3,
    "low": 0.1
}

# ============ DETECCIÓN ============
SPEED_DROP_THRESHOLD_KPH = 50.0
G_FORCE_THRESHOLD = 3.0
IMPACT_COOLDOWN_SECONDS = 2.0

# ============ APRENDIZAJE ============
MIN_TRAINING_SAMPLES = 100
ML_CONFIDENCE_THRESHOLD = 0.6
LEARNING_MAX_MEMORY = 2000
AUTO_SAVE_THRESHOLD = 500

# ============ CACHÉ ============
FEATURE_CACHE_TTL = 0.5  # segundos
FEATURE_CACHE_MAX_SIZE = 100

# ============ RED ============
DEFAULT_API_PORT = 6397
DEFAULT_WS_PORT = 6398
DEFAULT_OVERLAY_PORT = 8081
RATE_LIMIT_PER_SECOND = 30

# ============ CLASES DE COCHE ============
CAR_CLASSES = ["Hypercar", "LMP2_ELMS", "LMP2", "LMP3", "GTE", "GT3", "Unknown"]
CAR_CLASS_ORDER = {
    "Hypercar": 0,
    "LMP2_ELMS": 1,
    "LMP2": 2,
    "LMP3": 3,
    "GTE": 4,
    "GT3": 5,
    "Unknown": 6
}

# ============ SECTORES ============
SECTORS = ["S1", "S2", "S3"]
SECTOR_FLAG_NONE = 0
SECTOR_FLAG_GREEN = 1
SECTOR_FLAG_YELLOW = 2

# ============ GAME PHASES ============
GAME_PHASE_COUNTDOWN = 1
GAME_PHASE_FORMATION = 2
GAME_PHASE_GRID = 3
GAME_PHASE_RACING = 5
GAME_PHASE_FINISH = 6

# ============ REPLAY ============
REPLAY_BUFFER_SECONDS = 5  # segundos antes del incidente
REPLAY_DURATION_SECONDS = 10
REPLAY_COOLDOWN_SECONDS = 5

# ============ HYBRID DATA SERVICE ============
API_UPDATE_HZ = 5
SM_UPDATE_HZ = 50
MAIN_LOOP_HZ = 10