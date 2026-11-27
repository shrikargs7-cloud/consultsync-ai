#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d "frontend/dist" ]; then
  echo "Building React + TypeScript frontend..."
  (cd frontend && NODE_OPTIONS="--dns-result-order=ipv4first" npm install && npm run build)
fi

PORT="${PORT:-8765}"
echo "Starting ConsultSync AI (End-to-End React + AG-UI + FastAPI) at http://127.0.0.1:${PORT} ..."
exec .venv/bin/uvicorn app:app --host 127.0.0.1 --port "${PORT}"
