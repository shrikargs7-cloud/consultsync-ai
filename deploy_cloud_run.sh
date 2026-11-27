#!/usr/bin/env bash
# Deploy ConsultSync AI (React + AG-UI SSE/WS + FastAPI + Gemini 4) to GCP Cloud Run
set -euo pipefail
cd "$(dirname "$0")"

if [ -f .env ]; then
  set -a
  source .env
  set +a
fi

if [ -z "${GEMINI_API_KEY:-}" ]; then
  echo "Error: GEMINI_API_KEY is not set in environment or .env"
  exit 1
fi

REGION="${GCP_REGION:-asia-south1}"
SERVICE_NAME="${SERVICE_NAME:-consultsync-ai}"

echo "Deploying ${SERVICE_NAME} to Google Cloud Run (${REGION})..."
gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --region "${REGION}" \
  --allow-unauthenticated \
  --session-affinity \
  --timeout=300 \
  --memory=1Gi \
  --set-env-vars="GEMINI_API_KEY=${GEMINI_API_KEY}"
