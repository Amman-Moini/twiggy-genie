import os
from pathlib import Path
from dotenv import load_dotenv

# Always load .env from the project root
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# Default city centers (computed from the 120 restaurants in the dataset)
# Used when a user or eval profile gives a city without exact lat/lng
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9715, 77.5877),
    "Chennai": (13.0813, 80.2822),
    "Delhi": (28.6182, 77.2077),
    "Hyderabad": (17.3915, 78.4870),
    "Mumbai": (19.0707, 72.8796),
    "Pune": (18.5212, 73.8662),
}

# ETA formula: prep_minutes + max(MIN_TRAVEL_MINUTES, round(distance_km * MINUTES_PER_KM))
MIN_TRAVEL_MINUTES = 5
MINUTES_PER_KM = 2.5

# Order lifecycle simulation thresholds (seconds since placed_at)
STATUS_THRESHOLDS_SEC = {
    "ACCEPTED": 15,
    "PREPARING": 35,
    "OUT_FOR_DELIVERY": 60,
    "DELIVERED": 90,
}

# Safety & confirmation thresholds
HIGH_VALUE_THRESHOLD_INR = 2000
CONFIRMATION_TTL_SECONDS = 300  # 5 minutes
