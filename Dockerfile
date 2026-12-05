# Stage 1: Build clean Google-themed React + TypeScript frontend
FROM node:22-slim AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI + AG-UI + Gemini 4 runtime for GCP Cloud Run
FROM python:3.12-slim
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY clinical_rules.json config.py civic_governance.py clinical_engine.py pipeline.py pdf_exporter.py vector_store.py sample_packet.py app.py ./
COPY agents/ ./agents/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist
RUN mkdir -p /app/uploads

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')" || exit 1
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8080} --ws websockets"]
