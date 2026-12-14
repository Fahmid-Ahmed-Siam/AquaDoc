"""Preprocess IoTPond, Oman ESP32, and USGS datasets into clean training tables."""

from __future__ import annotations

import glob
import math
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from src.config import (
    CLEAN_BOUNDS,
    DATA_PROCESSED_DIR,
    IOTPOND_DIR,
    OMAN_DIR,
    PONDS_PROCESSED_DIR,
    USGS_DIR,
    VALID_IOTPOND_IDS,
    compute_do_saturation,
)


def _find_col(cols: List[str], keywords: List[str], exclude: List[str] | None = None) -> str | None:
    exclude = exclude or []
    for c in cols:
        low = c.lower()
        if any(ex in low for ex in exclude):
            continue
        if any(kw in low for kw in keywords):
            return c
    return None


def _parse_mixed_timestamps(series: pd.Series) -> pd.DatetimeIndex:
    s = (
        series.astype(str)
        .str.replace(" CET", "+01:00", regex=False)
        .str.replace(" CEST", "+02:00", regex=False)
        .str.replace(" UTC", "+00:00", regex=False)
        .str.strip()
    )
    dt = pd.to_datetime(s, errors="coerce", utc=True)
    return dt.dt.tz_convert("UTC").dt.tz_localize(None)


def _add_time_and_sat_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    ts = pd.to_datetime(out["timestamp"])
    hour_frac = ts.dt.hour + ts.dt.minute / 60.0
    angle = 2.0 * math.pi * (hour_frac / 24.0)
    out["hour_sin"] = np.sin(angle)
    out["hour_cos"] = np.cos(angle)
    out["do_sat_mg_l"] = out["temp_c"].map(compute_do_saturation)
    return out


def _trim_trailing_flatline(hourly: pd.DataFrame, col: str = "do_mg_l", window: int = 12, std_thresh: float = 0.05) -> pd.DataFrame:
    """Remove trailing flatline segments caused by frozen probes (e.g., IoTPond3 tail)."""
    if len(hourly) < window * 2:
        return hourly
    roll_std = hourly[col].rolling(window=window, min_periods=window).std()
    flat = roll_std < std_thresh
    if not bool(flat.iloc[-1]):
        return hourly
    # Walk backward while flat is True to find where trailing freeze began
    idx = len(flat) - 1
    while idx >= 0 and bool(flat.iloc[idx]):
        idx -= 1
    cut = max(1, idx + 1)
    return hourly.iloc[:cut].copy()


def preprocess_iotponds() -> Dict[str, int]:
    """Clean and hourly-resample the 7 unique valid IoTPond datasets."""
    counts: Dict[str, int] = {}
    for pid in VALID_IOTPOND_IDS:
        path = IOTPOND_DIR / f"IoTPond{pid}.csv"
        if not path.exists():
            raise FileNotFoundError(f"Missing expected IoTPond file: {path}")
        raw = pd.read_csv(path, low_memory=False)
        cols = list(raw.columns)

        ts_col = _find_col(cols, ["created_at"]) or ("Unnamed: 0" if "Unnamed: 0" in cols else cols[0])
        temp_col = _find_col(cols, ["temp"])
        ph_col = _find_col(cols, ["ph"])
        do_col = _find_col(cols, ["oxygen"])
        turb_col = _find_col(cols, ["turb"])

        df = pd.DataFrame({
            "timestamp": _parse_mixed_timestamps(raw[ts_col]),
            "temp_c": pd.to_numeric(raw[temp_col], errors="coerce"),
            "ph": pd.to_numeric(raw[ph_col], errors="coerce"),
            "do_mg_l": pd.to_numeric(raw[do_col], errors="coerce"),
            "turbidity_fnu": pd.to_numeric(raw[turb_col], errors="coerce") if turb_col else np.nan,
        }).dropna(subset=["timestamp", "temp_c", "ph", "do_mg_l"])

        for col, (lo, hi) in CLEAN_BOUNDS.items():
            if col in df.columns and df[col].notna().any():
                if col == "turbidity_fnu":
                    df.loc[(df[col] < lo) | (df[col] > hi), col] = np.nan
                else:
                    df = df[(df[col] >= lo) & (df[col] <= hi)]

        df = df.sort_values("timestamp").set_index("timestamp")
        hourly = df.resample("1h").median().dropna(subset=["temp_c", "ph", "do_mg_l"])
        before_trim = len(hourly)
        hourly = _trim_trailing_flatline(hourly, col="do_mg_l", window=12, std_thresh=0.05)
        hourly = hourly.reset_index()
        hourly["pond_id"] = f"pond_{pid}"
        hourly = _add_time_and_sat_features(hourly)

        out_path = PONDS_PROCESSED_DIR / f"pond_{pid}.csv"
        hourly.to_csv(out_path, index=False)
        counts[f"pond_{pid}"] = len(hourly)
        trimmed = before_trim - len(hourly)
        print(f"pond_{pid}: raw_valid={len(df)} -> hourly={len(hourly)} rows (trimmed trailing flatline={trimmed})")
    return counts


def preprocess_oman_pond() -> int:
    """Clean and hourly-resample Oman ESP32 open-pond Tilapia telemetry."""
    offline_csv = OMAN_DIR / "data" / "raw" / "offline" / "raw_readings.csv"
    live_csv = OMAN_DIR / "data" / "raw" / "live" / "raw_readings_new.csv"
    frames = [pd.read_csv(p) for p in (offline_csv, live_csv) if p.exists()]
    raw = pd.concat(frames, ignore_index=True)

    df = pd.DataFrame({
        "timestamp": pd.to_datetime(raw["timestamp"], errors="coerce"),
        "temp_c": pd.to_numeric(raw["temp_c"], errors="coerce"),
        "ph": pd.to_numeric(raw["ph"], errors="coerce"),
        "do_mg_l": pd.to_numeric(raw["do_mgL"], errors="coerce"),
        "turbidity_fnu": np.nan,
    }).dropna(subset=["timestamp", "temp_c", "ph", "do_mg_l"])

    for col in ("temp_c", "ph", "do_mg_l"):
        lo, hi = CLEAN_BOUNDS[col]
        df = df[(df[col] >= lo) & (df[col] <= hi)]

    df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").set_index("timestamp")
    hourly = df.resample("1h").median().dropna(subset=["temp_c", "ph", "do_mg_l"]).reset_index()
    hourly["pond_id"] = "pond_oman"
    hourly = _add_time_and_sat_features(hourly)

    out_path = PONDS_PROCESSED_DIR / "pond_oman.csv"
    hourly.to_csv(out_path, index=False)
    print(f"pond_oman: raw_valid={len(df)} -> hourly={len(hourly)} rows")
    return len(hourly)


def preprocess_usgs() -> Dict[str, int]:
    """Combine and enrich the 3 USGS 6-sensor warm freshwater files (15-min & hourly)."""
    usgs_files = sorted(glob.glob(str(USGS_DIR / "usgs_*.csv")))
    if not usgs_files:
        raise FileNotFoundError(f"No USGS CSVs found in {USGS_DIR}")

    frames_15m = []
    frames_hourly = []
    for p in usgs_files:
        site_id = Path(p).stem.split("_2025")[0]
        df = pd.read_csv(p)
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce", utc=True).dt.tz_localize(None)
        df = df.dropna(subset=["timestamp", "temp_c", "ph", "ec_us_cm", "turbidity_fnu", "do_mg_l"])

        for col in ("temp_c", "ph", "ec_us_cm", "turbidity_fnu", "do_mg_l"):
            lo, hi = CLEAN_BOUNDS[col]
            df = df[(df[col] >= lo) & (df[col] <= hi)]

        df["tds_ppm"] = df["ec_us_cm"] * 0.5
        df["site_id"] = site_id
        df = _add_time_and_sat_features(df.sort_values("timestamp"))
        frames_15m.append(df)

        num_cols = ["temp_c", "ph", "ec_us_cm", "tds_ppm", "turbidity_fnu", "water_level_ft", "do_mg_l"]
        hr = df.set_index("timestamp")[num_cols].resample("1h").median().dropna(subset=["temp_c", "ph", "ec_us_cm", "turbidity_fnu", "do_mg_l"]).reset_index()
        hr["site_id"] = site_id
        hr = _add_time_and_sat_features(hr)
        frames_hourly.append(hr)
        print(f"{site_id}: 15min={len(df)} rows | hourly={len(hr)} rows")

    all_15m = pd.concat(frames_15m, ignore_index=True)
    all_hr = pd.concat(frames_hourly, ignore_index=True)
    all_15m.to_csv(DATA_PROCESSED_DIR / "usgs_15min.csv", index=False)
    all_hr.to_csv(DATA_PROCESSED_DIR / "usgs_hourly.csv", index=False)
    print(f"USGS combined -> usgs_15min.csv ({len(all_15m)} rows), usgs_hourly.csv ({len(all_hr)} rows)")
    return {"usgs_15min": len(all_15m), "usgs_hourly": len(all_hr)}


def main() -> None:
    print("=== AquaDoc Data Preprocessing ===")
    PONDS_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    iot_counts = preprocess_iotponds()
    oman_n = preprocess_oman_pond()
    usgs_counts = preprocess_usgs()
    total_pond_hours = sum(iot_counts.values()) + oman_n
    print(f"Done. Total cleaned pond hourly rows across 8 clients: {total_pond_hours}; USGS 15min={usgs_counts['usgs_15min']}")


if __name__ == "__main__":
    main()
