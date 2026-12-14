"""8-Client Federated Learning Benchmark (FedAvg + Personalized FL vs Local-Only & Centralized)."""

from __future__ import annotations

import copy
import glob
import json
from pathlib import Path
from typing import Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, root_mean_squared_error

from src.config import MODELS_DIR, PLOTS_DIR, PONDS_PROCESSED_DIR

FEATURES = ["temp_c", "ph", "hour_sin", "hour_cos", "do_sat_mg_l"]
TARGET = "do_mg_l"


class NumpyMLP:
    """Deterministic 2-layer ReLU MLP (5 -> 32 -> 16 -> 1) trained with Adam + L2 weight decay."""

    def __init__(self, in_dim: int = 5, h1: int = 32, h2: int = 16, seed: int = 42) -> None:
        rng = np.random.default_rng(seed)
        self.params: Dict[str, np.ndarray] = {
            "W1": rng.normal(0, np.sqrt(2.0 / in_dim), size=(in_dim, h1)),
            "b1": np.zeros(h1),
            "W2": rng.normal(0, np.sqrt(2.0 / h1), size=(h1, h2)),
            "b2": np.zeros(h2),
            "W3": rng.normal(0, np.sqrt(2.0 / h2), size=(h2, 1)),
            "b3": np.zeros(1),
        }

    def get_weights(self) -> Dict[str, np.ndarray]:
        return {k: v.copy() for k, v in self.params.items()}

    def set_weights(self, w: Dict[str, np.ndarray]) -> None:
        self.params = {k: v.copy() for k, v in w.items()}

    def predict(self, X: np.ndarray) -> np.ndarray:
        z1 = X @ self.params["W1"] + self.params["b1"]
        a1 = np.maximum(0.0, z1)
        z2 = a1 @ self.params["W2"] + self.params["b2"]
        a2 = np.maximum(0.0, z2)
        out = (a2 @ self.params["W3"] + self.params["b3"]).ravel()
        return np.clip(out, 0.1, 16.0)

    def fit_epochs(
        self,
        X: np.ndarray,
        y: np.ndarray,
        epochs: int,
        lr: float = 0.005,
        l2: float = 1e-3,
        batch_size: int = 64,
        seed: int = 42,
    ) -> None:
        rng = np.random.default_rng(seed)
        n = len(X)
        y_col = y.reshape(-1, 1)
        m = {k: np.zeros_like(v) for k, v in self.params.items()}
        v = {k: np.zeros_like(val) for k, val in self.params.items()}
        b1_adam, b2_adam, eps = 0.9, 0.999, 1e-8
        step = 0

        for _ in range(epochs):
            perm = rng.permutation(n)
            for start in range(0, n, batch_size):
                idx = perm[start : start + batch_size]
                xb = X[idx]
                yb = y_col[idx]
                bs = len(xb)

                # Forward
                z1 = xb @ self.params["W1"] + self.params["b1"]
                a1 = np.maximum(0.0, z1)
                z2 = a1 @ self.params["W2"] + self.params["b2"]
                a2 = np.maximum(0.0, z2)
                pred = a2 @ self.params["W3"] + self.params["b3"]

                # MSE + L2 gradients
                d_out = (2.0 / bs) * (pred - yb)
                grads = {
                    "W3": a2.T @ d_out + l2 * self.params["W3"],
                    "b3": d_out.sum(axis=0),
                }
                d_a2 = d_out @ self.params["W3"].T
                d_z2 = d_a2 * (z2 > 0)
                grads["W2"] = a1.T @ d_z2 + l2 * self.params["W2"]
                grads["b2"] = d_z2.sum(axis=0)

                d_a1 = d_z2 @ self.params["W2"].T
                d_z1 = d_a1 * (z1 > 0)
                grads["W1"] = xb.T @ d_z1 + l2 * self.params["W1"]
                grads["b1"] = d_z1.sum(axis=0)

                # Adam step
                step += 1
                for k in self.params:
                    m[k] = b1_adam * m[k] + (1.0 - b1_adam) * grads[k]
                    v[k] = b2_adam * v[k] + (1.0 - b2_adam) * (grads[k] ** 2)
                    m_hat = m[k] / (1.0 - b1_adam ** step)
                    v_hat = v[k] / (1.0 - b2_adam ** step)
                    self.params[k] -= lr * m_hat / (np.sqrt(v_hat) + eps)


def load_clients() -> Tuple[Dict[str, Dict[str, np.ndarray]], np.ndarray, np.ndarray]:
    pond_files = sorted(glob.glob(str(PONDS_PROCESSED_DIR / "pond_*.csv")))
    if len(pond_files) < 2:
        raise RuntimeError(f"Expected cleaned pond CSVs in {PONDS_PROCESSED_DIR}")

    raw_clients = {}
    all_X_tr = []
    for p in pond_files:
        df = pd.read_csv(p).sort_values("timestamp")
        pid = Path(p).stem
        cut = max(1, int(len(df) * 0.8))
        tr, te = df.iloc[:cut], df.iloc[cut:]
        X_tr = tr[FEATURES].values.astype(np.float64)
        y_tr = tr[TARGET].values.astype(np.float64)
        X_te = te[FEATURES].values.astype(np.float64)
        y_te = te[TARGET].values.astype(np.float64)
        raw_clients[pid] = {"X_tr": X_tr, "y_tr": y_tr, "X_te": X_te, "y_te": y_te}
        all_X_tr.append(X_tr)

    # Global standardization from aggregate training stats (FedStats)
    pooled_X = np.vstack(all_X_tr)
    mean = pooled_X.mean(axis=0)
    std = np.where(pooled_X.std(axis=0) < 1e-8, 1.0, pooled_X.std(axis=0))

    clients = {}
    for pid, d in raw_clients.items():
        clients[pid] = {
            "X_tr": (d["X_tr"] - mean) / std,
            "y_tr": d["y_tr"],
            "X_te": (d["X_te"] - mean) / std,
            "y_te": d["y_te"],
            "n_tr": len(d["y_tr"]),
            "n_te": len(d["y_te"]),
        }
    return clients, mean, std


def _eval_clients(models_by_pid: Dict[str, NumpyMLP], clients: Dict[str, Dict]) -> Dict:
    per_client = {}
    total_te = 0
    sq_err_sum = 0.0
    abs_err_sum = 0.0
    for pid, d in clients.items():
        pred = models_by_pid[pid].predict(d["X_te"])
        rmse = float(root_mean_squared_error(d["y_te"], pred))
        mae = float(mean_absolute_error(d["y_te"], pred))
        per_client[pid] = {
            "n_train": d["n_tr"],
            "n_test": d["n_te"],
            "rmse": round(rmse, 4),
            "mae": round(mae, 4),
        }
        total_te += d["n_te"]
        sq_err_sum += float(np.sum((d["y_te"] - pred) ** 2))
        abs_err_sum += float(np.sum(np.abs(d["y_te"] - pred)))

    weighted_rmse = float(np.sqrt(sq_err_sum / total_te))
    weighted_mae = float(abs_err_sum / total_te)
    macro_rmse = float(np.mean([v["rmse"] for v in per_client.values()]))
    return {
        "weighted_rmse": round(weighted_rmse, 4),
        "weighted_mae": round(weighted_mae, 4),
        "macro_rmse": round(macro_rmse, 4),
        "per_client": per_client,
    }


def _fedavg_aggregate(client_weights: List[Tuple[int, Dict[str, np.ndarray]]]) -> Dict[str, np.ndarray]:
    total_n = sum(n for n, _ in client_weights)
    avg: Dict[str, np.ndarray] = {}
    keys = client_weights[0][1].keys()
    for k in keys:
        acc = np.zeros_like(client_weights[0][1][k])
        for n, w in client_weights:
            acc += (n / total_n) * w[k]
        avg[k] = acc
    return avg


def main() -> None:
    print("=== AquaDoc 8-Client Federated Learning Benchmark ===")
    clients, _, _ = load_clients()
    pids = sorted(clients.keys())
    print(f"Loaded {len(pids)} real non-IID pond clients: {pids}")

    # 1. Local-Only Baseline
    local_models: Dict[str, NumpyMLP] = {}
    for pid in pids:
        mdl = NumpyMLP(seed=42)
        mdl.fit_epochs(clients[pid]["X_tr"], clients[pid]["y_tr"], epochs=150, lr=0.005, seed=42)
        local_models[pid] = mdl
    local_res = _eval_clients(local_models, clients)
    print(f"[Local-Only]     weighted RMSE={local_res['weighted_rmse']} | macro RMSE={local_res['macro_rmse']} | MAE={local_res['weighted_mae']}")

    # 2. Centralized Baseline
    X_pool = np.vstack([clients[pid]["X_tr"] for pid in pids])
    y_pool = np.concatenate([clients[pid]["y_tr"] for pid in pids])
    cent_mdl = NumpyMLP(seed=42)
    cent_mdl.fit_epochs(X_pool, y_pool, epochs=150, lr=0.004, seed=42)
    cent_res = _eval_clients({pid: cent_mdl for pid in pids}, clients)
    print(f"[Centralized]    weighted RMSE={cent_res['weighted_rmse']} | macro RMSE={cent_res['macro_rmse']} | MAE={cent_res['weighted_mae']}")

    # 3. FedAvg (30 rounds x 5 local epochs per client)
    rounds = 30
    local_epochs = 5
    global_mdl = NumpyMLP(seed=42)
    round_curve = []

    for r in range(1, rounds + 1):
        g_weights = global_mdl.get_weights()
        updates = []
        for idx, pid in enumerate(pids):
            c_mdl = NumpyMLP(seed=42)
            c_mdl.set_weights(g_weights)
            c_mdl.fit_epochs(clients[pid]["X_tr"], clients[pid]["y_tr"], epochs=local_epochs, lr=0.004, seed=42 + r * 17 + idx)
            updates.append((clients[pid]["n_tr"], c_mdl.get_weights()))
        global_mdl.set_weights(_fedavg_aggregate(updates))
        r_eval = _eval_clients({pid: global_mdl for pid in pids}, clients)
        round_curve.append({"round": r, "weighted_rmse": r_eval["weighted_rmse"], "macro_rmse": r_eval["macro_rmse"]})

    fedavg_res = _eval_clients({pid: global_mdl for pid in pids}, clients)
    print(f"[FedAvg Global]  weighted RMSE={fedavg_res['weighted_rmse']} | macro RMSE={fedavg_res['macro_rmse']} | MAE={fedavg_res['weighted_mae']}")

    # 4. Personalized FL (FedAvg initialization + 15 local fine-tuning epochs per pond)
    pers_models: Dict[str, NumpyMLP] = {}
    final_g_weights = global_mdl.get_weights()
    for idx, pid in enumerate(pids):
        p_mdl = NumpyMLP(seed=42)
        p_mdl.set_weights(final_g_weights)
        p_mdl.fit_epochs(clients[pid]["X_tr"], clients[pid]["y_tr"], epochs=15, lr=0.0025, seed=99 + idx)
        pers_models[pid] = p_mdl
    pers_res = _eval_clients(pers_models, clients)
    print(f"[Personalized FL] weighted RMSE={pers_res['weighted_rmse']} | macro RMSE={pers_res['macro_rmse']} | MAE={pers_res['weighted_mae']}")

    results = {
        "n_clients": len(pids),
        "clients": pids,
        "features": FEATURES,
        "rounds": rounds,
        "local_epochs_per_round": local_epochs,
        "strategies": {
            "local_only": local_res,
            "centralized": cent_res,
            "fedavg_global": fedavg_res,
            "personalized_fl": pers_res,
        },
        "fedavg_convergence": round_curve,
    }

    with open(MODELS_DIR / "fl_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print("Saved FL results ->", MODELS_DIR / "fl_results.json")

    # Plot FL Benchmark + Convergence
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.6))
    x = np.arange(len(pids))
    w = 0.2
    strategies = [
        ("Local-Only", local_res, "#94a3b8"),
        ("Centralized", cent_res, "#38bdf8"),
        ("FedAvg", fedavg_res, "#f59e0b"),
        ("Personalized FL", pers_res, "#10b981"),
    ]
    for i, (label, res, color) in enumerate(strategies):
        vals = [res["per_client"][pid]["rmse"] for pid in pids]
        axes[0].bar(x + (i - 1.5) * w, vals, width=w, label=f"{label} (Avg {res['weighted_rmse']})", color=color)

    axes[0].set_xticks(x)
    axes[0].set_xticklabels([p.replace("pond_", "P") for p in pids])
    axes[0].set_ylabel("Test RMSE (mg/L DO)")
    axes[0].set_title("8 Non-IID Ponds: Chronological Test RMSE")
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.25)

    r_nums = [pt["round"] for pt in round_curve]
    axes[1].plot(r_nums, [pt["weighted_rmse"] for pt in round_curve], marker="o", ms=3, color="#f59e0b", label="FedAvg Weighted RMSE")
    axes[1].axhline(cent_res["weighted_rmse"], color="#38bdf8", ls="--", lw=1.2, label=f"Centralized ({cent_res['weighted_rmse']})")
    axes[1].axhline(pers_res["weighted_rmse"], color="#10b981", ls="-.", lw=1.3, label=f"Personalized FL ({pers_res['weighted_rmse']})")
    axes[1].set_title("FedAvg Global Convergence Across 8 Ponds")
    axes[1].set_xlabel("Communication Round")
    axes[1].set_ylabel("Hold-Out RMSE (mg/L)")
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.25)

    plt.tight_layout()
    plt.savefig(PLOTS_DIR / "fl_comparison.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    main()
