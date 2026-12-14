"""Firebase Realtime Database REST client for AquaDoc telemetry, analysis, settings, and alerts."""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

import requests

from src.config import DEFAULT_POND_ID, DEFAULT_SETTINGS, FIREBASE_DB_URL


class FirebaseClient:
    """Thread-safe REST wrapper around Firebase RTDB with safe defaults on transient network errors."""

    def __init__(self, db_url: str = FIREBASE_DB_URL, pond_id: str = DEFAULT_POND_ID) -> None:
        self.db_url = db_url.rstrip("/")
        self.pond_id = pond_id
        self.enabled = bool(self.db_url)
        self.session = requests.Session()
        self.last_error: Optional[str] = None
        self._cached_settings: Dict[str, Any] = copy.deepcopy(DEFAULT_SETTINGS)

    def _url(self, subpath: str) -> str:
        subpath = subpath.lstrip("/")
        return f"{self.db_url}/ponds/{self.pond_id}/{subpath}.json"

    def _get(self, subpath: str, params: Optional[Dict] = None) -> Any:
        if not self.enabled:
            return None
        try:
            r = self.session.get(self._url(subpath), params=params, timeout=8)
            if r.status_code == 200:
                self.last_error = None
                return r.json()
            self.last_error = f"Firebase GET {subpath} HTTP {r.status_code}"
        except Exception as exc:
            self.last_error = f"Firebase GET {subpath}: {type(exc).__name__}"
        return None

    def _put(self, subpath: str, payload: Any) -> bool:
        if not self.enabled:
            return False
        try:
            r = self.session.put(self._url(subpath), json=payload, timeout=8)
            if r.status_code == 200:
                self.last_error = None
                return True
            self.last_error = f"Firebase PUT {subpath} HTTP {r.status_code}"
        except Exception as exc:
            self.last_error = f"Firebase PUT {subpath}: {type(exc).__name__}"
        return False

    def _post(self, subpath: str, payload: Any) -> bool:
        if not self.enabled:
            return False
        try:
            r = self.session.post(self._url(subpath), json=payload, timeout=8)
            if r.status_code == 200:
                self.last_error = None
                return True
            self.last_error = f"Firebase POST {subpath} HTTP {r.status_code}"
        except Exception as exc:
            self.last_error = f"Firebase POST {subpath}: {type(exc).__name__}"
        return False

    def get_latest(self) -> Optional[Dict]:
        data = self._get("latest")
        return data if isinstance(data, dict) else None

    def push_sensor_packet(self, packet: Dict, record_history: bool = True) -> bool:
        ok = self._put("latest", packet)
        if record_history:
            self._post("history", packet)
        return ok

    def save_analysis(self, analysis: Dict) -> bool:
        return self._put("analysis", analysis)

    def get_analysis(self) -> Optional[Dict]:
        data = self._get("analysis")
        return data if isinstance(data, dict) else None

    def get_history(self, limit: int = 120) -> List[Dict]:
        data = self._get("history")
        if not isinstance(data, dict):
            return []
        items = [v for v in data.values() if isinstance(v, dict)]
        items.sort(key=lambda x: str(x.get("timestamp", "")))
        return items[-limit:]

    def push_alert(self, alert: Dict) -> bool:
        return self._post("alerts", alert)

    def get_alerts(self, limit: int = 40) -> List[Dict]:
        data = self._get("alerts")
        if not isinstance(data, dict):
            return []
        items = [v for v in data.values() if isinstance(v, dict)]
        items.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
        return items[:limit]

    def get_settings(self) -> Dict[str, Any]:
        data = self._get("settings")
        if isinstance(data, dict):
            merged = copy.deepcopy(DEFAULT_SETTINGS)
            merged.update(data)
            if not isinstance(merged.get("telegram_chats"), list):
                merged["telegram_chats"] = []
            self._cached_settings = merged
            return merged
        return copy.deepcopy(self._cached_settings)

    def update_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        current = self.get_settings()
        current.update(patch)
        self._cached_settings = current
        self._put("settings", current)
        return current
