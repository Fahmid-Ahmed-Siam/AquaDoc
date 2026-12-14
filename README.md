# AquaDoc — AI-Driven Smart Pond Management System

AquaDoc is an IoT- and machine-learning-based smart pond monitoring project for aquaculture. The repository combines embedded firmware, a Python application, trained models, a web dashboard, datasets, and the original project proposal.

> **Project status:** This repository contains implementation files and trained artifacts supplied with the project archive. Individual hardware integrations and cloud services still need to be configured and verified in the target environment. Do not interpret the included model metrics as proof of field-ready performance.

## What is included

- **Embedded firmware:** Arduino Uno and ESP32 firmware in `firmware/`.
- **Python application:** API, prediction/risk logic, preprocessing, model training, federated-learning experiment, Firebase client, and Telegram bot in `src/`.
- **Web interface:** HTML, CSS, and JavaScript in `static/`.
- **Models and evaluation:** serialized model artifacts, metrics, federated-learning results, and plots in `models/`.
- **Datasets:** all CSV datasets supplied in the uploaded archive in `data_processed/`.
- **Project proposal:** original proposal PDF in `docs/`.

## Repository layout

```text
AquaDoc/
├── data_processed/
│   ├── ponds/
│   ├── usgs_15min.csv
│   └── usgs_hourly.csv
├── docs/
│   └── AquaDoc-Project-Proposal.pdf
├── firmware/
│   ├── arduino_project_final.ino
│   └── esp_project_final.ino
├── models/
│   ├── plots/
│   ├── early_warning_model.joblib
│   ├── edge_do_coefs.json
│   ├── fl_results.json
│   ├── metrics.json
│   ├── risk_model.joblib
│   ├── virtual_do_full.joblib
│   └── virtual_do_pond.joblib
├── src/
├── static/
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── run.bat
├── run.sh
└── setup.bat
```

## Main capabilities represented in the code

- Water-quality sensor data handling for temperature, pH, TDS/EC, turbidity, water level/distance, and light.
- Virtual dissolved-oxygen (DO) estimation.
- Pond risk classification.
- Early-warning prediction.
- Federated-learning experiments using multiple pond datasets.
- Web dashboard and API.
- Firebase integration and Telegram notifications.
- Simulator scenarios for testing application behavior without the physical sensor hardware.

## Quick start

### Requirements

- Python 3.10 or newer (Python 3.11 is a sensible choice).
- Internet access to install Python packages.
- Firebase Realtime Database configuration for cloud-backed features.
- A Telegram bot token for Telegram notifications.

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_Fahmid-Ahmed-Siam/AquaDoc.git
cd AquaDoc
```

### 2. Configure environment variables

Create your local `.env` file from the example:

**Windows PowerShell**
```powershell
Copy-Item .env.example .env
notepad .env
```

**macOS / Linux**
```bash
cp .env.example .env
nano .env
```

Set your own `FIREBASE_DB_URL`, `TELEGRAM_BOT_TOKEN`, and `POND_ID`. Keep `.env` private; it is excluded by `.gitignore`.

### 3. Install dependencies

```bash
python -m venv .venv
```

Activate the environment, then install:

**Windows**
```powershell
.venv\Scripts\Activate.ps1
```

**macOS / Linux**
```bash
source .venv/bin/activate
```

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Run the dashboard

```bash
python -m uvicorn src.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`.

The repository also includes convenience scripts: `run.bat` for Windows and `run.sh` for macOS/Linux. Review scripts and configuration before running them.

### 5. Simulate sensor scenarios

With the application environment active, use the dashboard's simulator controls or run:

```bash
python -m src.esp32_simulator --scenario cycle --interval 5
```

Available scenarios are defined in `src/esp32_simulator.py`.

### 6. Retrain models (optional)

The supplied trained model files are already in `models/`. To rerun the project training pipeline:

```bash
python -m src.preprocess
python -m src.train_models
python -m src.federated_train
```

Training can overwrite model artifacts and plots. Keep a copy of the supplied results if you need to compare runs.

## Reported evaluation results

The checked-in `models/metrics.json` reports the following results for the supplied experiment:

| Task | Reported result |
|---|---:|
| Virtual DO, full feature set (Ridge) | RMSE 1.0307; MAE 0.8824; R² 0.6076 |
| Virtual DO, pond-specific model | RMSE 4.1268; MAE 3.3635; R² -0.2559 |
| Risk classifier | Accuracy 0.9873; macro-F1 0.9871 |
| 2-hour early-warning regression | RMSE 1.1901; MAE 0.8052; R² 0.8581 |
| 2-hour persistence baseline | RMSE 1.0991; MAE 0.6335; R² 0.8790 |

**Interpretation and limitations:** the persistence baseline outperforms the reported early-warning regression model on all three listed regression metrics. The pond-specific virtual DO result has a negative R², indicating poor performance relative to a mean-prediction baseline on that test split. The high risk-classifier score should be interpreted in light of the dataset, label-generation process, split methodology, and possible leakage; it is not evidence of equivalent accuracy on unseen real ponds. Validate models using independently collected, representative pond measurements before operational use.

See `models/metrics.json`, `models/fl_results.json`, and `models/plots/` for the detailed supplied outputs.

## Datasets

All CSV datasets present in the supplied archive are retained in `data_processed/`, including the pond-specific files and the USGS 15-minute/hourly files.

Dataset source, licensing, collection methodology, and redistribution permissions were not established from the supplied archive. Verify those details before making this repository public. Add source citations and a data dictionary in `docs/` when available. Do not upload private farmer, farm, or location-identifying data without permission.

## Hardware

The firmware files are provided in `firmware/`. Check the pin assignments, board variant, sensor calibration, power requirements, and wiring against your exact hardware before flashing. Firmware in the repository is not a substitute for validating the physical circuit.

## Security

- Never commit `.env`, Firebase service-account files, private keys, or real bot tokens.
- `.env.example` contains placeholders only.
- If a real credential was previously shared or committed, revoke/rotate it at the provider and update your local `.env`.
- Keep Firebase database rules restrictive; do not expose a production database publicly.

## Contribution / authorship

The accompanying proposal documents the project's team contributions. Keep the README and resume claims aligned with your own verified contributions and the implementation you can demonstrate.

## License

No license has been specified. Until a license is added, others do not automatically have permission to reuse, modify, or redistribute the project. Confirm ownership and any team/university requirements before selecting a license.
