# ConsultSync AI

**Multi-Document Longitudinal Clinical Intelligence Copilot — Built with Gemini 4, Decisions API, AG-UI 1.0, and Google Cloud Run**

ConsultSync AI turns years of fragmented diagnostic lab PDFs, handwritten/printed prescriptions, imaging & scan reports (USG, CT, MRI, X-Ray, ECG), past consultations, and multilingual patient voice notes into a **100% source-cited 30-second Pre-Visit Clinical Brief**, **HL7 FHIR R4 longitudinal timeline**, **physician-signed consultation PDF**, and **spoken take-home patient care plan**.

> **Clinician-in-the-Loop Safety:** Strictly scoped to pre-visit chart synthesis and documentation relief—never autonomous diagnosis or prescribing. Every clinical action and SOAP export is gated behind explicit physician review and attestation.

---

## Core Capabilities

- **Multi-Document Classification & Compilation:** Upload any mix of Lab PDFs, Prescription photos/PDFs (`.pdf`, `.jpg`, `.png`, `.webp`), Imaging/Scan reports, and Past Consultations. Every document is classified in ~200 ms and extracted incrementally (cached per file).
- **Deterministic HL7 FHIR R4 & Unit Harmonization:** Converts SI/IFCC/conventional units (`umol/L → mg/dL`, `mmol/mol → %`, `g/L → g/dL`, `mmol/L → mg/dL`), computes race-free **CKD-EPI 2021 eGFR**, merges duplicate same-day draws, and emits an **HL7 FHIR R4 Collection Bundle** (`Patient`, `Observation`, `Condition`, `MedicationStatement`, `DiagnosticReport`, `Encounter`).
- **Cross-Document Drug–Lab–Scan Safety Alerts:** Automatically flags brand/generic duplicate prescriptions across prescribers (e.g., *Metformin* + *Glycomet*), renal dosing conflicts (*Metformin* with eGFR `<60` + renal USG changes), and nephrotoxic NSAID risks (*Diclofenac/Ibuprofen* with declining eGFR).
- **70+ Language Voice Intake & Closed-Loop Patient Audio Out:** Real-time WebSocket microphone recording transcribes Hindi, Tamil, Telugu, Marathi, Bengali, English, and 70+ languages into clinical English; after doctor sign-off, generates a spoken take-home care summary in the patient's language.
- **100% Source-Page Provenance:** Every biomarker point, medication, scan impression, and guideline prompt links directly to its exact uploaded PDF page or photo in a slide-over viewer.
- **1-Click Sample Patient Packet for Judges:** Click **Try Sample Multi-Record Patient** on the home screen (or download `/api/sample-packet.zip`) to test 2 multi-unit lab PDFs + 1 prescription + 1 USG abdomen scan immediately.

---

## Multi-Model Gemini 4 Architecture

| Role in Agent Loop | Model / Agent | Purpose |
| :--- | :--- | :--- |
| **Document Router & Safety Verifier** | `gemini-decision-1` (`v1beta` Decisions API) | Sub-250 ms document classification, OPD priority routing, and post-synthesis citation/non-diagnostic audit (`0` output tokens). |
| **Parallel Extraction & Voice Intake** | `gemini-4-hydrogen` (`thinking_level="low"`) | Concurrent multimodal extraction across PDFs/images and native-language audio transcription. |
| **Lead Clinical Coordinator** | `gemini-4-neon` / `gemini-4-carbon` (Interactions API) | Stateful multi-turn orchestration (`previous_interaction_id`), KDIGO/ADA/ICMR guideline lookup, and automatic escalation to Carbon on high-complexity cases. |
| **Independent Math & FHIR Audit** | `antigravity-preview-09-2026` (`environment="remote"`) | Runs Python verification scripts in an isolated Google-hosted Linux sandbox to double-check unit conversions and CKD-EPI eGFR math. |
| **Spoken Patient Take-Home Plan** | `gemini-3.5-flash-lite` + `gemini-3.8-flash-lite-tts` | Generates plain-language translated care instructions and playable WAV audio after physician sign-off. |

---

## Project Structure

```text
├── app.py                     # FastAPI Cloud Run server (AG-UI 1.0 SSE, WebSocket voice, FHIR & PDF APIs)
├── config.py                  # Centralized Gemini 4 MODEL_IDS + v1/v1beta clients
├── pipeline.py                # Decision-1 router/verifier, Hydrogen extractors, Sandbox audit, Guideline lookup & TTS
├── clinical_engine.py         # Deterministic unit converter, CKD-EPI 2021 eGFR, FHIR R4 & cross-record safety engine
├── sample_packet.py           # ReportLab generator for 4-file multi-record judge sample packet (.zip / 1-click load)
├── pdf_exporter.py            # Black-and-white hospital-ready signed consultation PDF generator
├── agents/
│   ├── coordinator.py         # Stateful AG-UI 1.0 CoordinatorAgent + disk-backed session persistence
│   ├── extractor_agent.py     # Parallel multimodal document & voice worker subagent
│   ├── triage_agent.py        # Calibrated Decisions API triage subagent
│   └── sandbox_agent.py       # Antigravity Managed Agent remote Linux audit subagent
├── frontend/                  # React 19 + TypeScript + Vite AG-UI clinical workspace
├── tests/                     # Pytest suite for clinical math, FHIR R4, safety alerts & AG-UI endpoints
├── Dockerfile                 # 2-stage Node + Python 3.12 Cloud Run image
└── deploy_cloud_run.sh        # One-command GCP Cloud Run deployment script
```

---

## Local Quickstart

### 1. Configure Environment
```bash
cp .env.example .env
# Add your GEMINI_API_KEY from Google AI Studio into .env
```

### 2. Install & Build
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U -r requirements.txt

cd frontend && npm install && npm run build && cd ..
```

### 3. Run Locally
```bash
./run.sh
# Open http://127.0.0.1:8765
```

### 4. Run Tests
```bash
.venv/bin/pytest -v
```

---

## Deploy to Google Cloud Run

### Option A — GitHub Continuous Deployment *(Recommended)*
1. Open **Google Cloud Console → Cloud Run → Create Service**.
2. Choose **Continuously deploy from a repository** and select `shrikargs7-cloud/consultsync-ai` (`main` branch, build type: **Dockerfile**).
3. Add `GEMINI_API_KEY` via **Secret Manager** (`--set-secrets`).
4. Set **Min instances: `0`** (with **Startup CPU Boost** enabled), **Max instances: `5`**, **Memory: `1 GiB`**, **Session affinity: enabled**, and **Request timeout: `900s`**.

### Option B — CLI Deploy
```bash
./deploy_cloud_run.sh
```

---

## License & Clinical Notice
Built for the **Build with Gemini 4 Hackathon**. ConsultSync AI is a clinical documentation and pre-visit synthesis prototype; all outputs require licensed physician verification before clinical use.
