"""Sensor fault checking, species-aware rules, hybrid ML merge, and farmer advisories."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from src.config import HARDWARE_FAULT_BOUNDS
from src.species_profiles import SpeciesProfile

RISK_LABELS = {0: "Healthy", 1: "Stress", 2: "High Risk"}


def check_sensor_faults(packet: Dict) -> Tuple[List[str], Dict[str, bool]]:
    """Inspect incoming Arduino/ESP32 fields for unplugged sentinels or out-of-range faults."""
    faults: List[str] = []
    valid = {
        "temp": True,
        "ph": True,
        "ntu": True,
        "tds": True,
        "dist": True,
        "lux": True,
    }

    temp = packet.get("temp")
    b_t = HARDWARE_FAULT_BOUNDS["temp"]
    if temp is None or float(temp) == b_t["sentinel"] or float(temp) < b_t["min"] or float(temp) > b_t["max"]:
        valid["temp"] = False
        faults.append(f"DS18B20 Temperature fault ({temp} °C): probe disconnected or out of range [5–45 °C].")

    ph = packet.get("ph")
    b_ph = HARDWARE_FAULT_BOUNDS["ph"]
    if ph is None or float(ph) < b_ph["min"] or float(ph) > b_ph["max"]:
        valid["ph"] = False
        faults.append(f"pH probe fault ({ph}): check PH-4502C BNC cable or buffer calibration.")

    ntu = packet.get("ntu")
    b_n = HARDWARE_FAULT_BOUNDS["ntu"]
    if ntu is None or float(ntu) < b_n["min"] or float(ntu) > b_n["max"]:
        valid["ntu"] = False
        faults.append(f"Turbidity sensor fault ({ntu} NTU): voltage out of bounds.")

    tds = packet.get("tds")
    b_tds = HARDWARE_FAULT_BOUNDS["tds"]
    if tds is None or float(tds) < b_tds["min"] or float(tds) > b_tds["max"]:
        valid["tds"] = False
        faults.append(f"TDS sensor fault ({tds} ppm): probe out of range [0–5000 ppm].")

    dist = packet.get("dist")
    b_d = HARDWARE_FAULT_BOUNDS["dist"]
    if dist is None or float(dist) == b_d["unplugged"] or float(dist) < b_d["min"] or float(dist) > b_d["max"]:
        valid["dist"] = False
        faults.append(f"HC-SR04 Ultrasonic no-echo/unplugged (dist={dist} cm): water depth unavailable.")

    lux = packet.get("lux")
    b_l = HARDWARE_FAULT_BOUNDS["lux"]
    if lux is None or float(lux) == b_l["unplugged"] or float(lux) < b_l["min"]:
        valid["lux"] = False
        faults.append(f"BH1750 Light sensor not detected (lux={lux}).")

    return faults, valid


def assess_risk(
    *,
    temp_c: float,
    ph: float,
    ec_us_cm: Optional[float],
    ntu: Optional[float],
    virtual_do: float,
    forecast_2h: float,
    water_depth_cm: Optional[float],
    lux: Optional[float],
    valid: Dict[str, bool],
    faults: List[str],
    species: SpeciesProfile,
    ml_risk_level: Optional[int] = None,
) -> Dict:
    """Combine physiological species rules + ML classifier + early warning into final decision & advisories."""
    rule_level = 0
    reasons: List[str] = []
    actions: List[str] = []

    # 1. Dissolved Oxygen check (primary life-support check)
    if virtual_do < species.do_min_stress:
        rule_level = max(rule_level, 2)
        reasons.append(f"Critical Virtual DO ({virtual_do:.2f} mg/L < {species.do_min_stress:.1f} mg/L)")
        actions.append("Start maximum aeration immediately, stop all feeding, and run 20-30% fresh water exchange.")
    elif virtual_do < species.do_min_healthy:
        rule_level = max(rule_level, 1)
        reasons.append(f"Low Virtual DO ({virtual_do:.2f} mg/L < {species.do_min_healthy:.1f} mg/L)")
        actions.append("Turn on pond aerator, pause afternoon/evening feeding, and monitor DO trend.")

    # 2. Early-Warning DO depletion forecast
    early_warning = False
    if forecast_2h < species.do_min_stress and virtual_do >= species.do_min_stress:
        early_warning = True
        rule_level = max(rule_level, 1)
        reasons.append(f"Early Warning: DO projected to drop to {forecast_2h:.2f} mg/L within 2h")
        actions.append("Pre-run aerator before oxygen dips critically and reduce today's feed ration.")
    elif forecast_2h < species.do_min_healthy and (virtual_do - forecast_2h) >= 0.4:
        early_warning = True
        rule_level = max(rule_level, 1)
        reasons.append(f"Early Warning: rapid DO decline (2h forecast {forecast_2h:.2f} mg/L)")
        actions.append("Prepare aeration and check organic load / algal respiration.")

    # 3. Temperature check (only if DS18B20 valid)
    if valid.get("temp", False):
        if temp_c < species.temp_stress[0] or temp_c > species.temp_stress[1]:
            rule_level = max(rule_level, 2)
            reasons.append(f"Extreme water temperature ({temp_c:.1f} °C)")
            actions.append("Stop feeding; add cool deep groundwater or provide pond shading.")
        elif temp_c < species.temp_opt[0] or temp_c > species.temp_opt[1]:
            rule_level = max(rule_level, 1)
            reasons.append(f"Sub-optimal temperature ({temp_c:.1f} °C; optimal {species.temp_opt[0]}–{species.temp_opt[1]} °C)")
            actions.append("Adjust feeding quantity to temperature tolerance.")

    # 4. pH check
    if valid.get("ph", False):
        if ph < species.ph_stress[0] or ph > species.ph_stress[1]:
            rule_level = max(rule_level, 2)
            reasons.append(f"Dangerous pH ({ph:.2f}; safe {species.ph_stress[0]}–{species.ph_stress[1]})")
            actions.append("Perform partial water exchange; apply agricultural lime (CaCO3) if acidic or organic buffer if high.")
        elif ph < species.ph_opt[0] or ph > species.ph_opt[1]:
            rule_level = max(rule_level, 1)
            reasons.append(f"Borderline pH ({ph:.2f}; optimal {species.ph_opt[0]}–{species.ph_opt[1]})")
            actions.append("Check pH again at dawn/afternoon and stabilize alkalinity if drift continues.")

    # 5. TDS / EC check
    if valid.get("tds", False) and ec_us_cm is not None:
        if ec_us_cm > species.ec_max_stress:
            rule_level = max(rule_level, 2)
            reasons.append(f"Excessive salinity / EC ({ec_us_cm:.0f} µS/cm)")
            actions.append("Dilute pond immediately with fresh water source.")
        elif ec_us_cm > species.ec_max_healthy:
            rule_level = max(rule_level, 1)
            reasons.append(f"Elevated EC ({ec_us_cm:.0f} µS/cm)")
            actions.append("Monitor dissolved solids buildup and avoid excess feed/fertilizer.")

    # 6. Turbidity check
    if valid.get("ntu", False) and ntu is not None:
        if ntu > species.turb_max_stress:
            rule_level = max(rule_level, 2)
            reasons.append(f"Severe turbidity ({ntu:.0f} NTU)")
            actions.append("Settle suspended solids, stop bottom disturbance/overfeeding, and flush muddy runoff.")
        elif ntu > species.turb_max_healthy:
            rule_level = max(rule_level, 1)
            reasons.append(f"High turbidity ({ntu:.0f} NTU)")
            actions.append("Inspect water color/plankton bloom density and reduce excess organic waste.")

    # 7. Water Depth check (Ultrasonic HC-SR04)
    if valid.get("dist", False) and water_depth_cm is not None:
        if water_depth_cm < species.min_depth_cm * 0.65:
            rule_level = max(rule_level, 2)
            reasons.append(f"Critically low pond water level ({water_depth_cm:.1f} cm < {species.min_depth_cm:.0f} cm)")
            actions.append("Refill pond immediately to restore thermal buffer and oxygen volume.")
        elif water_depth_cm < species.min_depth_cm:
            rule_level = max(rule_level, 1)
            reasons.append(f"Low water depth ({water_depth_cm:.1f} cm; recommended >= {species.min_depth_cm:.0f} cm)")
            actions.append("Schedule water top-up to maintain safe water depth.")

    # 8. Solar Light + Heat Stress Advisory (BH1750)
    if valid.get("lux", False) and lux is not None and valid.get("temp", False):
        if lux > 55000.0 and temp_c > species.temp_opt[1]:
            actions.append(f"Intense sunlight ({lux:.0f} lux) + warm water: monitor afternoon pH/DO spikes and consider partial shade.")

    # 9. Merge with ML risk classifier (worst-case wins, only if core sensors valid)
    final_level = rule_level
    if ml_risk_level is not None and valid.get("temp", False) and valid.get("ph", False):
        final_level = max(rule_level, int(ml_risk_level))

    # Sensor fault advisory
    if not valid.get("temp", False) or not valid.get("ph", False):
        actions.append("Repair disconnected Temp/pH sensor wiring before relying on automated decisions.")

    if final_level == 0 and not reasons:
        reasons.append(f"All active parameters within optimal range for {species.display_name}.")
        actions.append("Pond conditions healthy. Continue regular feeding and scheduled monitoring.")

    # Deduplicate while preserving order
    dedup_actions = list(dict.fromkeys(actions))
    dedup_reasons = list(dict.fromkeys(reasons))

    return {
        "risk_score": final_level,
        "risk_level": RISK_LABELS.get(final_level, "Stress"),
        "rule_risk_score": rule_level,
        "ml_risk_score": ml_risk_level,
        "early_warning": early_warning,
        "causes": dedup_reasons,
        "advisories": dedup_actions,
        "has_faults": len(faults) > 0,
    }
