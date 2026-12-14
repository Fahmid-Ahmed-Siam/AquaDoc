"""FastAPI server coordinating Firebase telemetry, AquaDoc AI engine, Web GUI, and Telegram bot."""

from __future__ import annotations

import csv
import io
import threading
import time
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.config import PLOTS_DIR, STATIC_DIR, now_bd_iso
from src.firebase_client import FirebaseClient
from src.predictor import AquaDocEngine
from src.species_profiles import SPECIES_PROFILES, get_species_profile
from src.telegram_bot import AquaDocTelegramBot


class ManualInput(BaseModel):
    temp: float = 28.0
    ph: float = 7.5
    tds: float = 280.0
    ntu: float = 15.0
    dist: float = 25.0
    lux: float = 15000.0
    notify_telegram: bool = False


class SettingsUpdate(BaseModel):
    species: Optional[str] = None
    sensor_height_cm: Optional[float] = None
    alert_cooldown_sec: Optional[int] = None
    pond_name: Optional[str] = None


def build_sim_packet(scenario: str) -> Dict[str, Any]:
    """Build hardware-accurate Arduino/ESP32 JSON packets matching arduino_project_final.ino."""
    ts = now_bd_iso()
    scenarios = {
        "normal": {"temp": 27.6, "dist": 24.0, "turbV": 4.08, "ntu": 14.0, "tds": 265.0, "ph": 7.65, "phV": 2.38, "lux": 16500.0},
        "stress": {"temp": 33.4, "dist": 48.0, "turbV": 3.85, "ntu": 82.0, "tds": 890.0, "ph": 6.22, "phV": 2.64, "lux": 42000.0},
        "high_risk": {"temp": 35.8, "dist": 85.0, "turbV": 3.30, "ntu": 210.0, "tds": 1680.0, "ph": 5.55, "phV": 2.76, "lux": 62000.0},
        "early_warning": {"temp": 31.8, "dist": 30.0, "turbV": 3.92, "ntu": 52.0, "tds": 540.0, "ph": 6.42, "phV": 2.60, "lux": 1800.0},
        "sensor_fault": {"temp": -127.0, "dist": -1.0, "turbV": 4.10, "ntu": 12.0, "tds": 260.0, "ph": 7.50, "phV": 2.41, "lux": -1.0},
    }
    if scenario not in scenarios:
        raise ValueError(f"Unknown scenario: {scenario}")
    pkt = dict(scenarios[scenario])
    pkt["timestamp"] = ts
    pkt["source"] = f"sim_{scenario}"
    return pkt


class AquaDocRuntime:
    def __init__(self) -> None:
        self.engine = AquaDocEngine()
        self.firebase = FirebaseClient()
        self.settings: Dict[str, Any] = {}
        self.latest_packet: Optional[Dict] = None
        self.latest_analysis: Optional[Dict] = None
        self.alerts: List[Dict] = []
        self._last_processed_key: Optional[str] = None
        self._state_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._poll_thread: Optional[threading.Thread] = None

        self.bot = AquaDocTelegramBot(
            get_state_fn=self.get_public_state,
            update_settings_fn=self.update_settings,
            manual_predict_fn=self.run_manual_predict,
        )

    def startup(self) -> None:
        self.settings = self.firebase.get_settings()
        if not self.firebase._get("settings"):
            self.firebase.update_settings(self.settings)

        hist = self.firebase.get_history(limit=120)
        if hist:
            self.engine.seed_history(hist, float(self.settings.get("sensor_height_cm", 120.0)))

        self.alerts = self.firebase.get_alerts(limit=40)
        latest = self.firebase.get_latest()
        if latest:
            self._process_incoming_packet(latest, send_notifications=False, save_remote=True)

        self.bot.start_background()
        self._stop_event.clear()
        self._poll_thread = threading.Thread(target=self._firebase_poll_loop, daemon=True, name="FirebasePoller")
        self._poll_thread.start()

    def shutdown(self) -> None:
        self._stop_event.set()
        self.bot.stop()

    def _packet_key(self, pkt: Dict) -> str:
        return f"{pkt.get('timestamp')}|{pkt.get('temp')}|{pkt.get('ph')}|{pkt.get('tds')}|{pkt.get('ntu')}|{pkt.get('dist')}|{pkt.get('lux')}"

    def _process_incoming_packet(self, pkt: Dict, *, send_notifications: bool = True, save_remote: bool = True) -> Dict:
        with self._state_lock:
            key = self._packet_key(pkt)
            if key == self._last_processed_key and self.latest_analysis is not None:
                return self.latest_analysis

            analysis = self.engine.analyze(
                pkt,
                species_key=self.settings.get("species", "tilapia"),
                sensor_height_cm=float(self.settings.get("sensor_height_cm", 120.0)),
                record_history=True,
            )
            self.latest_packet = pkt
            self.latest_analysis = analysis
            self._last_processed_key = key

        if save_remote:
            self.firebase.save_analysis(analysis)

        is_alert = analysis["risk_score"] >= 1 or analysis["early_warning"] or analysis["has_faults"]
        if is_alert and send_notifications:
            alert_item = {
                "timestamp": analysis["timestamp"],
                "risk_level": analysis["risk_level"],
                "virtual_do": analysis["virtual_do"],
                "forecast_2h": analysis["forecast_2h"],
                "species": analysis["species"],
                "causes": analysis["causes"][:3],
                "advisories": analysis["advisories"][:2],
                "source": analysis["source"],
            }
            self.firebase.push_alert(alert_item)
            with self._state_lock:
                self.alerts.insert(0, alert_item)
                self.alerts = self.alerts[:40]
            self.bot.maybe_send_alert(analysis, self.settings)

        return analysis

    def _firebase_poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                latest = self.firebase.get_latest()
                if latest and self._packet_key(latest) != self._last_processed_key:
                    self._process_incoming_packet(latest, send_notifications=True, save_remote=True)
            except Exception:
                pass
            self._stop_event.wait(3.0)

    def update_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        with self._state_lock:
            updated = self.firebase.update_settings(patch)
            self.settings = updated
            if self.latest_packet is not None:
                self.latest_analysis = self.engine.analyze(
                    self.latest_packet,
                    species_key=updated.get("species", "tilapia"),
                    sensor_height_cm=float(updated.get("sensor_height_cm", 120.0)),
                    record_history=False,
                )
                self.firebase.save_analysis(self.latest_analysis)
        return updated

    def run_manual_predict(self, data: Dict[str, Any]) -> Dict[str, Any]:
        pkt = {
            "temp": data.get("temp", 28.0),
            "ph": data.get("ph", 7.5),
            "tds": data.get("tds", 280.0),
            "ntu": data.get("ntu", 15.0),
            "dist": data.get("dist", 25.0),
            "lux": data.get("lux", 15000.0),
            "timestamp": now_bd_iso(),
            "source": data.get("source", "manual_gui"),
        }
        analysis = self.engine.analyze(
            pkt,
            species_key=self.settings.get("species", "tilapia"),
            sensor_height_cm=float(self.settings.get("sensor_height_cm", 120.0)),
            record_history=False,
        )
        if data.get("notify_telegram"):
            self.bot.maybe_send_alert(analysis, self.settings, force=True)
        return analysis

    def simulate_scenario(self, scenario: str) -> Dict[str, Any]:
        pkt = build_sim_packet(scenario)
        self.firebase.push_sensor_packet(pkt, record_history=True)
        analysis = self._process_incoming_packet(pkt, send_notifications=True, save_remote=True)
        return analysis

    def get_public_state(self) -> Dict[str, Any]:
        with self._state_lock:
            return {
                "latest_packet": self.latest_packet,
                "analysis": self.latest_analysis,
                "settings": self.settings,
                "species_list": [
                    {"key": k, "name": v.display_name, "profile": v.to_dict()}
                    for k, v in SPECIES_PROFILES.items()
                ],
                "history": self.engine.get_history_list(80),
                "alerts": self.alerts[:25],
                "firebase": {
                    "enabled": self.firebase.enabled,
                    "error": self.firebase.last_error,
                },
                "telegram": {
                    "online": self.bot.online,
                    "username": self.bot.bot_username,
                    "registered_chats": len(self.settings.get("telegram_chats") or []),
                    "error": self.bot.last_error,
                },
                "research": {
                    "metrics": self.engine.metrics,
                    "fl": self.engine.fl_results,
                },
            }


runtime = AquaDocRuntime()


@asynccontextmanager
async def lifespan(_: FastAPI):
    runtime.startup()
    yield
    runtime.shutdown()


app = FastAPI(title="AquaDoc Smart Pond Dashboard", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/plots", StaticFiles(directory=str(PLOTS_DIR)), name="plots")


@app.get("/")
def serve_home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/state")
def api_state():
    return runtime.get_public_state()


@app.post("/api/manual_predict")
def api_manual_predict(payload: ManualInput):
    return runtime.run_manual_predict(payload.model_dump())


@app.post("/api/settings")
def api_settings(payload: SettingsUpdate):
    patch = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "species" in patch:
        patch["species"] = get_species_profile(patch["species"]).key
    updated = runtime.update_settings(patch)
    return {"settings": updated, "analysis": runtime.latest_analysis}


@app.post("/api/simulate/{scenario}")
def api_simulate(scenario: str):
    try:
        analysis = runtime.simulate_scenario(scenario)
        return {"ok": True, "analysis": analysis}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/telegram/test")
def api_telegram_test():
    chats = runtime.settings.get("telegram_chats") or []
    if not chats:
        return {
            "ok": False,
            "message": f"Open @{runtime.bot.bot_username or 'aquadocjssz_bot'} in Telegram and send /start first so your Chat ID registers automatically.",
        }
    target = runtime.latest_analysis or runtime.run_manual_predict({"temp": 27.8, "ph": 7.5, "tds": 275.0, "ntu": 14.0})
    sent = runtime.bot.maybe_send_alert(target, runtime.settings, force=True)
    return {"ok": sent, "chats": len(chats)}


@app.get("/api/research")
def api_research():
    return {
        "metrics": runtime.engine.metrics,
        "fl": runtime.engine.fl_results,
    }


@app.get("/api/export_csv")
def api_export_csv():
    rows = runtime.engine.get_history_list(240)
    buf = io.StringIO()
    cols = ["timestamp", "source", "temp", "ph", "tds", "ec", "ntu", "water_depth_cm", "lux", "virtual_do", "forecast_2h", "risk_level"]
    writer = csv.DictWriter(buf, fieldnames=cols)
    writer.writeheader()
    for r in rows:
        writer.writerow({c: r.get(c, "") for c in cols})
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=aquadoc_history.csv"},
    )
