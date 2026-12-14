"""Standalone ESP32-CAM simulator pushing exact hardware JSON packets to Firebase RTDB."""

from __future__ import annotations

import argparse
import random
import time

from src.config import now_bd_iso
from src.firebase_client import FirebaseClient


SCENARIOS = ["normal", "normal", "stress", "early_warning", "high_risk"]


def make_packet(scenario: str, jitter: bool = True) -> dict:
    base = {
        "normal": {"temp": 27.6, "dist": 24.0, "ntu": 14.0, "tds": 265.0, "ph": 7.65, "lux": 16500.0},
        "stress": {"temp": 33.4, "dist": 48.0, "ntu": 82.0, "tds": 890.0, "ph": 6.22, "lux": 42000.0},
        "high_risk": {"temp": 35.8, "dist": 85.0, "ntu": 210.0, "tds": 1680.0, "ph": 5.55, "lux": 62000.0},
        "early_warning": {"temp": 31.8, "dist": 30.0, "ntu": 52.0, "tds": 540.0, "ph": 6.42, "lux": 1800.0},
        "sensor_fault": {"temp": -127.0, "dist": -1.0, "ntu": 12.0, "tds": 260.0, "ph": 7.50, "lux": -1.0},
    }[scenario]
    pkt = dict(base)
    if jitter and scenario != "sensor_fault":
        pkt["temp"] = round(pkt["temp"] + random.uniform(-0.25, 0.25), 2)
        pkt["ph"] = round(pkt["ph"] + random.uniform(-0.06, 0.06), 2)
        pkt["tds"] = round(max(0.0, pkt["tds"] + random.uniform(-8.0, 8.0)), 1)
        pkt["ntu"] = round(max(0.0, pkt["ntu"] + random.uniform(-2.0, 2.0)), 1)
        pkt["lux"] = round(max(0.0, pkt["lux"] + random.uniform(-300.0, 300.0)), 1)
    pkt["turbV"] = round(max(2.5, min(4.2, 4.15 - pkt["ntu"] / 1500.0)), 2)
    pkt["phV"] = round(2.50 - (pkt["ph"] - 7.0) * 0.18, 2)
    pkt["timestamp"] = now_bd_iso()
    pkt["source"] = f"esp32_sim_{scenario}"
    return pkt


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate ESP32-CAM pond telemetry uploads to Firebase")
    parser.add_argument("--scenario", default="cycle", choices=["cycle", "normal", "stress", "high_risk", "early_warning", "sensor_fault"])
    parser.add_argument("--interval", type=float, default=5.0, help="Seconds between uploads")
    parser.add_argument("--count", type=int, default=0, help="Number of packets (0 = infinite)")
    args = parser.parse_args()

    fb = FirebaseClient()
    if not fb.enabled:
        raise RuntimeError("FIREBASE_DB_URL is not configured in .env")

    i = 0
    print(f"Streaming simulated ESP32 packets -> {fb.db_url}/ponds/{fb.pond_id}/latest.json")
    while args.count == 0 or i < args.count:
        scen = SCENARIOS[i % len(SCENARIOS)] if args.scenario == "cycle" else args.scenario
        pkt = make_packet(scen)
        ok = fb.push_sensor_packet(pkt, record_history=True)
        print(f"[{i+1}] {scen} | T={pkt['temp']} pH={pkt['ph']} TDS={pkt['tds']} NTU={pkt['ntu']} | Firebase={ok}")
        i += 1
        if args.count == 0 or i < args.count:
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
