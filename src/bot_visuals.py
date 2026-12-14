"""Generate sleek dark-mode aquatic banner & live telemetry chart PNGs for Telegram."""

from __future__ import annotations

import io
import threading
from typing import Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np

_RENDER_LOCK = threading.Lock()
_BANNER_CACHE: Optional[bytes] = None


def render_welcome_banner() -> bytes:
    """Render a crisp dark-ocean AquaDoc welcome hero banner PNG (cached in memory)."""
    global _BANNER_CACHE
    if _BANNER_CACHE is not None:
        return _BANNER_CACHE

    with _RENDER_LOCK:
        if _BANNER_CACHE is not None:
            return _BANNER_CACHE

        fig, ax = plt.subplots(figsize=(10, 4.4), dpi=130)
        fig.patch.set_facecolor("#071324")
        ax.set_facecolor("#071324")
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 4.4)
        ax.axis("off")

        # Subtle layered ocean waves along bottom
        x = np.linspace(0, 10, 400)
        for amp, freq, phase, base, color, alpha in [
            (0.22, 0.9, 0.0, 1.05, "#0ea5e9", 0.14),
            (0.18, 1.3, 1.4, 0.72, "#14b8a6", 0.18),
            (0.14, 1.8, 2.7, 0.42, "#38bdf8", 0.22),
        ]:
            y = base + amp * np.sin(freq * x + phase)
            ax.fill_between(x, 0, y, color=color, alpha=alpha, lw=0)
            ax.plot(x, y, color=color, alpha=min(1.0, alpha + 0.25), lw=1.2)

        # Glowing emblem ring
        ax.add_patch(patches.Circle((1.15, 3.05), 0.56, facecolor="#0c2642", edgecolor="#38bdf8", lw=2.2))
        ax.add_patch(patches.Circle((1.15, 3.05), 0.36, facecolor="#10b981", alpha=0.22, edgecolor="#34d399", lw=1.4))
        ax.text(1.15, 3.05, "AQ", ha="center", va="center", color="#e0f2fe", fontsize=17, fontweight="bold")

        # Title & Subtitle
        ax.text(1.95, 3.28, "AquaDoc", color="#f8fafc", fontsize=30, fontweight="bold", va="center")
        ax.text(
            1.95,
            2.72,
            "AI & IoUT Smart Fish Pond Management  •  Firebase + Edge + Federated Learning",
            color="#94a3b8",
            fontsize=10.5,
            va="center",
        )

        # 4 Feature Pill Badges
        pills = [
            ("Virtual DO AI", "5-Sensor + Edge", "#38bdf8"),
            ("3-Class Risk", "11 BD Species", "#10b981"),
            ("Early Warning", "2-Hour Forecast", "#f59e0b"),
            ("Federated ML", "8 Non-IID Ponds", "#a78bfa"),
        ]
        for idx, (title, sub, col) in enumerate(pills):
            px = 0.55 + idx * 2.32
            py = 1.25
            box = patches.FancyBboxPatch(
                (px, py),
                2.08,
                0.86,
                boxstyle="round,pad=0.06,rounding_size=0.14",
                facecolor="#0f223a",
                edgecolor=col,
                lw=1.3,
            )
            ax.add_patch(box)
            ax.text(px + 1.04, py + 0.55, title, ha="center", va="center", color="#f1f5f9", fontsize=10, fontweight="bold")
            ax.text(px + 1.04, py + 0.23, sub, ha="center", va="center", color=col, fontsize=8.3)

        buf = io.BytesIO()
        plt.subplots_adjust(left=0, right=1, top=1, bottom=0)
        fig.savefig(buf, format="png", dpi=130, facecolor=fig.get_facecolor())
        plt.close(fig)
        _BANNER_CACHE = buf.getvalue()
        return _BANNER_CACHE


def render_live_chart(analysis: Optional[Dict], history: List[Dict]) -> bytes:
    """Render a live dark-mode AquaDoc telemetry & Virtual DO forecast PNG card."""
    with _RENDER_LOCK:
        fig = plt.figure(figsize=(10.5, 6.0), dpi=130)
        fig.patch.set_facecolor("#0b1320")

        risk_level = (analysis or {}).get("risk_level", "Unknown")
        risk_color = {"Healthy": "#10b981", "Stress": "#f59e0b", "High Risk": "#ef4444"}.get(risk_level, "#38bdf8")
        vdo = (analysis or {}).get("virtual_do", "--")
        fc2 = (analysis or {}).get("forecast_2h", "--")
        sp_name = (analysis or {}).get("species_name", "Tilapia")
        ts = str((analysis or {}).get("timestamp", ""))[:19].replace("T", " ")

        # Header banner text
        fig.text(0.03, 0.94, "AquaDoc Live Pond Telemetry", color="#f8fafc", fontsize=16, fontweight="bold")
        fig.text(0.03, 0.895, f"Species: {sp_name}   |   Updated: {ts}", color="#94a3b8", fontsize=9.5)
        fig.text(
            0.97,
            0.925,
            f" {risk_level.upper()}  |  VDO: {vdo} mg/L  |  2h: {fc2} mg/L ",
            ha="right",
            va="center",
            color="#061321",
            fontsize=10.5,
            fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.4", facecolor=risk_color, edgecolor="none"),
        )

        # Subplots: Left = DO + 2h Forecast; Right = Temp & pH
        ax1 = fig.add_axes([0.07, 0.25, 0.41, 0.56])
        ax2 = fig.add_axes([0.56, 0.25, 0.37, 0.56])

        for ax in (ax1, ax2):
            ax.set_facecolor("#131f33")
            ax.tick_params(colors="#94a3b8", labelsize=8.5)
            for sp in ax.spines.values():
                sp.set_color("#253a5c")
            ax.grid(alpha=0.2, color="#64748b")

        pts = history[-30:] if history else []
        if pts:
            xs = list(range(len(pts)))
            vdos = [p.get("virtual_do") for p in pts]
            fcs = [p.get("forecast_2h") for p in pts]
            temps = [p.get("temp") for p in pts]
            phs = [p.get("ph") for p in pts]

            ax1.axhspan(0, 3.0, color="#ef4444", alpha=0.10)
            ax1.axhspan(3.0, 4.5, color="#f59e0b", alpha=0.08)
            ax1.axhline(4.5, color="#f59e0b", ls="--", lw=1.0, alpha=0.8)
            ax1.axhline(3.0, color="#ef4444", ls="--", lw=1.0, alpha=0.8)
            ax1.plot(xs, vdos, color="#38bdf8", marker="o", ms=3.5, lw=2.0, label="Virtual DO")
            if any(v is not None for v in fcs):
                ax1.plot(xs, fcs, color="#f59e0b", ls="--", lw=1.6, label="2h Forecast")
            ax1.set_title("Virtual DO & 2-Hour Forecast (mg/L)", color="#e2e8f0", fontsize=10.5, pad=8)
            ax1.set_ylabel("DO (mg/L)", color="#94a3b8", fontsize=9)
            ax1.set_ylim(0, max(10.0, max((v for v in vdos if v is not None), default=8.0) + 1.5))
            ax1.legend(facecolor="#0f1b2d", edgecolor="#253a5c", labelcolor="#e2e8f0", fontsize=8, loc="upper left")

            ax2.plot(xs, temps, color="#fb7185", marker="o", ms=3.0, lw=1.9, label="Temp (°C)")
            ax2.set_ylabel("Temp (°C)", color="#fb7185", fontsize=9)
            ax2.set_title("Water Temperature & pH Trend", color="#e2e8f0", fontsize=10.5, pad=8)

            ax2_r = ax2.twinx()
            ax2_r.plot(xs, phs, color="#34d399", marker="s", ms=3.0, lw=1.8, label="pH")
            ax2_r.set_ylabel("pH", color="#34d399", fontsize=9)
            ax2_r.tick_params(colors="#34d399", labelsize=8.5)
            for sp in ax2_r.spines.values():
                sp.set_color("#253a5c")
        else:
            ax1.text(0.5, 0.5, "Waiting for live telemetry...", ha="center", va="center", color="#94a3b8")
            ax2.text(0.5, 0.5, "No history points yet", ha="center", va="center", color="#94a3b8")

        # Bottom 6-sensor readout strip
        s = (analysis or {}).get("sensors", {})
        cards = [
            ("TEMP", f"{s.get('temp')} °C" if s.get("temp") is not None else "FAULT"),
            ("pH", f"{s.get('ph')}" if s.get("ph") is not None else "FAULT"),
            ("TDS / EC", f"{s.get('tds')} ppm" if s.get("tds") is not None else "FAULT"),
            ("TURBIDITY", f"{s.get('ntu')} NTU" if s.get("ntu") is not None else "FAULT"),
            ("DEPTH", f"{s.get('water_depth_cm')} cm" if s.get("water_depth_cm") is not None else "N/A"),
            ("LIGHT", f"{s.get('lux')} lx" if s.get("lux") is not None else "N/A"),
        ]
        strip_ax = fig.add_axes([0.03, 0.04, 0.94, 0.14])
        strip_ax.set_facecolor("#0b1320")
        strip_ax.set_xlim(0, 6)
        strip_ax.set_ylim(0, 1)
        strip_ax.axis("off")
        for i, (lbl, val) in enumerate(cards):
            is_bad = val in ("FAULT", "N/A")
            ec = "#ef4444" if val == "FAULT" else "#253a5c"
            strip_ax.add_patch(
                patches.FancyBboxPatch(
                    (i + 0.06, 0.08),
                    0.88,
                    0.84,
                    boxstyle="round,pad=0.02,rounding_size=0.08",
                    facecolor="#131f33",
                    edgecolor=ec,
                    lw=1.2,
                )
            )
            strip_ax.text(i + 0.5, 0.68, lbl, ha="center", va="center", color="#8da2c0", fontsize=7.8, fontweight="bold")
            strip_ax.text(
                i + 0.5,
                0.32,
                val,
                ha="center",
                va="center",
                color="#f87171" if is_bad else "#f8fafc",
                fontsize=10.5,
                fontweight="bold",
            )

        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, facecolor=fig.get_facecolor())
        plt.close(fig)
        return buf.getvalue()
