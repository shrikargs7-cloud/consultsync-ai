# ConsultSync AI

**Live Deployment (Google Cloud Run):** https://consultsync-ai-348502552067.asia-south1.run.app  
**Narrated End-to-End Demo Video:** [Watch `consultsync_demo.mp4` (1m 32s)](https://github.com/shrikargs7-cloud/consultsync-ai/blob/main/consultsync_demo.mp4)  
**Multi-Document Longitudinal Clinical Intelligence Copilot — Built with Gemini 4, Decisions API, ChromaDB Vector Search, AG-UI 1.0, and Google Cloud Run**

ConsultSync AI is a stateful, multi-agent clinical copilot that compiles a patient's fragmented medical history—multi-year diagnostic lab PDFs, handwritten or printed prescriptions, imaging & scan reports (USG, CT, MRI, X-Ray, ECG), past consultations, and multilingual voice notes—into a **100% source-cited 30-second Pre-Visit Clinical Brief**, **HL7 FHIR R4 longitudinal timeline**, **physician-signed consultation PDF**, and **spoken take-home patient care plan**.

> **Clinician-in-the-Loop Safety:** Strictly scoped to pre-visit chart synthesis and documentation relief—never autonomous diagnosis or prescribing. Every clinical suggestion, follow-up test order, and SOAP export pauses at a mandatory physician approval gate.

---

## Who ConsultSync AI Helps (Real-World Impact)

| Stakeholder | Daily Pain Point Today | How ConsultSync AI Solves It |
| :--- | :--- | :--- |
| **Outpatient (OPD) Doctors** | Lose 60%+ of a 5-minute consult flipping through disorganized PDFs/photos from different labs and missing slow 12–18 month biomarker drifts. | Delivers a **30-second scannable brief**, interactive normalized trend charts, cross-record drug/renal safety alerts, and an editable SOAP note—every claim linked to its exact PDF page. |
| **Patients & Elderly Caregivers** | Struggle to remember medication changes across clinics, carry thick paper folders, or explain symptoms in English during rushed visits. | Speak naturally in **70+ languages** (Hindi, Tamil, Telugu, Marathi, Bengali, Kannada, English, Hinglish), upload photos/PDFs once, and receive a **spoken take-home care plan** in their own language after doctor sign-off. |
| **Specialists & Referral Clinics** | Receive incomplete referral packets with mixed units (`umol/L`, `mmol/mol`, `g/L`, `mg/dL`) and duplicate prescriptions from outside doctors. | Compiles **Labs + Prescriptions + Imaging + Past Consults** into one chronological view, flags cross-doctor brand/generic duplicates (e.g., *Metformin* + *Glycomet*), and checks renal/NSAID conflicts automatically. |
| **Hospitals & Digital Health (ABDM / EHR)** | Unstructured diagnostic PDFs cannot be queried, audited, or exchanged cleanly across EHR systems. | Outputs a standards-compliant **HL7 FHIR R4 Bundle** (`Patient`, `Observation`, `Condition`, `MedicationStatement`, `DiagnosticReport`, `Encounter`) with ABHA ID support and full page-level audit trails. |

---

## Multi-Agent Orchestration Architecture

ConsultSync AI runs a **Coordinator–Subagent hierarchy** over the **Gemini Interactions API (`requires_action` native tool loop)** and streams live execution steps, generative UI cards, and Human-in-the-Loop interrupts to React via **AG-UI 1.0 Server-Sent Events (SSE)** and **WebSockets**:

```text
  Patient Records (Lab PDFs, Rx Photos, USG/CT/MRI Scans, Past Consults) + Live Voice
                                         │
                                         ▼
  ┌────────────────────────────────────────────────────────────────────────────┐
  │  COORDINATOR AGENT (agents/coordinator.py • Gemini 4 Neon / Carbon)        │
  │  Stateful multi-turn Interactions API loop + AG-UI 1.0 SSE EventEncoder    │
  └──────────┬─────────────────────┬─────────────────────┬─────────────────────┘
             │                     │                     │
             ▼                     ▼                     ▼
  ┌───────────────────┐  ┌───────────────────┐  ┌──────────────────────────────┐
  │ 1. Intake & Doc   │  │ 2. Longitudinal   │  │ 3. Triage & Verifier Agent   │
  │ Extractor Agent   │  │ FHIR History &    │  │ (agents/triage_agent.py)     │
  │ (extractor_agent) │  │ Safety Engine     │  │ • gemini-decision-1 (v1beta) │
  │ • Decision-1 doc  │  │ (clinical_engine) │  │ • Sub-250ms priority rubric  │
  │   classification  │  │ • Unit unify +    │  │ • Dynamic escalation to      │
  │ • Parallel        │  │   CKD-EPI 2021    │  │   Gemini 4 Carbon on complex │
  │   Hydrogen ("low")│  │ • Duplicate Rx &  │  │   multi-organ cases          │
  │   extractors +    │  │   drug-renal check│  │ • Post-synthesis citation &  │
  │   70+ lang audio  │  │ • 6 FHIR R4 types │  │   non-diagnostic audit gate  │
  └─────────┬─────────┘  └─────────┬─────────┘  └──────────────┬───────────────┘
            │                      │                           │
            ▼                      ▼                           ▼
  ┌──────────────────────────────────────────┐  ┌──────────────────────────────┐
  │ 4. Independent Linux Sandbox Audit Agent │  │ 5. Human-in-the-Loop Gate    │
  │ (agents/sandbox_agent.py)                │  │ (AG-UI RunFinishedInterrupt) │
  │ • antigravity-preview-09-2026 (remote)   │  │ • Pauses agent until doctor  │
  │ • Writes & runs Python to double-check   │  │   reviews citations & signs  │
  │   unit math and CKD-EPI eGFR             │  │ • Generates B&W Hospital PDF │
  └──────────────────────────────────────────┘  │   + Spoken Patient Audio TTS │
                                                └──────────────────────────────┘
```

### How Orchestration Stays Fast & Reliable
- **Parallel Fan-Out + Incremental Caching:** Newly uploaded files are classified and extracted concurrently via `ThreadPoolExecutor` (`IntakeExtractorAgent`). Previously extracted files in a patient's timeline are cached in `extracted_doc_cache` so follow-up visits only process new records.
- **Native Tool Calling (No Fragile JSON Prompting):** The Coordinator invokes strictly typed tools (`extract_diagnostic_pdfs`, `transcribe_patient_voice_intake`, `normalize_to_fhir_and_detect_drift`, `run_calibrated_decisions_gate`, `verify_math_in_linux_sandbox`, `lookup_clinical_guidelines`, `request_clinician_signoff`).
- **True AG-UI 1.0 Interrupts:** When `request_clinician_signoff` fires, the backend emits a spec-compliant `RunFinishedEvent` with `RunFinishedInterruptOutcome`, pausing execution until the physician explicitly signs off via `/api/agent/approve`.

---

## Efficient Multi-Model Strategy (Why Every Model Is Used)

Instead of sending every task to one slow, expensive frontier model, ConsultSync AI routes each job to the **exact Gemini 4 model optimized for that workload**:

| Pipeline Job | Model / Agent (`config.py`) | Thinking / Config | Why This Maximizes Efficiency |
| :--- | :--- | :--- | :--- |
| **Document Classification, Triage & Citation Audit** | `gemini-decision-1` (`v1beta` Decisions API) | Single forward pass, **`0` output tokens** | Replaces two slow LLM router/verifier agents with calibrated probabilities (`noul`, `choice`, `score`) in **150–250 ms** at near-zero cost. |
| **Parallel Multi-Doc Extraction & Voice Intake** | `gemini-4-hydrogen` | `thinking_level="low"`, JSON schema | Perception-bound OCR (labs, prescriptions, scans) and 70+ language audio run concurrently across files in ~2 seconds. |
| **Clinical Brief, Guidelines & Orchestration** | `gemini-4-neon` | `thinking_level="low"` / `"medium"` | Fast frontier reasoning for interactive OPD turn-taking, cross-document synthesis, and KDIGO/ADA/ICMR guideline lookups. |
| **Complex Multi-Organ Escalation** | `gemini-4-carbon` | `thinking_level="medium"` | Activated **only** when `gemini-decision-1` flags high priority (`>= 2.65`) or low confidence (`< 0.75`), or when the doctor toggles thorough review. |
| **Deterministic Math & Unit Normalization** | Pure Python + `antigravity-preview-09-2026` | `environment="remote"`, `max_total_tokens=50k` | Zero thinking tokens wasted on arithmetic; exact unit conversion and CKD-EPI 2021 eGFR run in code and are independently audited inside a Google-hosted Linux sandbox. |
| **Patient Take-Home Care Script & Voice** | `gemini-3.5-flash-lite` + `gemini-3.8-flash-lite-tts` | Sub-second text + WAV TTS | Translates approved orders into warm, simple spoken instructions in Hindi, Tamil, Telugu, Marathi, Bengali, Kannada, or English at minimal token cost. |

---

## Key Features Built

- **4-Tab Compiled Medical History UI:** Medications (with `Dose Changed` badges), Imaging & Scans, Conditions & Allergies, and Past Consultations—each clickable to open the exact source PDF page or photo.
- **Cross-Document Safety Engine:** Detects duplicate brand/generic medications across prescribers (*Metformin* + *Glycomet*), renal dosing conflicts (*Metformin* with eGFR `<60` + renal USG changes), and nephrotoxic NSAIDs (*Diclofenac*/*Ibuprofen* with rising Creatinine).
- **Post-Synthesis Trust Badge:** Displays a live **`Verified • Source-Grounded & Non-Diagnostic`** badge from `gemini-decision-1` before clinician sign-off.
- **1-Click Sample Multi-Record Patient Packet:** Click **Try Sample Multi-Record Patient** on the home screen (or download `/api/sample-packet.zip`) to test 2 multi-unit lab PDFs + 1 prescription + 1 USG abdomen scan immediately.

---

## Project Structure

```text
├── app.py                     # FastAPI Cloud Run server (AG-UI 1.0 SSE, WebSocket voice, FHIR, TTS & PDF APIs)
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

### 3. Run Locally & Test
```bash
./run.sh                 # Open http://127.0.0.1:8765
.venv/bin/pytest -v      # Run clinical math, FHIR R4, safety & AG-UI tests
```

---

## Deploy to Google Cloud Run

### Option A — GitHub Continuous Deployment *(Recommended)*
1. Open **Google Cloud Console → Cloud Run → Create Service**.
2. Choose **Continuously deploy from a repository** and select `shrikargs7-cloud/consultsync-ai` (`main` branch, build type: **Dockerfile**).
3. Inject `GEMINI_API_KEY` via **Secret Manager** (`--set-secrets`).
4. Set **Min instances: `0`** (with **Startup CPU Boost** enabled so it stays alive for weeks at near-\$0 idle cost), **Max instances: `5`**, **Memory: `1 GiB`**, **Session affinity: enabled**, and **Timeout: `900s`**.

### Option B — CLI Deploy
```bash
./deploy_cloud_run.sh
```

---

## License & Clinical Notice
Built for the **Build with Gemini 4 Hackathon**. ConsultSync AI is a clinical documentation and pre-visit synthesis prototype; all outputs require licensed physician verification before clinical use.
