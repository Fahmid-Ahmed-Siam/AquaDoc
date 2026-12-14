"""Central configuration, paths, physical bounds, and chemistry helpers for AquaDoc."""

from __future__ import annotations

import math
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Tuple

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
MODELS_DIR = BASE_DIR / "models"
PLOTS_DIR = MODELS_DIR / "plots"
DATA_PROCESSED_DIR = BASE_DIR / "data_processed"
PONDS_PROCESSED_DIR = DATA_PROCESSED_DIR / "ponds"
STATIC_DIR = BASE_DIR / "static"
FIRMWARE_DIR = BASE_DIR / "firmware"
LOCAL_STATE_FILE = BASE_DIR / "local_state.json"

for _d in (MODELS_DIR, PLOTS_DIR, DATA_PROCESSED_DIR, PONDS_PROCESSED_DIR, STATIC_DIR, FIRMWARE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

load_dotenv(BASE_DIR / ".env")

FIREBASE_DB_URL = os.getenv("FIREBASE_DB_URL", "").rstrip("/")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
DEFAULT_POND_ID = os.getenv("POND_ID", "pond_1").strip() or "pond_1"

# Read-only external dataset locations
IOTPOND_DIR = Path(r"C:\Users\User\Downloads\dataset of micro\archive (2)")
OMAN_DIR = Path(r"C:\Users\User\Downloads\dataset of micro\new_datasets\tilapia_esp32_oman")
USGS_DIR = Path(r"C:\Users\User\Downloads\dataset of micro\new_datasets\usgs_multisensor_freshwater")
REALFISH_CSV = Path(r"C:\Users\User\Downloads\fishpond_ai\fishpond_ai\data\realfishdataset.csv")
LAKEOXYGEN_CSV = Path(r"C:\Users\User\Downloads\fishpond_ai\fishpond_ai\data\lakeoxygen_cleaned.csv")

# Exclude duplicate IoTpond1 and corrupted IoTPond10-12
VALID_IOTPOND_IDS = [2, 3, 4, 6, 7, 8, 9]

# Physical bounds for preprocessing (aquaculture / warm freshwater)
CLEAN_BOUNDS = {
    "temp_c": (10.0, 42.0),
    "ph": (4.0, 11.0),
    "do_mg_l": (0.1, 16.0),
    "turbidity_fnu": (0.0, 1000.0),
    "ec_us_cm": (10.0, 15000.0),
}

# Hardware fault bounds (matching arduino_project_final.ino & esp_project_final.ino)
HARDWARE_FAULT_BOUNDS = {
    "temp": {"sentinel": -127.0, "min": 5.0, "max": 45.0},
    "ph": {"min": 2.0, "max": 13.0},
    "ntu": {"min": 0.0, "max": 3000.0},
    "tds": {"min": 0.0, "max": 5000.0},
    "dist": {"unplugged": -1.0, "min": 2.0, "max": 400.0},
    "lux": {"unplugged": -1.0, "min": 0.0, "max": 120000.0},
}

BD_TZ = timezone(timedelta(hours=6))

DEFAULT_SETTINGS = {
    "species": "tilapia",
    "sensor_height_cm": 120.0,
    "alert_cooldown_sec": 180,
    "pond_name": "Pond 1 (Bangladesh Field Node)",
    "telegram_chats": [],
}


def compute_do_saturation(temp_c: float) -> float:
    """Benson & Krause (1980) freshwater dissolved oxygen saturation (mg/L) at 1 atm."""
    t = max(0.0, min(45.0, float(temp_c)))
    t_k = t + 273.15
    ln_c = (
        -139.34411
        + (1.575701e5 / t_k)
        - (6.642308e7 / (t_k ** 2))
        + (1.243800e10 / (t_k ** 3))
        - (8.621949e11 / (t_k ** 4))
    )
    return float(math.exp(ln_c))


def tds_to_ec(tds_ppm: float) -> float:
    """Convert Keyestudio TDS (0.5 factor) ppm back to Electrical Conductivity (uS/cm)."""
    return max(0.0, float(tds_ppm) * 2.0)


def hour_sin_cos(dt: datetime | None = None) -> Tuple[float, float]:
    """Return cyclical (hour_sin, hour_cos) from a datetime (defaults to current BD time)."""
    if dt is None:
        dt = datetime.now(BD_TZ)
    hour_frac = dt.hour + dt.minute / 60.0
    angle = 2.0 * math.pi * (hour_frac / 24.0)
    return float(math.sin(angle)), float(math.cos(angle))


def now_bd_iso() -> str:
    """Current ISO-8601 timestamp in UTC+06:00."""
    return datetime.now(BD_TZ).replace(microsecond=0).isoformat()
