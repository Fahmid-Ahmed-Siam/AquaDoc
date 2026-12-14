"""Unified AquaDoc inference engine loading trained models and rolling temporal buffer."""

from __future__ import annotations

import json
import threading
from collections import deque
from datetime import datetime
from typing import Deque, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd

from src.config import (
    BD_TZ,
    MODELS_DIR,
    compute_do_saturation,
    hour_sin_cos,
    now_bd_iso,
    tds_to_ec,
)
from src.risk_engine import assess_risk, check_sensor_faults
from src.species_profiles import get_species_profile


class AquaDocEngine:
    """Thread-safe ML + Hybrid Risk + Early-Warning inference engine."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.vdo_full = joblib.load(MODELS_DIR / "virtual_do_full.joblib")
        self.vdo_pond = joblib.load(MODELS_DIR / "virtual_do_pond.joblib")
        self.risk_bundle = joblib.load(MODELS_DIR / "risk_model.joblib")
        self.ew_bundle = joblib.load(MODELS_DIR / "early_warning_model.joblib")

        self.metrics = self._load_json(MODELS_DIR / "metrics.json")
        self.fl_results = self._load_json(MODELS_DIR / "fl_results.json")
        self.edge_coefs = self._load_json(MODELS_DIR / "edge_do_coefs.json")

        self.history: Deque[Dict] = deque(maxlen=240)

    @staticmethod
    def _load_json(path) -> Dict:
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def _parse_ts(self, ts_str: Optional[str]) -> datetime:
        if ts_str:
            try:
                dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=BD_TZ)
                return dt
            except ValueError:
                pass
        return datetime.now(BD_TZ)

    def seed_history(self, items: List[Dict], sensor_height_cm: float = 120.0) -> None:
        """Populate recent history buffer on startup without re-sending alerts."""
        with self._lock:
            self.history.clear()
            for pkt in items[-120:]:
                entry = self._build_history_entry(pkt, sensor_height_cm)
                if entry is not None:
                    self.history.append(entry)

    def _predict_virtual_do(self, temp_c: float, ph: float, ec_us_cm: Optional[float], ntu: Optional[float], h_sin: float, h_cos: float, valid: Dict[str, bool]) -> tuple[float, str]:
        do_sat = compute_do_saturation(temp_c)
        if valid.get("temp") and valid.get("ph") and valid.get("tds") and valid.get("ntu") and ec_us_cm is not None and ntu is not None:
            row = pd.DataFrame([{
                "temp_c": temp_c,
                "ph": ph,
                "ec_us_cm": ec_us_cm,
                "turbidity_fnu": ntu,
                "hour_sin": h_sin,
                "hour_cos": h_cos,
                "do_sat_mg_l": do_sat,
            }])
            val = float(self.vdo_full["model"].predict(row[self.vdo_full["features"]])[0])
            return round(max(0.1, min(16.0, val)), 2), f"Virtual DO ({self.vdo_full['model_name']} 5-Sensor)"

        if valid.get("temp") and valid.get("ph"):
            row = pd.DataFrame([{
                "temp_c": temp_c,
                "ph": ph,
                "hour_sin": h_sin,
                "hour_cos": h_cos,
                "do_sat_mg_l": do_sat,
            }])
            val = float(self.vdo_pond["model"].predict(row[self.vdo_pond["features"]])[0])
            return round(max(0.1, min(16.0, val)), 2), "Virtual DO (8-Pond Fallback)"

        # Physical fallback if Temp/pH sensor is unplugged
        return round(max(0.1, do_sat * 0.78), 2), "Theoretical DO Fallback (Sensor Fault)"

    def _predict_ml_risk(self, temp_c: float, ph: float, ec_us_cm: Optional[float], ntu: Optional[float], vdo: float, h_sin: float, h_cos: float) -> int:
        row = pd.DataFrame([{
            "temp_c": temp_c,
            "ph": ph,
            "ec_us_cm": ec_us_cm if ec_us_cm is not None else np.nan,
            "turbidity_fnu": ntu if ntu is not None else np.nan,
            "do_mg_l": vdo,
            "hour_sin": h_sin,
            "hour_cos": h_cos,
        }])
        return int(self.risk_bundle["model"].predict(row[self.risk_bundle["features"]])[0])

    def _predict_forecast_2h(self, temp_c: float, ph: float, vdo: float, h_sin: float, h_cos: float) -> float:
        do_d1, do_d2, temp_d1, ph_d1 = 0.0, 0.0, 0.0, 0.0
        hist = list(self.history)
        if len(hist) >= 1:
            prev1 = hist[-1]
            if prev1.get("virtual_do") is not None:
                do_d1 = max(-2.5, min(2.5, vdo - float(prev1["virtual_do"])))
            if prev1.get("temp") is not None:
                temp_d1 = max(-3.0, min(3.0, temp_c - float(prev1["temp"])))
            if prev1.get("ph") is not None:
                ph_d1 = max(-1.0, min(1.0, ph - float(prev1["ph"])))
        if len(hist) >= 2:
            prev2 = hist[-2]
            if prev2.get("virtual_do") is not None:
                do_d2 = max(-3.5, min(3.5, vdo - float(prev2["virtual_do"])))

        row = pd.DataFrame([{
            "do_now": vdo,
            "do_delta_1h": do_d1,
            "do_delta_2h": do_d2,
            "temp_now": temp_c,
            "temp_delta_1h": temp_d1,
            "ph_now": ph,
            "ph_delta_1h": ph_d1,
            "hour_sin": h_sin,
            "hour_cos": h_cos,
        }])
        delta_pred = float(self.ew_bundle["model"].predict(row[self.ew_bundle["features"]])[0])
        if self.ew_bundle.get("predicts_delta", True):
            fc = vdo + delta_pred
        else:
            fc = delta_pred
        return round(max(0.1, min(16.0, fc)), 2)

    def _build_history_entry(self, pkt: Dict, sensor_height_cm: float) -> Optional[Dict]:
        try:
            faults, valid = check_sensor_faults(pkt)
            temp_c = float(pkt["temp"]) if valid["temp"] else 27.0
            ph = float(pkt["ph"]) if valid["ph"] else 7.5
            tds = float(pkt["tds"]) if valid["tds"] else None
            ntu = float(pkt["ntu"]) if valid["ntu"] else None
            ec = tds_to_ec(tds) if tds is not None else None
            dist = float(pkt["dist"]) if valid["dist"] else None
            lux = float(pkt["lux"]) if valid["lux"] else None
            depth = round(max(0.0, sensor_height_cm - dist), 1) if dist is not None else None

            dt = self._parse_ts(pkt.get("timestamp"))
            h_sin, h_cos = hour_sin_cos(dt)
            vdo, _ = self._predict_virtual_do(temp_c, ph, ec, ntu, h_sin, h_cos, valid)
            return {
                "timestamp": pkt.get("timestamp") or now_bd_iso(),
                "temp": round(temp_c, 2) if valid["temp"] else None,
                "ph": round(ph, 2) if valid["ph"] else None,
                "tds": round(tds, 1) if tds is not None else None,
                "ec": round(ec, 1) if ec is not None else None,
                "ntu": round(ntu, 1) if ntu is not None else None,
                "dist": round(dist, 1) if dist is not None else None,
                "water_depth_cm": depth,
                "lux": round(lux, 1) if lux is not None else None,
                "virtual_do": vdo,
                "source": pkt.get("source", "hardware"),
                "fault_count": len(faults),
            }
        except Exception:
            return None

    def analyze(
        self,
        packet: Dict,
        *,
        species_key: str = "tilapia",
        sensor_height_cm: float = 120.0,
        record_history: bool = True,
    ) -> Dict:
        """Run full AI + Hybrid Risk + Early-Warning inference on one sensor packet."""
        with self._lock:
            species = get_species_profile(species_key)
            faults, valid = check_sensor_faults(packet)

            temp_c = float(packet.get("temp")) if valid["temp"] else 27.0
            ph = float(packet.get("ph")) if valid["ph"] else 7.5
            tds = float(packet.get("tds")) if valid["tds"] else None
            ntu = float(packet.get("ntu")) if valid["ntu"] else None
            ec = tds_to_ec(tds) if tds is not None else None
            dist = float(packet.get("dist")) if valid["dist"] else None
            lux = float(packet.get("lux")) if valid["lux"] else None
            water_depth_cm = round(max(0.0, sensor_height_cm - dist), 1) if dist is not None else None

            ts_str = packet.get("timestamp") or now_bd_iso()
            dt = self._parse_ts(ts_str)
            h_sin, h_cos = hour_sin_cos(dt)

            virtual_do, do_model_used = self._predict_virtual_do(temp_c, ph, ec, ntu, h_sin, h_cos, valid)
            ml_risk = self._predict_ml_risk(temp_c, ph, ec, ntu, virtual_do, h_sin, h_cos)
            forecast_2h = self._predict_forecast_2h(temp_c, ph, virtual_do, h_sin, h_cos)

            risk_out = assess_risk(
                temp_c=temp_c,
                ph=ph,
                ec_us_cm=ec,
                ntu=ntu,
                virtual_do=virtual_do,
                forecast_2h=forecast_2h,
                water_depth_cm=water_depth_cm,
                lux=lux,
                valid=valid,
                faults=faults,
                species=species,
                ml_risk_level=ml_risk,
            )

            result = {
                "timestamp": ts_str,
                "source": packet.get("source", "esp32"),
                "species": species.key,
                "species_name": species.display_name,
                "sensors": {
                    "temp": round(float(packet["temp"]), 2) if valid["temp"] else None,
                    "ph": round(float(packet["ph"]), 2) if valid["ph"] else None,
                    "tds": round(tds, 1) if tds is not None else None,
                    "ec": round(ec, 1) if ec is not None else None,
                    "ntu": round(ntu, 1) if ntu is not None else None,
                    "dist": round(dist, 1) if dist is not None else None,
                    "water_depth_cm": water_depth_cm,
                    "lux": round(lux, 1) if lux is not None else None,
                    "raw_temp": packet.get("temp"),
                    "raw_dist": packet.get("dist"),
                    "raw_lux": packet.get("lux"),
                    "edge_do": packet.get("edge_do"),
                },
                "virtual_do": virtual_do,
                "do_saturation": round(compute_do_saturation(temp_c), 2),
                "do_source_model": do_model_used,
                "forecast_2h": forecast_2h,
                "faults": faults,
                "valid_flags": valid,
                **risk_out,
            }

            if record_history:
                self.history.append({
                    "timestamp": ts_str,
                    "temp": result["sensors"]["temp"],
                    "ph": result["sensors"]["ph"],
                    "tds": result["sensors"]["tds"],
                    "ec": result["sensors"]["ec"],
                    "ntu": result["sensors"]["ntu"],
                    "water_depth_cm": water_depth_cm,
                    "lux": result["sensors"]["lux"],
                    "virtual_do": virtual_do,
                    "forecast_2h": forecast_2h,
                    "risk_level": risk_out["risk_level"],
                    "source": result["source"],
                })

            return result

    def get_history_list(self, limit: int = 80) -> List[Dict]:
        with self._lock:
            return list(self.history)[-limit:]
