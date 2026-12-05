"""CoordinatorAgent — Pure End-to-End Stateful Gemini 4 (Neon / Carbon) Orchestrator streaming AG-UI 1.0 Events."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any, Iterator
import uuid

from ag_ui.core import (
    CustomEvent,
    EventType,
    Interrupt,
    ReasoningMessageChunkEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunFinishedInterruptOutcome,
    RunStartedEvent,
    StateSnapshotEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from ag_ui.encoder import EventEncoder

from civic_governance import DEFAULT_CIVIC_CONTEXT
from clinical_engine import (
    compile_patient_medical_history,
    normalize_and_analyze_observations,
    reconcile_patient_identity,
)
from config import MODEL_IDS, beta_client, client, generate_content_resilient
from pipeline import lookup_clinical_guidelines, verify_clinical_proposal
from pdf_exporter import build_monochrome_clinical_pdf
from vector_store import clinical_vector_store

from .extractor_agent import IntakeExtractorAgent
from .sandbox_agent import SandboxAuditAgent
from .triage_agent import DecisionTriageAgent

COORDINATOR_INSTRUCTION = """You are ConsultSync, a calm, clear Pre-Visit Clinical Assistant for busy outpatient doctors.

YOUR ROLE & WORKFLOW:
- Help the doctor compile a patient's complete, structured brief medical history across ALL uploaded clinical records: multi-year diagnostic lab PDFs, handwritten/printed prescriptions, imaging & scan reports (USG, CT, MRI, X-Ray, ECG, Echo), past consultation notes / discharge summaries, and optional patient voice recordings in under 30 seconds.
- First check attached files if needed. If no records or voice notes have been uploaded yet, politely ask the doctor to upload the patient's medical documents (labs, prescriptions, scans, or past consultations) or record a voice symptom note using the attachment/microphone controls.
- When clinical files (and/or voice audio) are attached and the doctor asks for a medical history brief or chart review, autonomously call your tools in sequence (`extract_diagnostic_pdfs` and, ONLY if `has_patient_voice_audio` is true, `transcribe_patient_voice_intake` in parallel first; then `normalize_to_fhir_and_detect_drift`; then `semantic_clinical_search` to match the patient's symptoms by meaning against past records and clinical guidelines; then `run_calibrated_decisions_gate`; and then `request_clinician_signoff`).
- Call `verify_math_in_linux_sandbox` when the doctor asks to double-check or independently verify unit conversions and kidney calculations.

COMMUNICATION STYLE FOR DOCTORS (CRITICAL):
1. Plain, Warm Clinical English: Write for a busy medical doctor—never mention JSON, FHIR schemas, API names, subagents, tokens, or technical software terms in your message.
2. Complete Chronological Medical History & Cost-Conscious Care: Always assemble the full chronological timeline (oldest to newest) showing when each condition began, when the patient approached a clinic/lab, and findings from Blood Tests, X-Rays, MRIs, Full Body Scans/Ultrasounds, and ECG/Echo. Explicitly note which prior findings are stable/benign so the doctor can avoid unnecessary repeat scans, tests, or financial burden on the patient.
3. Exact Source Citations: Cite every value, medication, or scan impression with its exact uploaded filename and 1-based page number in brackets like `[report.pdf p.2]` (the React UI automatically turns this into a clickable "Page 2" button). Never invent values, patient names, or page numbers.
4. Doctor Makes the Primary Decision: You exist to give deep medical history context—NOT to replace the doctor. Frame all recommendations strictly as possible suggestions for the attending doctor to accept, modify, or reject.
"""

FRIENDLY_TOOL_META: dict[str, tuple[str, str]] = {
    "inspect_patient_chart_workspace": ("Checking uploaded patient records", "Workspace FS"),
    "extract_diagnostic_pdfs": ("Classifying & reading labs, prescriptions, scans & consults", "Decision-1 + IntakeExtractorAgent • gemini-4-hydrogen"),
    "transcribe_patient_voice_intake": ("Translating patient's voice note", "IntakeExtractorAgent • gemini-4-hydrogen"),
    "normalize_to_fhir_and_detect_drift": ("Compiling structured medical history & FHIR trends", "FHIRHistoryCompiler • CKD-EPI 2021"),
    "run_calibrated_decisions_gate": ("Checking clinical risk priority", "DecisionTriageAgent • gemini-decision-1"),
    "semantic_clinical_search": ("Matching symptoms with past records & guidelines", "ChromaDB + Gemini Embeddings"),
    "verify_math_in_linux_sandbox": ("Independently verifying lab math", "SandboxAuditAgent • antigravity-preview-09-2026"),
    "lookup_clinical_guidelines": ("Checking KDIGO / ADA / ICMR clinical guidelines", "GuidelineAgent • gemini-4-neon"),
    "request_clinician_signoff": ("Verifying citations & preparing consultation note", "Decision-1 Verifier + Human-in-the-Loop Gate"),
}

COORDINATOR_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "inspect_patient_chart_workspace",
        "description": "Lists all diagnostic lab PDF files and patient voice recordings currently uploaded to this consultation session.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "extract_diagnostic_pdfs",
        "description": (
            "Dispatches IntakeExtractorAgent (parallel Gemini 4 Hydrogen workers) across uploaded "
            "diagnostic lab PDFs to extract patient demographics, raw test rows, original units, "
            "dates, lab names, and exact 1-based PDF page numbers."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filenames": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of specific PDF filenames to extract. Leave empty for all uploaded PDFs.",
                }
            },
        },
    },
    {
        "type": "function",
        "name": "transcribe_patient_voice_intake",
        "description": (
            "Dispatches IntakeExtractorAgent (Gemini 4 Hydrogen native audio) to transcribe the "
            "patient's uploaded or live-recorded spoken symptom note (Hindi, regional language, or English) "
            "and translate into clinical English."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "normalize_to_fhir_and_detect_drift",
        "description": (
            "Runs the deterministic HL7 FHIR R4 normalizer to harmonize SI/IFCC/conventional units, "
            "compute race-free CKD-EPI 2021 eGFR, merge duplicate draws, and detect longitudinal biomarker drift."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "patient_age": {"type": "integer"},
                "patient_sex": {"type": "string"},
            },
        },
    },
    {
        "type": "function",
        "name": "semantic_clinical_search",
        "description": (
            "Searches the persistent clinical vector database (patient's multi-year records + "
            "KDIGO/ADA/ICMR/Choosing Wisely guidelines) by semantic meaning so different symptom "
            "wordings (e.g. 'evening ankle puffiness and tiredness') match the same underlying "
            "medical conditions, prior scans, and cost-conscious clinical guidance."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural-language symptom description or clinical question to match by meaning.",
                }
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "run_calibrated_decisions_gate",
        "description": (
            "Dispatches DecisionTriageAgent (Gemini Decision 1 on v1beta Decisions API) to compute "
            "calibrated probabilities for record validity, silent organ drift, OPD routing, and "
            "0-3 priority rubric."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "verify_math_in_linux_sandbox",
        "description": (
            "Dispatches SandboxAuditAgent (Antigravity Managed Agent remote Linux container) to "
            "write and execute an independent Python verification script checking unit conversions "
            "and CKD-EPI eGFR calculations."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "lookup_clinical_guidelines",
        "description": (
            "Looks up KDIGO 2024, ADA 2026, ICMR, or ACC/AHA clinical guidelines for a specific "
            "medication dosing, renal threshold, or follow-up testing question asked by the doctor."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The specific clinical guideline question to answer."},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "request_clinician_signoff",
        "description": (
            "Triggers a Human-in-the-Loop approval gate presenting guideline-grounded clinical prompts, "
            "checkable follow-up orders, and an editable draft SOAP note for the doctor's sign-off."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "headline": {"type": "string"},
                "chronological_history": {
                    "type": "array",
                    "description": "Strict chronological timeline (oldest to newest) of disease onset, clinic visits, X-Ray, MRI, Full Body Scan, ECG, and key blood milestones.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "date": {"type": "string", "description": "YYYY-MM-DD"},
                            "category": {"type": "string", "description": "e.g. Chest X-Ray, MRI Spine, Full Body Scan, Blood Test, Clinic Visit"},
                            "event": {"type": "string", "description": "Concise clinical finding or milestone."},
                            "pdf_filename": {"type": "string"},
                            "page_number": {"type": "integer"},
                        },
                        "required": ["date", "category", "event", "pdf_filename", "page_number"],
                    },
                },
                "final_verdict": {
                    "type": "string",
                    "description": "Clear pre-visit clinical verdict summarizing what requires treatment/workup today AND which stable/benign findings do NOT need unnecessary repeat scans or bills.",
                },
                "possible_suggestions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Conservative possible clinical suggestions for the attending doctor to consider (primary decision remains with doctor).",
                },
                "guideline_prompts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "guideline_body": {"type": "string"},
                            "prompt_text": {"type": "string"},
                            "rationale": {"type": "string"},
                            "pdf_filename": {"type": "string"},
                            "page_number": {"type": "integer"},
                        },
                        "required": [
                            "guideline_body",
                            "prompt_text",
                            "rationale",
                            "pdf_filename",
                            "page_number",
                        ],
                    },
                },
                "recommended_orders": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["label", "reason"],
                    },
                },
                "soap_subjective": {"type": "string"},
                "soap_objective": {"type": "string"},
                "soap_assessment": {"type": "string"},
                "soap_plan": {"type": "string"},
            },
            "required": [
                "headline",
                "chronological_history",
                "final_verdict",
                "possible_suggestions",
                "guideline_prompts",
                "recommended_orders",
                "soap_subjective",
                "soap_objective",
                "soap_assessment",
                "soap_plan",
            ],
        },
    },
]


@dataclass
class AgentChartSession:
    session_id: str
    pdf_files: dict[str, bytes] = field(default_factory=dict)
    document_mimes: dict[str, str] = field(default_factory=dict)
    audio_bytes: bytes | None = None
    audio_mime_type: str = "audio/webm"
    audio_label: str = ""
    takehome_audio_bytes: bytes | None = None
    takehome_audio_mime: str = "audio/wav"
    takehome_audio_meta: dict[str, Any] | None = None
    last_interaction_id: str | None = None
    preferred_model_key: str = "frontier_fast"

    patient_meta: dict[str, Any] = field(
        default_factory=lambda: {
            "name": "",
            "age": None,
            "sex": "",
            "abha_id": "",
            "department": "BBMP Namma Clinic OPD",
        }
    )
    civic_context: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_CIVIC_CONTEXT))
    extracted_doc_cache: dict[str, dict[str, Any]] = field(default_factory=dict)
    raw_observations: list[dict[str, Any]] = field(default_factory=list)
    prescriptions: list[dict[str, Any]] = field(default_factory=list)
    imaging_reports: list[dict[str, Any]] = field(default_factory=list)
    consultations: list[dict[str, Any]] = field(default_factory=list)
    identity_alerts: list[dict[str, Any]] = field(default_factory=list)
    needs_verification_docs: list[dict[str, Any]] = field(default_factory=list)
    extracted_pdfs_meta: list[dict[str, Any]] = field(default_factory=list)
    voice_intake: dict[str, Any] | None = None
    normalized_fhir: dict[str, Any] | None = None
    compiled_history: dict[str, Any] | None = None
    decision_gate: dict[str, Any] | None = None
    sandbox_audit: dict[str, Any] | None = None
    pending_proposal: dict[str, Any] | None = None
    signed_export: dict[str, Any] | None = None
    signed_pdf_bytes: bytes | None = None

    @property
    def pdf_base_url(self) -> str:
        return f"/api/pdf/{self.session_id}"

    def snapshot_dict(self) -> dict[str, Any]:
        return {
            "sessionId": self.session_id,
            "pdfBaseUrl": self.pdf_base_url,
            "patient": self.patient_meta,
            "civicContext": self.civic_context,
            "documentsMeta": self.extracted_pdfs_meta,
            "voiceIntake": self.voice_intake,
            "decisionGate": self.decision_gate,
            "trajectories": self.normalized_fhir["trajectories"] if self.normalized_fhir else [],
            "stats": self.normalized_fhir["stats"] if self.normalized_fhir else None,
            "medicalHistory": self.compiled_history,
            "fhirBundle": (
                self.compiled_history["fhir_bundle"]
                if self.compiled_history
                else (self.normalized_fhir["fhir_bundle"] if self.normalized_fhir else None)
            ),
            "sandboxAudit": self.sandbox_audit,
            "pendingProposal": self.pending_proposal,
            "signedExport": self.signed_export,
        }


SESSIONS: dict[str, AgentChartSession] = {}
PERSIST_ROOT = Path(__file__).resolve().parent.parent / "uploads"


def persist_session_state(sess: AgentChartSession) -> None:
    """Persists compiled patient history & metadata to disk so sessions survive Cloud Run restarts."""
    try:
        sdir = PERSIST_ROOT / sess.session_id
        sdir.mkdir(parents=True, exist_ok=True)
        payload = {
            "session_id": sess.session_id,
            "document_mimes": sess.document_mimes,
            "patient_meta": sess.patient_meta,
            "civic_context": sess.civic_context,
            "extracted_doc_cache": sess.extracted_doc_cache,
            "raw_observations": sess.raw_observations,
            "prescriptions": sess.prescriptions,
            "imaging_reports": sess.imaging_reports,
            "consultations": sess.consultations,
            "extracted_pdfs_meta": sess.extracted_pdfs_meta,
            "voice_intake": sess.voice_intake,
            "normalized_fhir": sess.normalized_fhir,
            "compiled_history": sess.compiled_history,
            "decision_gate": sess.decision_gate,
            "sandbox_audit": sess.sandbox_audit,
            "pending_proposal": sess.pending_proposal,
            "signed_export": sess.signed_export,
        }
        (sdir / "history.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def load_persisted_session(session_id: str) -> AgentChartSession | None:
    """Rehydrates a patient session from uploads/{session_id}/history.json if evicted from RAM."""
    sdir = PERSIST_ROOT / Path(session_id).name
    hist_path = sdir / "history.json"
    if not hist_path.exists():
        return None
    try:
        data = json.loads(hist_path.read_text(encoding="utf-8"))
        sess = AgentChartSession(session_id=session_id)
        sess.document_mimes = data.get("document_mimes") or {}
        sess.patient_meta = data.get("patient_meta") or sess.patient_meta
        sess.civic_context = data.get("civic_context") or dict(DEFAULT_CIVIC_CONTEXT)
        sess.extracted_doc_cache = data.get("extracted_doc_cache") or {}
        sess.raw_observations = data.get("raw_observations") or []
        sess.prescriptions = data.get("prescriptions") or []
        sess.imaging_reports = data.get("imaging_reports") or []
        sess.consultations = data.get("consultations") or []
        sess.extracted_pdfs_meta = data.get("extracted_pdfs_meta") or []
        sess.voice_intake = data.get("voice_intake")
        sess.normalized_fhir = data.get("normalized_fhir")
        sess.compiled_history = data.get("compiled_history")
        sess.decision_gate = data.get("decision_gate")
        sess.sandbox_audit = data.get("sandbox_audit")
        sess.pending_proposal = data.get("pending_proposal")
        sess.signed_export = data.get("signed_export")
        for fpath in sdir.iterdir():
            if fpath.is_file() and fpath.name != "history.json":
                if fpath.suffix.lower() in (".pdf", ".jpg", ".jpeg", ".png", ".webp"):
                    sess.pdf_files[fpath.name] = fpath.read_bytes()
        SESSIONS[session_id] = sess
        return sess
    except Exception:
        return None


def create_or_update_session(
    session_id: str | None = None,
    pdf_files: dict[str, bytes] | None = None,
    document_mimes: dict[str, str] | None = None,
    audio_bytes: bytes | None = None,
    audio_mime: str = "audio/webm",
    audio_label: str = "",
) -> AgentChartSession:
    if session_id and session_id in SESSIONS:
        sess = SESSIONS[session_id]
    elif session_id and (rehydrated := load_persisted_session(session_id)) is not None:
        sess = rehydrated
    else:
        sid = session_id or uuid.uuid4().hex[:12]
        sess = AgentChartSession(session_id=sid)
        SESSIONS[sid] = sess

    if pdf_files:
        sess.pdf_files.update(pdf_files)
    if document_mimes:
        sess.document_mimes.update(document_mimes)
    if audio_bytes is not None:
        sess.audio_bytes = audio_bytes
        sess.audio_mime_type = audio_mime
        sess.audio_label = audio_label
    return sess


class CoordinatorAgent:
    """ADK-style Coordinator Agent orchestrating specialized worker subagents and emitting AG-UI 1.0 SSE events."""

    def __init__(self) -> None:
        self.extractor = IntakeExtractorAgent()
        self.triage = DecisionTriageAgent()
        self.sandbox = SandboxAuditAgent()
        self.encoder = EventEncoder()

    def _run_tool(
        self,
        session: AgentChartSession,
        name: str,
        args: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any] | None, bool]:
        if name == "inspect_patient_chart_workspace":
            return (
                {
                    "attached_pdfs": [
                        {"filename": k, "size_kb": round(len(v) / 1024, 1)}
                        for k, v in session.pdf_files.items()
                    ],
                    "has_patient_voice_audio": session.audio_bytes is not None,
                    "voice_audio_label": session.audio_label,
                },
                None,
                False,
            )

        if name == "extract_diagnostic_pdfs":
            if not session.pdf_files:
                return (
                    {"error": "No medical documents have been uploaded to this session yet."},
                    None,
                    False,
                )
            requested = args.get("filenames") or list(session.pdf_files.keys())
            # Incremental compilation: only extract newly uploaded files not yet in cache
            uncached = [fn for fn in requested if fn in session.pdf_files and fn not in session.extracted_doc_cache]
            if uncached:
                newly_extracted = self.extractor.extract_documents(
                    session.pdf_files,
                    document_mimes=session.document_mimes,
                    requested_filenames=uncached,
                )
                for r in newly_extracted:
                    session.extracted_doc_cache[r["filename"]] = r

            # Patient identity reconciliation: quarantine wrong-patient files before math
            identity_res = reconcile_patient_identity(list(session.extracted_doc_cache.values()))
            quarantined_wrong_patient = set(identity_res["quarantined_files"])
            session.identity_alerts = identity_res["mismatch_alerts"]
            session.needs_verification_docs = []

            # Rebuild structured document lists deterministically from cache
            session.raw_observations = []
            session.prescriptions = []
            session.imaging_reports = []
            session.consultations = []
            session.extracted_pdfs_meta = []

            for fname, r in session.extracted_doc_cache.items():
                doc_type = r.get("doc_type", "lab_report")
                ext = r.get("extracted") or {}
                clf = r.get("classification") or {}
                legible_prob = clf.get("is_legible_prob", 1.0)

                # Skip wrong-patient records from primary patient's math & timeline
                if fname in quarantined_wrong_patient:
                    session.extracted_pdfs_meta.append(
                        {
                            "filename": fname,
                            "doc_type": doc_type,
                            "status": "quarantined_wrong_patient",
                        }
                    )
                    continue

                # Low-legibility hold: never silently feed low-confidence scans into drift math
                if isinstance(legible_prob, (int, float)) and legible_prob < 0.65:
                    session.needs_verification_docs.append(
                        {
                            "filename": fname,
                            "doc_type": doc_type,
                            "legibility_prob": round(float(legible_prob), 3),
                            "reason": "Low scan legibility detected by Gemini Decision 1; excluded from automated drift math until clinician verifies.",
                        }
                    )
                    session.extracted_pdfs_meta.append(
                        {
                            "filename": fname,
                            "doc_type": doc_type,
                            "status": "needs_human_verification",
                            "legibility_prob": round(float(legible_prob), 3),
                        }
                    )
                    continue

                if ext.get("patient_name"):
                    session.patient_meta["name"] = ext["patient_name"]
                if ext.get("patient_age"):
                    session.patient_meta["age"] = int(ext["patient_age"])
                if ext.get("patient_sex"):
                    session.patient_meta["sex"] = ext["patient_sex"]
                if ext.get("abha_id"):
                    session.patient_meta["abha_id"] = ext["abha_id"]

                if doc_type == "lab_report":
                    obs = ext.get("observations", [])
                    session.raw_observations.extend(obs)
                    session.extracted_pdfs_meta.append(
                        {
                            "filename": fname,
                            "doc_type": "lab_report",
                            "lab_name": ext.get("lab_name"),
                            "report_date": ext.get("report_date"),
                            "rows_extracted": len(obs),
                        }
                    )
                elif doc_type == "prescription":
                    ext.setdefault("source_file", fname)
                    session.prescriptions.append(ext)
                    session.extracted_pdfs_meta.append(
                        {
                            "filename": fname,
                            "doc_type": "prescription",
                            "prescriber": ext.get("prescriber_name") or ext.get("clinic_name"),
                            "report_date": ext.get("prescription_date"),
                            "medications_count": len(ext.get("medications", [])),
                        }
                    )
                elif doc_type == "imaging_scan":
                    ext.setdefault("source_file", fname)
                    session.imaging_reports.append(ext)
                    session.extracted_pdfs_meta.append(
                        {
                            "filename": fname,
                            "doc_type": "imaging_scan",
                            "modality": ext.get("modality"),
                            "report_date": ext.get("scan_date"),
                            "impression": ext.get("impression", "")[:140],
                        }
                    )
                elif doc_type == "consult_summary":
                    ext.setdefault("source_file", fname)
                    session.consultations.append(ext)
                    session.extracted_pdfs_meta.append(
                        {
                            "filename": fname,
                            "doc_type": "consult_summary",
                            "specialty": ext.get("specialty") or ext.get("provider_name"),
                            "report_date": ext.get("visit_date"),
                            "encounter_type": ext.get("encounter_type"),
                        }
                    )

            persist_session_state(session)
            try:
                clinical_events_for_vec = []
                for im in session.imaging_reports:
                    clinical_events_for_vec.append(
                        {
                            "event_date": im.get("scan_date", ""),
                            "modality": im.get("modality", "Imaging"),
                            "title": im.get("body_part") or im.get("modality", "Scan"),
                            "finding_summary": im.get("impression") or im.get("findings", ""),
                            "pdf_filename": im.get("source_file", ""),
                            "page_number": int(im.get("page_number", 1)),
                        }
                    )
                for cs in session.consultations:
                    clinical_events_for_vec.append(
                        {
                            "event_date": cs.get("visit_date", ""),
                            "modality": "Clinic Visit",
                            "title": cs.get("specialty") or "Consultation",
                            "finding_summary": cs.get("assessment") or cs.get("chief_complaint", ""),
                            "pdf_filename": cs.get("source_file", ""),
                            "page_number": int(cs.get("page_number", 1)),
                        }
                    )
                clinical_vector_store.index_patient_session(
                    session_id=session.session_id,
                    observations=session.raw_observations,
                    clinical_events=clinical_events_for_vec,
                    voice_intake=session.voice_intake,
                )
            except Exception as vec_exc:
                print(f"[VectorDB Index Warning] {vec_exc}")

            return (
                {
                    "patient": session.patient_meta,
                    "documents_processed": session.extracted_pdfs_meta,
                    "total_raw_observations": len(session.raw_observations),
                    "prescriptions_count": len(session.prescriptions),
                    "imaging_reports_count": len(session.imaging_reports),
                    "consultations_count": len(session.consultations),
                    "observations": session.raw_observations,
                    "prescriptions": session.prescriptions,
                    "imaging_reports": session.imaging_reports,
                    "consultations": session.consultations,
                },
                None,
                False,
            )

        if name == "transcribe_patient_voice_intake":
            if not session.audio_bytes:
                return (
                    {"status": "no_audio_attached", "message": "No patient voice audio was uploaded or recorded."},
                    None,
                    False,
                )
            voice = self.extractor.transcribe_voice(
                session.audio_bytes, session.audio_mime_type
            )
            session.voice_intake = voice
            persist_session_state(session)
            try:
                clinical_vector_store.index_patient_session(
                    session_id=session.session_id,
                    voice_intake=voice,
                )
            except Exception as vec_exc:
                print(f"[VectorDB Voice Index Warning] {vec_exc}")
            return voice, {"widgetType": "voice_card", "data": voice}, False

        if name == "semantic_clinical_search":
            query = str(args.get("query") or "").strip()
            if not query:
                return {"error": "query is required for semantic clinical search."}, None, False
            matches = clinical_vector_store.semantic_search(
                session_id=session.session_id,
                query=query,
            )
            return matches, None, False

        if name == "normalize_to_fhir_and_detect_drift":
            has_any_extracted = bool(
                session.raw_observations
                or session.prescriptions
                or session.imaging_reports
                or session.consultations
            )
            if not has_any_extracted and session.pdf_files:
                self._run_tool(session, "extract_diagnostic_pdfs", {})
                has_any_extracted = bool(
                    session.raw_observations
                    or session.prescriptions
                    or session.imaging_reports
                    or session.consultations
                )
            if not has_any_extracted:
                return (
                    {"error": "No clinical records extracted yet. Upload at least one lab report, prescription, scan, or consultation note first."},
                    None,
                    False,
                )
            age = int(args.get("patient_age") or session.patient_meta.get("age") or 45)
            sex = str(args.get("patient_sex") or session.patient_meta.get("sex") or "U")
            compiled = compile_patient_medical_history(
                raw_observations=session.raw_observations,
                prescriptions=session.prescriptions,
                imaging_reports=session.imaging_reports,
                consultations=session.consultations,
                voice_intake=session.voice_intake,
                identity_alerts=session.identity_alerts,
                needs_verification_docs=session.needs_verification_docs,
                patient_age=age,
                patient_sex=sex,
                patient_name=session.patient_meta.get("name") or "Patient",
                abha_id=session.patient_meta.get("abha_id") or "",
            )
            norm = compiled["lab_analysis"]
            session.normalized_fhir = norm
            session.compiled_history = compiled
            persist_session_state(session)

            llm_summary = {
                "patient": session.patient_meta,
                "history_stats": compiled["history_stats"],
                "safety_alerts": compiled["safety_alerts"],
                "conditions": compiled["conditions"],
                "allergies": compiled["allergies"],
                "procedures": compiled["procedures"],
                "medications": compiled["medications"],
                "imaging_reports": compiled["imaging_reports"],
                "consultations": compiled["consultations"],
                "drift_alert_count": norm["drift_alert_count"],
                "stats": norm["stats"],
                "missing_care_gaps": norm["missing_care_gaps"],
                "trajectories": norm["trajectories"],
            }
            widget = {
                "widgetType": "trajectory_card",
                "data": {
                    "patient": session.patient_meta,
                    "normalized": norm,
                    "medicalHistory": compiled,
                    "pdfBaseUrl": session.pdf_base_url,
                },
            }
            return llm_summary, widget, False

        if name == "run_calibrated_decisions_gate":
            if session.normalized_fhir is None:
                self._run_tool(session, "normalize_to_fhir_and_detect_drift", {})
            if session.normalized_fhir is None:
                return {"error": "Cannot run triage gate without clinical data."}, None, False
            gate = self.triage.evaluate(session.normalized_fhir, session.voice_intake)
            session.decision_gate = gate
            if gate.get("escalated_to_carbon"):
                session.preferred_model_key = "frontier_deep"
            return gate, {"widgetType": "decisions_card", "data": gate}, False

        if name == "verify_math_in_linux_sandbox":
            if session.normalized_fhir is None:
                self._run_tool(session, "normalize_to_fhir_and_detect_drift", {})
            if session.normalized_fhir is None:
                return {"error": "No normalized lab data available to audit."}, None, False
            audit = self.sandbox.verify_math_and_fhir(session.normalized_fhir)
            session.sandbox_audit = audit
            return audit, {"widgetType": "sandbox_card", "data": audit}, False

        if name == "lookup_clinical_guidelines":
            query = str(args.get("query", "")).strip()
            if not query:
                return {"error": "No clinical guideline query provided."}, None, False
            ctx_parts = []
            if session.patient_meta.get("age"):
                ctx_parts.append(f"Patient {session.patient_meta.get('age')}{session.patient_meta.get('sex', '')}")
            if session.compiled_history:
                alerts = [a["title"] for a in session.compiled_history.get("safety_alerts", [])]
                if alerts:
                    ctx_parts.append("Safety alerts: " + "; ".join(alerts))
            lit = lookup_clinical_guidelines(query=query, clinical_context="; ".join(ctx_parts))
            return lit, {"widgetType": "literature_card", "data": lit}, False

        if name == "request_clinician_signoff":
            hist = sorted(
                args.get("chronological_history") or [],
                key=lambda x: str(x.get("date", "")),
            )
            proposal = {
                "proposalId": f"prop-{uuid.uuid4().hex[:8]}",
                "headline": args.get("headline", ""),
                "chronologicalHistory": hist,
                "finalVerdict": args.get("final_verdict", ""),
                "possibleSuggestions": args.get("possible_suggestions", []),
                "guidelinePrompts": args.get("guideline_prompts", []),
                "recommendedOrders": args.get("recommended_orders", []),
                "soapNote": {
                    "subjective": args.get("soap_subjective", ""),
                    "objective": args.get("soap_objective", ""),
                    "assessment": args.get("soap_assessment", ""),
                    "plan": args.get("soap_plan", ""),
                },
                "patient": session.patient_meta,
                "pdfBaseUrl": session.pdf_base_url,
                "detectedLanguage": (session.voice_intake or {}).get("detected_language", "Hindi"),
            }
            proposal["verificationBadge"] = verify_clinical_proposal(
                proposal, list(session.pdf_files.keys())
            )
            session.pending_proposal = proposal
            session.signed_export = None
            persist_session_state(session)
            try:
                clinical_events_for_vec = []
                for im in session.imaging_reports:
                    clinical_events_for_vec.append(
                        {
                            "event_date": im.get("scan_date", ""),
                            "modality": im.get("modality", "Imaging"),
                            "title": im.get("body_part") or im.get("modality", "Scan"),
                            "finding_summary": im.get("impression") or im.get("findings", ""),
                            "pdf_filename": im.get("source_file", ""),
                            "page_number": int(im.get("page_number", 1)),
                        }
                    )
                for cs in session.consultations:
                    clinical_events_for_vec.append(
                        {
                            "event_date": cs.get("visit_date", ""),
                            "modality": "Clinic Visit",
                            "title": cs.get("specialty") or "Consultation",
                            "finding_summary": cs.get("assessment") or cs.get("chief_complaint", ""),
                            "pdf_filename": cs.get("source_file", ""),
                            "page_number": int(cs.get("page_number", 1)),
                        }
                    )
                clinical_vector_store.index_patient_session(
                    session_id=session.session_id,
                    observations=session.raw_observations,
                    clinical_events=clinical_events_for_vec,
                    voice_intake=session.voice_intake,
                )
            except Exception as vec_exc:
                print(f"[VectorDB Index Warning] {vec_exc}")

            return (
                {
                    "status": "AWAITING_PHYSICIAN_SIGNOFF",
                    "proposalId": proposal["proposalId"],
                    "verification": proposal["verificationBadge"],
                    "note": "Sign-off pad displayed to physician. Provide a concise 3-5 bullet clinical summary with [filename p.X] citations.",
                },
                {"widgetType": "approval_gate_card", "data": proposal},
                True,
            )
            session.signed_export = None
            session.signed_pdf_bytes = None
            return (
                {
                    "status": "AWAITING_PHYSICIAN_SIGNOFF",
                    "proposalId": proposal["proposalId"],
                    "note": "Sign-off pad displayed to physician. Provide a concise 3-5 bullet clinical summary with [filename p.X] citations.",
                },
                {"widgetType": "approval_gate_card", "data": proposal},
                True,
            )

        return {"error": f"Unknown tool {name}"}, None, False

    def stream_agui_run(
        self,
        session: AgentChartSession,
        user_message: str,
        model_choice: str = "neon",
    ) -> Iterator[str]:
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        thread_id = session.session_id
        t0 = time.perf_counter()

        if model_choice == "carbon":
            session.preferred_model_key = "frontier_deep"
        else:
            session.preferred_model_key = "frontier_fast"

        yield self.encoder.encode(
            RunStartedEvent(
                type=EventType.RUN_STARTED,
                thread_id=thread_id,
                run_id=run_id,
                metadata={"coordinatorModel": MODEL_IDS[session.preferred_model_key]},
            )
        )

        triggered_interrupt = False
        interrupt_call_id: str | None = None
        active_model = MODEL_IDS["text_fast_lite"]

        def _emit_tool_step(tool_name: str, args: dict[str, Any]):
            nonlocal triggered_interrupt, interrupt_call_id
            call_id = f"tc-{uuid.uuid4().hex[:8]}"
            friendly_lbl, sub_lbl = FRIENDLY_TOOL_META.get(
                tool_name, ("Processing clinical data", active_model)
            )
            yield self.encoder.encode(
                ToolCallStartEvent(
                    type=EventType.TOOL_CALL_START,
                    tool_call_id=call_id,
                    tool_call_name=tool_name,
                    metadata={"friendlyLabel": friendly_lbl, "subagentLabel": sub_lbl},
                )
            )
            yield self.encoder.encode(
                ToolCallArgsEvent(
                    type=EventType.TOOL_CALL_ARGS,
                    tool_call_id=call_id,
                    delta=json.dumps(args, ensure_ascii=False),
                )
            )
            c_t0 = time.perf_counter()
            res_d, widget_d, is_int = self._run_tool(session, tool_name, args)
            ms = max(1, round((time.perf_counter() - c_t0) * 1000))
            serialized_res = json.dumps(res_d, ensure_ascii=False)
            yield self.encoder.encode(
                ToolCallEndEvent(
                    type=EventType.TOOL_CALL_END,
                    tool_call_id=call_id,
                    metadata={"latencyMs": ms, "friendlyLabel": friendly_lbl},
                )
            )
            yield self.encoder.encode(
                ToolCallResultEvent(
                    type=EventType.TOOL_CALL_RESULT,
                    message_id=f"toolres-{call_id}",
                    tool_call_id=call_id,
                    content=serialized_res,
                    role="tool",
                    metadata={"latencyMs": ms, "subagentLabel": sub_lbl},
                )
            )
            if widget_d is not None:
                yield self.encoder.encode(
                    CustomEvent(type=EventType.CUSTOM, name="ui_widget", value=widget_d)
                )
            if is_int:
                triggered_interrupt = True
                interrupt_call_id = call_id
            yield self.encoder.encode(
                StateSnapshotEvent(type=EventType.STATE_SNAPSHOT, snapshot=session.snapshot_dict())
            )

        def _emit_assistant_text(text: str):
            clean = (text or "").strip()
            if not clean:
                return
            msg_id = f"msg-{uuid.uuid4().hex[:10]}"
            yield self.encoder.encode(
                TextMessageStartEvent(type=EventType.TEXT_MESSAGE_START, message_id=msg_id, role="assistant")
            )
            yield self.encoder.encode(
                TextMessageContentEvent(type=EventType.TEXT_MESSAGE_CONTENT, message_id=msg_id, delta=clean)
            )
            yield self.encoder.encode(
                TextMessageEndEvent(type=EventType.TEXT_MESSAGE_END, message_id=msg_id)
            )

        try:
            from google.genai import types as genai_types

            has_files = bool(session.pdf_files)
            has_audio = session.audio_bytes is not None
            msg_lower = user_message.lower()
            wants_full_brief = (
                (has_files or has_audio)
                and (
                    session.pending_proposal is None
                    or any(k in msg_lower for k in ("brief", "summary", "review", "compile", "soap", "draft"))
                )
            )

            if not has_files and not has_audio:
                yield from _emit_assistant_text(
                    "Please upload the citizen's diagnostic lab PDFs, prescriptions, or scan reports "
                    "(or click **Try Sample Multi-Record Patient**) so I can compile a 30-second source-cited clinical brief."
                )
            elif wants_full_brief:
                # 1. Parallel Extraction + Voice Intake
                if has_files:
                    yield from _emit_tool_step("extract_diagnostic_pdfs", {})
                if has_audio and session.voice_intake is None:
                    yield from _emit_tool_step("transcribe_patient_voice_intake", {})

                # 2. Deterministic FHIR Normalization, CKD-EPI 2021 & Cross-Record Safety Rules
                yield from _emit_tool_step("normalize_to_fhir_and_detect_drift", {})

                # 3. Semantic Vector Search (ChromaDB + Gemini Embeddings) grounded strictly in real session data
                real_terms = [
                    (session.voice_intake or {}).get("english_clinical_summary") or "",
                    *[str(t.get("display_name", "")) for t in (session.normalized_fhir or {}).get("trajectories", [])],
                    *[str(a.get("title", "")) for a in (session.compiled_history or {}).get("safety_alerts", [])],
                ]
                symptoms_q = " ".join(x for x in real_terms if x).strip()
                if symptoms_q:
                    yield from _emit_tool_step("semantic_clinical_search", {"query": symptoms_q})

                # 4. Calibrated Decisions API Triage Gate
                yield from _emit_tool_step("run_calibrated_decisions_gate", {})

                # 5. Fast Structured Clinical Synthesis & SOAP Proposal via Gemini 3.5 Flash-Lite
                signoff_schema = next(
                    t["parameters"] for t in COORDINATOR_TOOLS if t["name"] == "request_clinician_signoff"
                )
                synth_context = {
                    "patient": session.patient_meta,
                    "civic_facility": session.civic_context,
                    "documents": list(session.pdf_files.keys()),
                    "voice_intake": session.voice_intake,
                    "trajectories": (session.normalized_fhir or {}).get("trajectories", []),
                    "safety_alerts": (session.compiled_history or {}).get("safety_alerts", []),
                    "medications": (session.compiled_history or {}).get("medications", []),
                    "imaging_reports": (session.compiled_history or {}).get("imaging_reports", []),
                    "conditions": (session.compiled_history or {}).get("conditions", []),
                    "decision_gate": session.decision_gate,
                }
                synth_resp = generate_content_resilient(
                    primary_model=active_model,
                    contents=(
                        "You are ConsultSync Bengaluru, a calm, strictly non-diagnostic Pre-Visit Clinical Assistant.\n"
                        "Based ONLY on the verified clinical data below, produce the structured JSON proposal for the attending doctor.\n"
                        "RULES:\n"
                        "- Cite exact filenames and 1-based page numbers from the input data.\n"
                        "- Highlight any duplicate brand/generic medications (e.g. Metformin + Glycomet), nephrotoxic NSAIDs (Diclofenac), and rising Creatinine / HbA1c drifts.\n"
                        "- Never diagnose definitively; frame recommendations as suggestions for the attending physician.\n\n"
                        f"CLINICAL_DATA:\n{json.dumps(synth_context, ensure_ascii=False)[:14000]}"
                    ),
                    config=genai_types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_json_schema=signoff_schema,
                    ),
                )
                proposal_args = json.loads(synth_resp.text or "{}")
                yield from _emit_tool_step("request_clinician_signoff", proposal_args)

                # 6. Concise doctor-facing 30-second summary with clickable [filename p.X] citations
                brief_lines = [f"**{proposal_args.get('headline', '30-Second Pre-Visit Clinical Brief')}**", ""]
                if proposal_args.get("final_verdict"):
                    brief_lines.append(proposal_args["final_verdict"])
                    brief_lines.append("")
                for ev in (proposal_args.get("chronological_history") or [])[:5]:
                    fn = ev.get("pdf_filename", "")
                    pg = ev.get("page_number", 1)
                    cite = f" [{fn} p.{pg}]" if fn else ""
                    brief_lines.append(f"- **{ev.get('date', '')} ({ev.get('category', 'Record')}):** {ev.get('event', '')}{cite}")
                brief_lines.append("")
                brief_lines.append("Please review the safety alerts, edit orders/SOAP below, and sign off to generate the **QR Referral Passport PDF** and **Spoken Kannada Care Plan**.")
                yield from _emit_assistant_text("\n".join(brief_lines))
            else:
                # Follow-up question on the compiled patient chart
                if any(k in msg_lower for k in ("double-check", "verify", "math", "sandbox", "calculation")):
                    yield from _emit_tool_step("verify_math_in_linux_sandbox", {})
                qa_ctx = {
                    "patient": session.patient_meta,
                    "trajectories": (session.normalized_fhir or {}).get("trajectories", []),
                    "safety_alerts": (session.compiled_history or {}).get("safety_alerts", []),
                    "medications": (session.compiled_history or {}).get("medications", []),
                    "imaging_reports": (session.compiled_history or {}).get("imaging_reports", []),
                }
                qa_resp = generate_content_resilient(
                    primary_model=active_model,
                    contents=(
                        f"{COORDINATOR_INSTRUCTION}\n\n"
                        f"PATIENT_CHART:\n{json.dumps(qa_ctx, ensure_ascii=False)[:10000]}\n\n"
                        f"DOCTOR_QUESTION: {user_message}"
                    ),
                )
                yield from _emit_assistant_text(qa_resp.text or "I have reviewed the uploaded chart.")

            elapsed_ms = round((time.perf_counter() - t0) * 1000)
            finish_kwargs: dict[str, Any] = {
                "type": EventType.RUN_FINISHED,
                "thread_id": thread_id,
                "run_id": run_id,
                "metadata": {
                    "totalLatencyMs": elapsed_ms,
                    "interactionId": session.last_interaction_id,
                },
            }
            if triggered_interrupt:
                finish_kwargs["outcome"] = RunFinishedInterruptOutcome(
                    interrupts=[
                        Interrupt(
                            id=f"hitl-{uuid.uuid4().hex[:8]}",
                            reason="physician_signoff_required",
                            message="Doctor review and signature required before saving.",
                            tool_call_id=interrupt_call_id,
                        )
                    ]
                )
            yield self.encoder.encode(RunFinishedEvent(**finish_kwargs))

        except Exception as exc:
            print(f"[ConsultSync Backend Error] {exc}")
            yield self.encoder.encode(
                RunErrorEvent(
                    type=EventType.RUN_ERROR,
                    message="Could not finish reviewing the reports right now. Please try again.",
                )
            )


def commit_clinician_approval(
    session: AgentChartSession,
    clinician_name: str,
    clinician_reg_id: str,
    approved_orders: list[str],
    soap_note: dict[str, str],
    hospital_name: str = "ConsultSync Outpatient Medical Center",
) -> dict[str, Any]:
    signed_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    proposal = session.pending_proposal or {}
    trajectories = session.normalized_fhir["trajectories"] if session.normalized_fhir else []

    # Build chronological history from proposal or fallback to compiled_history timeline
    chrono = proposal.get("chronologicalHistory") or []
    if not chrono and session.compiled_history:
        for ev in session.compiled_history.get("timeline") or []:
            chrono.append(
                {
                    "date": ev.get("date", "-"),
                    "category": ev.get("category", "Record"),
                    "event": ev.get("summary") or ev.get("title") or "",
                    "pdf_filename": ev.get("filename", ""),
                    "page_number": ev.get("page_number", 1),
                }
            )

    pdf_bytes = build_monochrome_clinical_pdf(
        hospital_name=hospital_name,
        clinician_name=clinician_name.strip(),
        clinician_reg_id=clinician_reg_id.strip(),
        signed_at=signed_at,
        patient=session.patient_meta,
        chronological_history=chrono,
        trajectories=trajectories,
        final_verdict=proposal.get("finalVerdict") or proposal.get("headline") or "",
        possible_suggestions=proposal.get("possibleSuggestions") or [],
        approved_orders=approved_orders,
        soap_note=soap_note,
        civic_context=session.civic_context,
        session_id=session.session_id,
    )
    session.signed_pdf_bytes = pdf_bytes
    try:
        sdir = PERSIST_ROOT / session.session_id
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "signed_summary.pdf").write_bytes(pdf_bytes)
    except Exception:
        pass

    # Build immutable AI-vs-Doctor Sign-Off Audit Trail
    ai_soap = proposal.get("soapNote") or {}
    edited_fields = [
        k
        for k in ("subjective", "objective", "assessment", "plan")
        if (ai_soap.get(k, "") or "").strip() != (soap_note.get(k, "") or "").strip()
    ]
    ai_orders = [o.get("label", "") for o in (proposal.get("recommendedOrders") or []) if o.get("label")]
    added_orders = [o for o in approved_orders if o not in ai_orders]
    removed_orders = [o for o in ai_orders if o not in approved_orders]

    audit_trail = {
        "signedAt": signed_at,
        "signedBy": clinician_name.strip(),
        "clinicianRegId": clinician_reg_id.strip(),
        "aiProposedSoap": ai_soap,
        "clinicianFinalSoap": soap_note,
        "editedSoapFields": edited_fields,
        "aiProposedOrders": ai_orders,
        "clinicianApprovedOrders": approved_orders,
        "addedOrders": added_orders,
        "removedOrders": removed_orders,
    }

    record = {
        "status": "signed",
        "signedAt": signed_at,
        "signedBy": clinician_name.strip(),
        "hospitalName": hospital_name.strip() or "ConsultSync Outpatient Medical Center",
        "approvedOrders": approved_orders,
        "auditTrail": audit_trail,
        "pdfExportUrl": f"/api/agent/export-pdf/{session.session_id}",
        "fhirBundle": (
            session.compiled_history["fhir_bundle"]
            if session.compiled_history
            else (session.normalized_fhir["fhir_bundle"] if session.normalized_fhir else None)
        ),
    }
    session.signed_export = record
    persist_session_state(session)
    return record
