"""Interactive, visual Telegram bot synced with Firebase & AquaDoc Web GUI."""

from __future__ import annotations

import html
import json
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

import requests

from src.bot_visuals import render_live_chart, render_welcome_banner
from src.config import PLOTS_DIR, TELEGRAM_BOT_TOKEN
from src.species_profiles import SPECIES_PROFILES, get_species_profile

QUICK_PREDICT_PRESETS = {
    "optimal": ("Optimal Pond", {"temp": 27.5, "ph": 7.6, "tds": 260.0, "ntu": 14.0, "dist": 22.0, "lux": 16000.0}),
    "stress": ("Afternoon Heat Stress", {"temp": 33.4, "ph": 6.2, "tds": 880.0, "ntu": 80.0, "dist": 48.0, "lux": 45000.0}),
    "crisis": ("Dawn Low-DO Crisis", {"temp": 35.5, "ph": 5.6, "tds": 1650.0, "ntu": 210.0, "dist": 85.0, "lux": 1200.0}),
    "fault": ("Sensor Fault (-127°C)", {"temp": -127.0, "ph": 7.5, "tds": 260.0, "ntu": 12.0, "dist": -1.0, "lux": -1.0}),
}


def _do_gauge(vdo: float) -> str:
    """Visual 10-block oxygen bar."""
    filled = max(0, min(10, int(round(vdo))))
    block = "🟩" if vdo >= 5.0 else ("🟨" if vdo >= 3.0 else "🟥")
    return f"{block * filled}{'⬜' * (10 - filled)}"


class AquaDocTelegramBot:
    """Background Telegram bot with interactive inline UI, live charts, and automatic alerts."""

    def __init__(
        self,
        *,
        token: str = TELEGRAM_BOT_TOKEN,
        get_state_fn: Callable[[], Dict],
        update_settings_fn: Callable[[Dict], Dict],
        manual_predict_fn: Callable[[Dict], Dict],
    ) -> None:
        self.token = token.strip()
        self.base_url = f"https://api.telegram.org/bot{self.token}" if self.token else ""
        self.get_state_fn = get_state_fn
        self.update_settings_fn = update_settings_fn
        self.manual_predict_fn = manual_predict_fn

        self.bot_username: Optional[str] = None
        self.online: bool = False
        self.last_error: Optional[str] = None

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._offset: int = 0
        self._alert_lock = threading.Lock()
        self._last_alert_ts: float = 0.0
        self._last_alert_risk: int = 0

    def verify_bot(self) -> bool:
        if not self.token:
            self.online = False
            self.last_error = "TELEGRAM_BOT_TOKEN missing"
            return False
        try:
            r = requests.get(f"{self.base_url}/getMe", timeout=8)
            j = r.json()
            if r.status_code == 200 and j.get("ok"):
                self.bot_username = j["result"].get("username")
                self.online = True
                self.last_error = None
                self._register_bot_commands()
                return True
            self.last_error = j.get("description", f"HTTP {r.status_code}")
        except Exception as exc:
            self.last_error = type(exc).__name__
        self.online = False
        return False

    def _register_bot_commands(self) -> None:
        """Populate native Telegram '/' command menu."""
        commands = [
            {"command": "start", "description": "Open AquaDoc main dashboard"},
            {"command": "status", "description": "Live pond readings & Virtual DO"},
            {"command": "chart", "description": "Send live telemetry chart image"},
            {"command": "species", "description": "Switch active Bangladesh fish species"},
            {"command": "predict", "description": "Test custom values (temp ph tds ntu)"},
            {"command": "trends", "description": "Recent DO & temperature summary"},
            {"command": "fl", "description": "8-Pond Federated Learning chart & metrics"},
            {"command": "help", "description": "Show command guide"},
        ]
        try:
            requests.post(f"{self.base_url}/setMyCommands", json={"commands": commands}, timeout=8)
        except Exception:
            pass

    def start_background(self) -> None:
        if not self.token or (self._thread and self._thread.is_alive()):
            return
        self.verify_bot()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True, name="AquaDocTelegram")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    # ---------- Inline Keyboards ----------

    @staticmethod
    def _main_keyboard() -> Dict:
        return {
            "inline_keyboard": [
                [
                    {"text": "🔄 Live Status", "callback_data": "act:status"},
                    {"text": "📊 Live Chart", "callback_data": "act:chart"},
                ],
                [
                    {"text": "🐟 Change Species", "callback_data": "act:species_menu"},
                    {"text": "🧪 Quick Predict", "callback_data": "act:predict_menu"},
                ],
                [
                    {"text": "📈 Trends", "callback_data": "act:trends"},
                    {"text": "🧠 FL Benchmark", "callback_data": "act:fl"},
                ],
            ]
        }

    @staticmethod
    def _species_keyboard(active_key: str) -> Dict:
        rows = []
        items = list(SPECIES_PROFILES.items())
        for i in range(0, len(items), 2):
            row = []
            for key, prof in items[i : i + 2]:
                short_name = prof.display_name.split("(")[0].strip()
                prefix = "✅ " if key == active_key else "🐟 "
                row.append({"text": f"{prefix}{short_name}", "callback_data": f"sp:{key}"})
            rows.append(row)
        rows.append([{"text": "⬅️ Back to Status", "callback_data": "act:status"}])
        return {"inline_keyboard": rows}

    @staticmethod
    def _predict_keyboard() -> Dict:
        return {
            "inline_keyboard": [
                [
                    {"text": "🟢 Optimal Pond", "callback_data": "pre:optimal"},
                    {"text": "🟡 Heat Stress", "callback_data": "pre:stress"},
                ],
                [
                    {"text": "🔴 Low-DO Crisis", "callback_data": "pre:crisis"},
                    {"text": "⚠️ Sensor Fault", "callback_data": "pre:fault"},
                ],
                [{"text": "⬅️ Back to Status", "callback_data": "act:status"}],
            ]
        }

    # ---------- Transport Helpers ----------

    def send_message(self, chat_id: int | str, text: str, reply_markup: Optional[Dict] = None) -> bool:
        if not self.token:
            return False
        payload: Dict = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            r = requests.post(f"{self.base_url}/sendMessage", json=payload, timeout=10)
            if r.status_code == 200 and r.json().get("ok", False):
                return True
            # Fallback to plain text if Telegram rejects any HTML tag
            payload.pop("parse_mode", None)
            r2 = requests.post(f"{self.base_url}/sendMessage", json=payload, timeout=10)
            return r2.status_code == 200 and r2.json().get("ok", False)
        except Exception:
            return False

    def send_photo(self, chat_id: int | str, photo_bytes: bytes, caption: str = "", reply_markup: Optional[Dict] = None) -> bool:
        if not self.token:
            return False
        # Telegram photo caption limit is 1024 chars
        cap = caption[:1000]
        data: Dict = {"chat_id": str(chat_id), "caption": cap, "parse_mode": "HTML"}
        if reply_markup:
            data["reply_markup"] = json.dumps(reply_markup)
        try:
            r = requests.post(
                f"{self.base_url}/sendPhoto",
                data=data,
                files={"photo": ("aquadoc.png", photo_bytes, "image/png")},
                timeout=20,
            )
            if r.status_code == 200 and r.json().get("ok", False):
                return True
            data.pop("parse_mode", None)
            r2 = requests.post(
                f"{self.base_url}/sendPhoto",
                data=data,
                files={"photo": ("aquadoc.png", photo_bytes, "image/png")},
                timeout=20,
            )
            return r2.status_code == 200 and r2.json().get("ok", False)
        except Exception:
            return False

    def _answer_callback(self, callback_id: str, text: str = "") -> None:
        try:
            requests.post(
                f"{self.base_url}/answerCallbackQuery",
                json={"callback_query_id": callback_id, "text": text},
                timeout=6,
            )
        except Exception:
            pass

    def _register_chat(self, chat_id: int) -> None:
        state = self.get_state_fn()
        chats: List[int] = list(state.get("settings", {}).get("telegram_chats") or [])
        if chat_id not in chats:
            chats.append(chat_id)
            self.update_settings_fn({"telegram_chats": chats})

    # ---------- Formatting ----------

    def _format_status(self, analysis: Optional[Dict], species_name: str, header_prefix: str = "") -> str:
        if not analysis:
            return (
                f"🌊 <b>AquaDoc Live Monitor</b>\n"
                f"🐟 Species: <b>{html.escape(str(species_name))}</b>\n"
                f"⏳ Waiting for sensor readings from Firebase/ESP32..."
            )

        s = analysis.get("sensors", {})
        risk_lbl = str(analysis.get("risk_level", "Unknown"))
        icon = {"Healthy": "🟢", "Stress": "🟡", "High Risk": "🔴"}.get(risk_lbl, "ℹ️")
        vdo = float(analysis.get("virtual_do", 0.0))
        fc2 = analysis.get("forecast_2h", "--")
        ew = "⚠️ Dropping" if analysis.get("early_warning") else "✅ Stable"

        causes = "\n".join(f"  • {html.escape(str(c))}" for c in analysis.get("causes", [])[:3])
        adv = "\n".join(f"  👉 {html.escape(str(a))}" for a in analysis.get("advisories", [])[:3])
        faults = analysis.get("faults") or []
        fault_block = ""
        if faults:
            fault_lines = "\n".join(f"  ⚠️ {html.escape(str(f))}" for f in faults[:3])
            fault_block = f"\n\n🛠 <b>Sensor Faults</b>\n{fault_lines}"

        title = f"{header_prefix}{icon} <b>AQUADOC • {html.escape(risk_lbl.upper())}</b>"
        return (
            f"{title}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🐟 <b>{html.escape(str(analysis.get('species_name', species_name)))}</b>\n"
            f"🕒 <code>{html.escape(str(analysis.get('timestamp', ''))[:19].replace('T', ' '))}</code>\n\n"
            f"🫧 <b>Virtual DO:</b> <code>{vdo:.2f} mg/L</code>\n"
            f"{_do_gauge(vdo)}\n"
            f"🔮 <b>2h Forecast:</b> <code>{fc2} mg/L</code>  ({ew})\n\n"
            f"🌡 Temp: <code>{s.get('temp')} °C</code>   |   🧪 pH: <code>{s.get('ph')}</code>\n"
            f"⚡ TDS: <code>{s.get('tds')} ppm</code>   |   🌫 Turb: <code>{s.get('ntu')} NTU</code>\n"
            f"📏 Depth: <code>{s.get('water_depth_cm')} cm</code>   |   ☀️ Light: <code>{s.get('lux')} lx</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📋 <b>Diagnosis</b>\n{causes}\n\n"
            f"💡 <b>Recommended Action</b>\n{adv}{fault_block}"
        )

    # ---------- High-Level Actions (Shared by Commands & Inline Buttons) ----------

    def _send_welcome(self, chat_id: int) -> None:
        self._register_chat(chat_id)
        st = self.get_state_fn()
        sp = get_species_profile(st.get("settings", {}).get("species"))
        caption = (
            f"🌊 <b>Welcome to AquaDoc AI Pond Monitor!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"✅ Chat ID <code>{chat_id}</code> registered for automatic alerts.\n"
            f"🐟 Active Species: <b>{html.escape(sp.display_name)}</b>\n"
            f"☁️ Firebase RTDB &amp; Web GUI synced in real time.\n\n"
            f"Tap any button below — no typing needed:"
        )
        try:
            banner = render_welcome_banner()
            if self.send_photo(chat_id, banner, caption=caption, reply_markup=self._main_keyboard()):
                return
        except Exception:
            pass
        self.send_message(chat_id, caption, reply_markup=self._main_keyboard())

    def _send_live_status(self, chat_id: int) -> None:
        self._register_chat(chat_id)
        st = self.get_state_fn()
        text = self._format_status(st.get("analysis"), st.get("settings", {}).get("species", "tilapia"))
        self.send_message(chat_id, text, reply_markup=self._main_keyboard())

    def _send_live_chart(self, chat_id: int) -> None:
        self._register_chat(chat_id)
        st = self.get_state_fn()
        a = st.get("analysis")
        hist = st.get("history", [])
        img = render_live_chart(a, hist)
        caption = (
            f"📊 <b>AquaDoc Live Telemetry Chart</b>\n"
            f"Risk: <b>{html.escape(str((a or {}).get('risk_level', 'N/A')))}</b>  |  "
            f"Virtual DO: <code>{(a or {}).get('virtual_do', '--')} mg/L</code>  |  "
            f"2h Forecast: <code>{(a or {}).get('forecast_2h', '--')} mg/L</code>"
        )
        self.send_photo(chat_id, img, caption=caption, reply_markup=self._main_keyboard())

    def _send_species_menu(self, chat_id: int) -> None:
        self._register_chat(chat_id)
        st = self.get_state_fn()
        cur = st.get("settings", {}).get("species", "tilapia")
        prof = get_species_profile(cur)
        self.send_message(
            chat_id,
            f"🐟 <b>Select Active Fish Species</b>\n"
            f"Current: <b>{html.escape(prof.display_name)}</b>\n"
            f"Optimal Temp: <code>{prof.temp_opt[0]}–{prof.temp_opt[1]} °C</code>  |  "
            f"pH: <code>{prof.ph_opt[0]}–{prof.ph_opt[1]}</code>  |  "
            f"Min DO: <code>{prof.do_min_healthy} mg/L</code>\n\n"
            f"Tap a species below (syncs live with Web GUI &amp; Firebase):",
            reply_markup=self._species_keyboard(cur),
        )

    def _send_predict_menu(self, chat_id: int) -> None:
        self._register_chat(chat_id)
        self.send_message(
            chat_id,
            f"🧪 <b>AquaDoc What-If Predictor</b>\n"
            f"Tap a 1-click preset below, or type custom sensor values:\n"
            f"<code>/predict &lt;temp&gt; &lt;ph&gt; &lt;tds&gt; &lt;ntu&gt;</code>\n"
            f"Example: <code>/predict 34 6.1 950 90</code>",
            reply_markup=self._predict_keyboard(),
        )

    def _send_trends(self, chat_id: int) -> None:
        hist = self.get_state_fn().get("history", [])
        if not hist:
            self.send_message(chat_id, "⏳ No historical readings buffered yet.", reply_markup=self._main_keyboard())
            return
        dos = [h["virtual_do"] for h in hist if h.get("virtual_do") is not None]
        temps = [h["temp"] for h in hist if h.get("temp") is not None]
        phs = [h["ph"] for h in hist if h.get("ph") is not None]
        do_line = f"min <code>{min(dos):.2f}</code> | now <code>{dos[-1]:.2f}</code> | max <code>{max(dos):.2f}</code> mg/L" if dos else "N/A"
        t_line = f"min <code>{min(temps):.1f}</code> | now <code>{temps[-1]:.1f}</code> | max <code>{max(temps):.1f}</code> °C" if temps else "N/A"
        p_line = f"min <code>{min(phs):.2f}</code> | now <code>{phs[-1]:.2f}</code> | max <code>{max(phs):.2f}</code>" if phs else "N/A"
        msg = (
            f"📈 <b>Recent Pond Trends ({len(hist)} readings)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🫧 <b>Virtual DO:</b> {do_line}\n"
            f"🌡 <b>Temp:</b> {t_line}\n"
            f"🧪 <b>pH:</b> {p_line}"
        )
        self.send_message(chat_id, msg, reply_markup=self._main_keyboard())

    def _send_fl_report(self, chat_id: int) -> None:
        fl = self.get_state_fn().get("research", {}).get("fl", {})
        strat = fl.get("strategies", {})
        if not strat:
            self.send_message(chat_id, "FL benchmark metrics not loaded.", reply_markup=self._main_keyboard())
            return
        caption = (
            f"🧠 <b>8-Client Federated Learning Benchmark</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"• Local-Only RMSE: <code>{strat['local_only']['weighted_rmse']} mg/L</code>\n"
            f"• Centralized RMSE: <code>{strat['centralized']['weighted_rmse']} mg/L</code>\n"
            f"• FedAvg Global ({fl.get('rounds', 30)} rds): <code>{strat['fedavg_global']['weighted_rmse']} mg/L</code>\n"
            f"• 🏆 <b>Personalized FL: <code>{strat['personalized_fl']['weighted_rmse']} mg/L</code></b>"
        )
        plot_path: Path = PLOTS_DIR / "fl_comparison.png"
        if plot_path.exists():
            if self.send_photo(chat_id, plot_path.read_bytes(), caption=caption, reply_markup=self._main_keyboard()):
                return
        self.send_message(chat_id, caption, reply_markup=self._main_keyboard())

    # ---------- Command & Callback Dispatchers ----------

    def _handle_command(self, chat_id: int, text: str) -> None:
        parts = text.strip().split()
        cmd = parts[0].lower().split("@")[0]

        if cmd == "/start":
            self._send_welcome(chat_id)
        elif cmd == "/help":
            self.send_message(
                chat_id,
                "<b>🌊 AquaDoc Command Menu</b>\n"
                "/start — Open visual dashboard &amp; register alerts\n"
                "/status — Live sensor readings &amp; Virtual DO\n"
                "/chart — Live dark-mode telemetry chart PNG\n"
                "/species [name] — Interactive 11-species picker\n"
                "/predict &lt;temp&gt; &lt;ph&gt; &lt;tds&gt; &lt;ntu&gt; — Custom What-If check\n"
                "/trends — Min / latest / max summary\n"
                "/fl — 8-Pond Federated Learning chart &amp; metrics",
                reply_markup=self._main_keyboard(),
            )
        elif cmd == "/status":
            self._send_live_status(chat_id)
        elif cmd == "/chart":
            self._send_live_chart(chat_id)
        elif cmd == "/species":
            if len(parts) == 1:
                self._send_species_menu(chat_id)
            else:
                prof = get_species_profile(parts[1])
                self.update_settings_fn({"species": prof.key})
                self.send_message(
                    chat_id,
                    f"✅ Active species switched to <b>{html.escape(prof.display_name)}</b> (synced with Web GUI &amp; Firebase).",
                    reply_markup=self._main_keyboard(),
                )
        elif cmd == "/predict":
            self._register_chat(chat_id)
            nums = [tok.strip(",") for tok in parts[1:] if tok.strip(",")]
            if len(nums) < 4:
                self._send_predict_menu(chat_id)
                return
            try:
                t, p, tds, ntu = float(nums[0]), float(nums[1]), float(nums[2]), float(nums[3])
                res = self.manual_predict_fn({"temp": t, "ph": p, "tds": tds, "ntu": ntu, "dist": 20.0, "lux": 12000.0, "source": "telegram"})
                self.send_message(
                    chat_id,
                    self._format_status(res, res.get("species_name", "tilapia"), header_prefix="🧪 <b>WHAT-IF</b> • "),
                    reply_markup=self._predict_keyboard(),
                )
            except ValueError:
                self.send_message(chat_id, "Invalid numbers. Example: <code>/predict 34 6.1 950 90</code>", reply_markup=self._predict_keyboard())
        elif cmd == "/trends":
            self._send_trends(chat_id)
        elif cmd == "/fl":
            self._send_fl_report(chat_id)

    def _handle_callback(self, cb: Dict) -> None:
        cb_id = cb.get("id", "")
        data = cb.get("data", "")
        chat_id = (cb.get("message") or {}).get("chat", {}).get("id")
        if not chat_id:
            self._answer_callback(cb_id)
            return

        if data == "act:status":
            self._answer_callback(cb_id, "Loading live status...")
            self._send_live_status(chat_id)
        elif data == "act:chart":
            self._answer_callback(cb_id, "Rendering live chart...")
            self._send_live_chart(chat_id)
        elif data == "act:species_menu":
            self._answer_callback(cb_id)
            self._send_species_menu(chat_id)
        elif data == "act:predict_menu":
            self._answer_callback(cb_id)
            self._send_predict_menu(chat_id)
        elif data == "act:trends":
            self._answer_callback(cb_id)
            self._send_trends(chat_id)
        elif data == "act:fl":
            self._answer_callback(cb_id, "Sending FL benchmark...")
            self._send_fl_report(chat_id)
        elif data.startswith("sp:"):
            key = data.split(":", 1)[1]
            prof = get_species_profile(key)
            self.update_settings_fn({"species": prof.key})
            self._answer_callback(cb_id, f"Species set to {prof.key}")
            self.send_message(
                chat_id,
                f"✅ Species updated to <b>{html.escape(prof.display_name)}</b> (synced with Web GUI &amp; Firebase).",
                reply_markup=self._main_keyboard(),
            )
        elif data.startswith("pre:"):
            pkey = data.split(":", 1)[1]
            if pkey in QUICK_PREDICT_PRESETS:
                label, vals = QUICK_PREDICT_PRESETS[pkey]
                self._answer_callback(cb_id, f"Running {label}...")
                res = self.manual_predict_fn({**vals, "source": f"tg_preset_{pkey}"})
                self.send_message(
                    chat_id,
                    self._format_status(res, res.get("species_name", "tilapia"), header_prefix=f"🧪 <b>{html.escape(label.upper())}</b> • "),
                    reply_markup=self._predict_keyboard(),
                )
            else:
                self._answer_callback(cb_id)
        else:
            self._answer_callback(cb_id)

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                r = requests.get(
                    f"{self.base_url}/getUpdates",
                    params={"offset": self._offset, "timeout": 20},
                    timeout=28,
                )
                if r.status_code == 200:
                    j = r.json()
                    if j.get("ok"):
                        self.online = True
                        for upd in j.get("result", []):
                            self._offset = max(self._offset, upd["update_id"] + 1)
                            if "callback_query" in upd:
                                self._handle_callback(upd["callback_query"])
                                continue
                            msg = upd.get("message") or {}
                            text = msg.get("text")
                            chat_id = (msg.get("chat") or {}).get("id")
                            if chat_id and text and text.startswith("/"):
                                self._handle_command(chat_id, text)
            except Exception as exc:
                self.last_error = type(exc).__name__
                time.sleep(3)

    # ---------- Proactive Push Alerts ----------

    def maybe_send_alert(self, analysis: Dict, settings: Dict, force: bool = False) -> bool:
        """Push visual chart + alert card to all registered Telegram chats on Stress/High Risk/EW/Fault."""
        chats: List[int] = settings.get("telegram_chats") or []
        if not self.token or not chats:
            return False

        risk_score = int(analysis.get("risk_score", 0))
        trigger = risk_score >= 1 or bool(analysis.get("early_warning")) or bool(analysis.get("has_faults"))
        if not trigger and not force:
            return False

        cooldown = int(settings.get("alert_cooldown_sec", 180))
        now = time.time()
        with self._alert_lock:
            escalated = risk_score == 2 and self._last_alert_risk < 2
            if not force and not escalated and (now - self._last_alert_ts) < cooldown:
                return False
            self._last_alert_ts = now
            self._last_alert_risk = risk_score

        prefix = "🚨 <b>AUTO ALERT</b> • " if not force else "🔔 <b>TEST ALERT</b> • "
        msg = self._format_status(analysis, settings.get("species", "tilapia"), header_prefix=prefix)
        hist = self.get_state_fn().get("history", [])
        chart_bytes: Optional[bytes] = None
        try:
            chart_bytes = render_live_chart(analysis, hist)
        except Exception:
            chart_bytes = None

        sent_any = False
        for cid in chats:
            ok = False
            if chart_bytes:
                ok = self.send_photo(cid, chart_bytes, caption=msg, reply_markup=self._main_keyboard())
            if not ok:
                ok = self.send_message(cid, msg, reply_markup=self._main_keyboard())
            if ok:
                sent_any = True
        return sent_any
