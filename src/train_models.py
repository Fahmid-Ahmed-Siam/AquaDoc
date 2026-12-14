"""Train AquaDoc AI models (Virtual DO, 3-Class Risk, Early-Warning 2h Forecast) with chronological splits."""

from __future__ import annotations

import glob
import json
from pathlib import Path
from typing import Dict, List, Tuple

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    mean_absolute_error,
    precision_score,
    r2_score,
    recall_score,
    root_mean_squared_error,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.config import DATA_PROCESSED_DIR, MODELS_DIR, PLOTS_DIR, PONDS_PROCESSED_DIR


def _chronological_split(df: pd.DataFrame, group_col: str, frac: float = 0.8) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Chronological 80/20 train/test split within every site/pond to prevent temporal leakage."""
    trains, tests = [], []
    for _, g in df.sort_values("timestamp").groupby(group_col):
        cut = max(1, int(len(g) * frac))
        if cut >= len(g):
            trains.append(g)
        else:
            trains.append(g.iloc[:cut])
            tests.append(g.iloc[cut:])
    return pd.concat(trains, ignore_index=True), pd.concat(tests, ignore_index=True)


def _reg_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    return {
        "rmse": round(float(root_mean_squared_error(y_true, y_pred)), 4),
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 4),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
    }


def _assign_risk_label(row: pd.Series) -> int:
    """Physiological 3-class pond risk label: 0=Healthy, 1=Stress, 2=High Risk."""
    temp = row["temp_c"]
    ph = row["ph"]
    do = row["do_mg_l"]
    turb = row.get("turbidity_fnu", np.nan)
    ec = row.get("ec_us_cm", np.nan)

    high = (
        (do < 3.0)
        or (temp < 18.0 or temp > 35.0)
        or (ph < 5.8 or ph > 9.2)
        or (pd.notna(turb) and turb > 150.0)
        or (pd.notna(ec) and ec > 3000.0)
    )
    if high:
        return 2

    stress = (
        (do < 4.5)
        or (temp < 24.0 or temp > 32.0)
        or (ph < 6.5 or ph > 8.5)
        or (pd.notna(turb) and turb > 60.0)
        or (pd.notna(ec) and ec > 1500.0)
    )
    return 1 if stress else 0


def train_virtual_do_full(usgs_15m: pd.DataFrame) -> Dict:
    features = ["temp_c", "ph", "ec_us_cm", "turbidity_fnu", "hour_sin", "hour_cos", "do_sat_mg_l"]
    train_df, test_df = _chronological_split(usgs_15m, "site_id", 0.8)
    X_tr, y_tr = train_df[features], train_df["do_mg_l"].values
    X_te, y_te = test_df[features], test_df["do_mg_l"].values

    candidates = {
        "HistGradientBoosting": HistGradientBoostingRegressor(max_depth=6, learning_rate=0.05, max_iter=300, random_state=42),
        "RandomForest": RandomForestRegressor(n_estimators=150, max_depth=14, min_samples_leaf=4, n_jobs=-1, random_state=42),
        "Ridge": Pipeline([("scaler", StandardScaler()), ("reg", Ridge(alpha=1.0))]),
    }

    results = {}
    best_name, best_model, best_rmse = None, None, float("inf")
    best_pred = None
    for name, mdl in candidates.items():
        mdl.fit(X_tr, y_tr)
        pred = np.clip(mdl.predict(X_te), 0.0, 18.0)
        m = _reg_metrics(y_te, pred)
        results[name] = m
        print(f"[Model 1A Full VDO - {name}] test RMSE={m['rmse']} MAE={m['mae']} R2={m['r2']}")
        if m["rmse"] < best_rmse:
            best_rmse, best_name, best_model, best_pred = m["rmse"], name, mdl, pred

    joblib.dump({"model": best_model, "features": features, "model_name": best_name}, MODELS_DIR / "virtual_do_full.joblib")

    # Export compact unscaled Ridge coefficients for ESP32-CAM edge estimation
    edge_feats = ["temp_c", "ph", "ec_us_cm", "turbidity_fnu", "hour_sin", "hour_cos"]
    edge_pipe = Pipeline([("scaler", StandardScaler()), ("reg", Ridge(alpha=1.0))])
    edge_pipe.fit(train_df[edge_feats], y_tr)
    scaler: StandardScaler = edge_pipe.named_steps["scaler"]
    reg: Ridge = edge_pipe.named_steps["reg"]
    raw_coef = (reg.coef_ / scaler.scale_).tolist()
    raw_intercept = float(reg.intercept_ - np.sum((reg.coef_ / scaler.scale_) * scaler.mean_))
    edge_pred = np.clip(raw_intercept + test_df[edge_feats].values @ np.array(raw_coef), 0.0, 18.0)
    edge_metrics = _reg_metrics(y_te, edge_pred)
    with open(MODELS_DIR / "edge_do_coefs.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "features": edge_feats,
                "intercept": raw_intercept,
                "coefficients": {k: float(v) for k, v in zip(edge_feats, raw_coef)},
                "test_metrics": edge_metrics,
            },
            f,
            indent=2,
        )
    print(f"[Model 1C Edge VDO (ESP32 Ridge)] RMSE={edge_metrics['rmse']} MAE={edge_metrics['mae']} R2={edge_metrics['r2']}")

    # Plot Virtual DO scatter & residual trace
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    axes[0].scatter(y_te, best_pred, alpha=0.25, s=10, color="#0ea5e9")
    lim = [min(y_te.min(), best_pred.min()), max(y_te.max(), best_pred.max())]
    axes[0].plot(lim, lim, "r--", lw=1.2)
    axes[0].set_title(f"Full 5-Sensor Virtual DO ({best_name})\nRMSE={results[best_name]['rmse']} mg/L, R²={results[best_name]['r2']}")
    axes[0].set_xlabel("Measured DO (mg/L)")
    axes[0].set_ylabel("Predicted Virtual DO (mg/L)")
    axes[0].grid(alpha=0.25)

    show_n = min(300, len(y_te))
    axes[1].plot(y_te[:show_n], label="Actual DO", color="#10b981", lw=1.4)
    axes[1].plot(best_pred[:show_n], label="Virtual DO", color="#38bdf8", lw=1.2, alpha=0.85)
    axes[1].set_title("Chronological Hold-Out Sample (15-min)")
    axes[1].set_xlabel("Sample Step")
    axes[1].set_ylabel("DO (mg/L)")
    axes[1].legend()
    axes[1].grid(alpha=0.25)
    plt.tight_layout()
    plt.savefig(PLOTS_DIR / "virtual_do_eval.png", dpi=140)
    plt.close(fig)

    return {
        "best_model": best_name,
        "features": features,
        "train_rows": len(train_df),
        "test_rows": len(test_df),
        "candidates": results,
        "edge_ridge": edge_metrics,
    }


def train_virtual_do_pond(ponds_df: pd.DataFrame) -> Dict:
    features = ["temp_c", "ph", "hour_sin", "hour_cos", "do_sat_mg_l"]
    train_df, test_df = _chronological_split(ponds_df, "pond_id", 0.8)
    X_tr, y_tr = train_df[features], train_df["do_mg_l"].values
    X_te, y_te = test_df[features], test_df["do_mg_l"].values

    mdl = HistGradientBoostingRegressor(max_depth=5, learning_rate=0.05, max_iter=200, random_state=42)
    mdl.fit(X_tr, y_tr)
    pred = np.clip(mdl.predict(X_te), 0.1, 16.0)
    m = _reg_metrics(y_te, pred)
    joblib.dump({"model": mdl, "features": features, "model_name": "HistGradientBoosting"}, MODELS_DIR / "virtual_do_pond.joblib")
    print(f"[Model 1B Fallback Pond VDO] train={len(train_df)} test={len(test_df)} | RMSE={m['rmse']} MAE={m['mae']} R2={m['r2']}")
    return {"features": features, "train_rows": len(train_df), "test_rows": len(test_df), "metrics": m}


def train_risk_classifier(usgs_hourly: pd.DataFrame, ponds_df: pd.DataFrame) -> Dict:
    usgs_part = usgs_hourly[["timestamp", "temp_c", "ph", "ec_us_cm", "turbidity_fnu", "do_mg_l", "hour_sin", "hour_cos"]].copy()
    usgs_part["group_id"] = usgs_hourly["site_id"]
    ponds_part = ponds_df[["timestamp", "temp_c", "ph", "turbidity_fnu", "do_mg_l", "hour_sin", "hour_cos"]].copy()
    ponds_part["ec_us_cm"] = np.nan
    ponds_part["group_id"] = ponds_df["pond_id"]

    combined = pd.concat([usgs_part, ponds_part], ignore_index=True)
    combined["risk_label"] = combined.apply(_assign_risk_label, axis=1)

    features = ["temp_c", "ph", "ec_us_cm", "turbidity_fnu", "do_mg_l", "hour_sin", "hour_cos"]
    train_df, test_df = _chronological_split(combined, "group_id", 0.8)
    X_tr, y_tr = train_df[features], train_df["risk_label"].values
    X_te, y_te = test_df[features], test_df["risk_label"].values

    clf = HistGradientBoostingClassifier(max_depth=6, learning_rate=0.06, max_iter=200, random_state=42)
    clf.fit(X_tr, y_tr)
    pred = clf.predict(X_te)
    acc = round(float(accuracy_score(y_te, pred)), 4)
    f1 = round(float(f1_score(y_te, pred, average="macro")), 4)

    class_dist = combined["risk_label"].value_counts().sort_index().to_dict()
    joblib.dump({"model": clf, "features": features, "classes": ["Healthy", "Stress", "High Risk"]}, MODELS_DIR / "risk_model.joblib")
    print(f"[Model 2 Risk Classifier] train={len(train_df)} test={len(test_df)} | Acc={acc} Macro-F1={f1} | dist={class_dist}")
    return {
        "features": features,
        "train_rows": len(train_df),
        "test_rows": len(test_df),
        "accuracy": acc,
        "macro_f1": f1,
        "class_distribution": {str(k): int(v) for k, v in class_dist.items()},
    }


def _build_lag_rows(df: pd.DataFrame, group_col: str) -> pd.DataFrame:
    rows = []
    for gid, g in df.groupby(group_col):
        g = g.sort_values("timestamp").reset_index(drop=True)
        g["timestamp"] = pd.to_datetime(g["timestamp"])
        # Reindex to strict 1h grid without fabricating missing gaps
        g = g.set_index("timestamp").resample("1h").asfreq()
        g["do_now"] = g["do_mg_l"]
        g["do_prev1"] = g["do_mg_l"].shift(1)
        g["do_prev2"] = g["do_mg_l"].shift(2)
        g["temp_now"] = g["temp_c"]
        g["temp_prev1"] = g["temp_c"].shift(1)
        g["ph_now"] = g["ph"]
        g["ph_prev1"] = g["ph"].shift(1)
        g["do_lead_2h"] = g["do_mg_l"].shift(-2)

        g["do_delta_1h"] = g["do_now"] - g["do_prev1"]
        g["do_delta_2h"] = g["do_now"] - g["do_prev2"]
        g["temp_delta_1h"] = g["temp_now"] - g["temp_prev1"]
        g["ph_delta_1h"] = g["ph_now"] - g["ph_prev1"]
        g["group_id"] = gid
        g = g.reset_index()
        req = ["do_now", "do_delta_1h", "do_delta_2h", "temp_now", "temp_delta_1h", "ph_now", "ph_delta_1h", "hour_sin", "hour_cos", "do_lead_2h"]
        rows.append(g[["timestamp", "group_id"] + req].dropna())
    return pd.concat(rows, ignore_index=True)


def train_early_warning(usgs_hourly: pd.DataFrame, ponds_df: pd.DataFrame) -> Dict:
    u = usgs_hourly[["timestamp", "site_id", "temp_c", "ph", "do_mg_l", "hour_sin", "hour_cos"]].rename(columns={"site_id": "group_id"})
    p = ponds_df[["timestamp", "pond_id", "temp_c", "ph", "do_mg_l", "hour_sin", "hour_cos"]].rename(columns={"pond_id": "group_id"})
    lag_df = _build_lag_rows(pd.concat([u, p], ignore_index=True), "group_id")

    features = ["do_now", "do_delta_1h", "do_delta_2h", "temp_now", "temp_delta_1h", "ph_now", "ph_delta_1h", "hour_sin", "hour_cos"]
    train_df, test_df = _chronological_split(lag_df, "group_id", 0.8)
    X_tr, y_tr = train_df[features], train_df["do_lead_2h"].values
    X_te, y_te = test_df[features], test_df["do_lead_2h"].values

    mdl = Pipeline([("scaler", StandardScaler()), ("reg", Ridge(alpha=50.0))])
    mdl.fit(X_tr, y_tr - train_df["do_now"].values)
    pred = np.clip(test_df["do_now"].values + mdl.predict(X_te), 0.1, 16.0)
    m = _reg_metrics(y_te, pred)

    # Low-DO early warning classification (< 4.5 mg/L in 2 hours)
    y_true_low = (y_te < 4.5).astype(int)
    y_pred_low = (pred < 4.5).astype(int)
    low_prec = round(float(precision_score(y_true_low, y_pred_low, zero_division=0)), 4)
    low_rec = round(float(recall_score(y_true_low, y_pred_low, zero_division=0)), 4)
    low_f1 = round(float(f1_score(y_true_low, y_pred_low, zero_division=0)), 4)

    # Persistence baseline comparison
    pers_pred = test_df["do_now"].values
    pers_m = _reg_metrics(y_te, pers_pred)

    joblib.dump({"model": mdl, "features": features, "horizon_hours": 2, "predicts_delta": True}, MODELS_DIR / "early_warning_model.joblib")
    print(f"[Model 3 Early Warning (2h Ridge-Delta)] RMSE={m['rmse']} (persistence={pers_m['rmse']}) R2={m['r2']} | Low-DO(<4.5) P={low_prec} R={low_rec} F1={low_f1}")

    fig, ax = plt.subplots(figsize=(10, 4.2))
    show_n = min(200, len(y_te))
    ax.plot(y_te[:show_n], label="Actual DO (t+2h)", color="#10b981", lw=1.5)
    ax.plot(pred[:show_n], label="Forecast DO (t+2h)", color="#f59e0b", lw=1.3, alpha=0.9)
    ax.axhline(4.5, color="#ef4444", ls="--", lw=1.0, label="Stress Threshold (4.5 mg/L)")
    ax.set_title(f"2-Hour Early-Warning DO Forecast (RMSE={m['rmse']} mg/L, R²={m['r2']}, Low-DO F1={low_f1})")
    ax.set_xlabel("Hourly Hold-Out Step")
    ax.set_ylabel("Dissolved Oxygen (mg/L)")
    ax.legend()
    ax.grid(alpha=0.25)
    plt.tight_layout()
    plt.savefig(PLOTS_DIR / "early_warning_eval.png", dpi=140)
    plt.close(fig)

    return {
        "features": features,
        "train_rows": len(train_df),
        "test_rows": len(test_df),
        "metrics": m,
        "persistence_baseline": pers_m,
        "low_do_alert_lt_4_5": {"precision": low_prec, "recall": low_rec, "f1": low_f1},
    }


def main() -> None:
    print("=== AquaDoc Model Training ===")
    usgs_15m = pd.read_csv(DATA_PROCESSED_DIR / "usgs_15min.csv")
    usgs_hourly = pd.read_csv(DATA_PROCESSED_DIR / "usgs_hourly.csv")
    pond_files = sorted(glob.glob(str(PONDS_PROCESSED_DIR / "pond_*.csv")))
    ponds_df = pd.concat([pd.read_csv(p) for p in pond_files], ignore_index=True)

    metrics = {
        "virtual_do_full": train_virtual_do_full(usgs_15m),
        "virtual_do_pond": train_virtual_do_pond(ponds_df),
        "risk_classifier": train_risk_classifier(usgs_hourly, ponds_df),
        "early_warning_2h": train_early_warning(usgs_hourly, ponds_df),
    }

    with open(MODELS_DIR / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    print("Saved metrics ->", MODELS_DIR / "metrics.json")


if __name__ == "__main__":
    main()
