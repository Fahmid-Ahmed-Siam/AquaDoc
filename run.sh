#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PY_SYS=""
for cand in python3.12 python3.11 python3.13 python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null; then
      PY_SYS="$cand"
      break
    fi
  fi
done

if [ -z "$PY_SYS" ]; then
  echo "[ERROR] Python 3.10+ not found. Please install Python 3.11+."
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] Creating virtual environment (.venv)..."
  "$PY_SYS" -m venv .venv
fi

echo "[2/3] Ensuring Python packages are installed..."
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install --prefer-binary -r requirements.txt

if ! .venv/bin/python -c "import src.app" 2>/dev/null; then
  echo "[3/3] Rebuilding AI models for this machine..."
  .venv/bin/python -m src.train_models
fi

PORT=8000
for p in 8000 8001 8002 8003 8004 8005 8006 8007 8008 8009 8010; do
  if .venv/bin/python -c "import socket; s=socket.socket(); s.bind(('127.0.0.1', $p)); s.close()" 2>/dev/null; then
    PORT=$p
    break
  fi
done

echo "Starting AquaDoc on http://127.0.0.1:$PORT"
exec .venv/bin/python -m uvicorn src.app:app --host 127.0.0.1 --port "$PORT"
