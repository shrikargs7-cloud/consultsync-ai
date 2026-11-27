"""FastAPI Cloud Run Server for ConsultSync AI (100% Real End-to-End, Zero Mock Data):
- Spec-compliant AG-UI 1.0 SSE Agent Endpoint (`/api/agui/run`)
- Real-Time WebSocket Voice Intake Endpoint (`/ws/voice-intake/{session_id}`)
- Real PDF & Audio Upload Session Endpoints (`/api/agent/session`, `/api/agent/attach`)
- Human-in-the-Loop Physician Sign-Off & Source PDF Page Streaming
"""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agents import (
    SESSIONS,
    CoordinatorAgent,
    commit_clinician_approval,
    create_or_update_session,
)
from agents.extractor_agent import IntakeExtractorAgent
from pipeline import generate_patient_takehome_audio
from sample_packet import build_sample_packet_zip, build_sample_patient_files

BASE_DIR = Path(__file__).parent
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

coordinator = CoordinatorAgent()
voice_extractor = IntakeExtractorAgent()

app = FastAPI(
    title="ConsultSync AI",
    description="End-to-End Pre-Visit Clinical Copilot on AG-UI + Gemini 4 + Cloud Run",
    version="3.1.0",
)

if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


class AgUiRunRequest(BaseModel):
    session_id: str
    message: str
    model_choice: str = "neon"  # "neon" | "carbon"


class ApproveProposalRequest(BaseModel):
    session_id: str
    hospital_name: str = "ConsultSync Outpatient Medical Center"
    clinician_name: str
    clinician_reg_id: str = ""
    attested: bool
    approved_orders: list[str]
    soap_note: dict[str, str]


class PatientAudioRequest(BaseModel):
    session_id: str
    target_language: str = "Hindi"
    approved_orders: list[str] = []
    soap_note: dict[str, str] = {}


def _serialize_workspace(sess) -> dict[str, Any]:
    return {
        "sessionId": sess.session_id,
        "patient": sess.patient_meta,
        "pdfBaseUrl": sess.pdf_base_url,
        "pdfs": [
            {
                "filename": fname,
                "sizeKb": max(1, round(len(raw) / 1024, 1)),
                "url": f"{sess.pdf_base_url}/{fname}",
            }
            for fname, raw in sess.pdf_files.items()
        ],
        "hasAudio": sess.audio_bytes is not None,
        "audioLabel": sess.audio_label,
        "audioUrl": f"/api/audio/{sess.session_id}" if sess.audio_bytes is not None else None,
        "snapshot": sess.snapshot_dict(),
    }


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "consultsync-ai"}


@app.post("/api/agent/session")
def create_fresh_session() -> dict[str, Any]:
    """Creates a clean, empty consultation session with zero pre-populated mock data."""
    sess = create_or_update_session()
    return _serialize_workspace(sess)


@app.post("/api/agent/attach")
async def attach_patient_files(
    session_id: str = Form(default=""),
    pdfs: list[UploadFile] = File(default=[]),
    documents: list[UploadFile] = File(default=[]),
    audio: UploadFile | None = File(default=None),
) -> dict[str, Any]:
    pdf_map: dict[str, bytes] = {}
    mime_map: dict[str, str] = {}
    for f in [*pdfs, *documents]:
        safe_name = Path(f.filename or "medical_record.pdf").name
        raw = await f.read()
        if raw:
            pdf_map[safe_name] = raw
            guessed = f.content_type or mimetypes.guess_type(safe_name)[0] or "application/pdf"
            mime_map[safe_name] = guessed

    aud_bytes: bytes | None = None
    aud_mime = "audio/webm"
    aud_label = ""
    if audio is not None:
        raw_aud = await audio.read()
        if raw_aud:
            aud_bytes = raw_aud
            aud_mime = audio.content_type or "audio/webm"
            aud_label = Path(audio.filename or "patient_voice.webm").name

    if not pdf_map and aud_bytes is None:
        raise HTTPException(
            status_code=400,
            detail="Please select at least one clinical document (lab PDF, prescription, scan, or consultation) or voice recording.",
        )

    sess = create_or_update_session(
        session_id=session_id.strip() or None,
        pdf_files=pdf_map or None,
        document_mimes=mime_map or None,
        audio_bytes=aud_bytes,
        audio_mime=aud_mime,
        audio_label=aud_label,
    )

    session_dir = UPLOADS_DIR / sess.session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    for fname, raw in pdf_map.items():
        (session_dir / fname).write_bytes(raw)
    if aud_bytes is not None:
        (session_dir / (aud_label or "patient_voice.bin")).write_bytes(aud_bytes)

    return _serialize_workspace(sess)


@app.post("/api/agui/run")
def run_agui_agent_stream(req: AgUiRunRequest) -> StreamingResponse:
    """Streams official AG-UI 1.0 protocol events (`text/event-stream`) to the React frontend."""
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    sess = create_or_update_session(session_id=req.session_id.strip() or None)
    return StreamingResponse(
        coordinator.stream_agui_run(sess, req.message.strip(), model_choice=req.model_choice),
        media_type=coordinator.encoder.get_content_type(),
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.websocket("/ws/voice-intake/{session_id}")
async def websocket_voice_intake(websocket: WebSocket, session_id: str) -> None:
    """Real-time WebSocket endpoint receiving live microphone audio chunks from React and returning
    Gemini 4 Hydrogen native audio transcription + clinical English translation.
    """
    await websocket.accept()
    sess = create_or_update_session(session_id=session_id)
    chunks = bytearray()
    mime_type = "audio/webm"

    try:
        while True:
            msg = await websocket.receive_json()
            action = msg.get("action")
            if action == "chunk":
                mime_type = msg.get("mimeType") or mime_type
                b64 = msg.get("data", "")
                if b64:
                    chunks.extend(base64.b64decode(b64))
                await websocket.send_json({"status": "buffering", "bytesReceived": len(chunks)})
            elif action == "commit":
                if not chunks:
                    await websocket.send_json({"status": "error", "message": "No audio recorded."})
                    continue
                sess.audio_bytes = bytes(chunks)
                sess.audio_mime_type = mime_type
                sess.audio_label = "live_voice_note.webm"
                await websocket.send_json({"status": "transcribing"})
                intake = voice_extractor.transcribe_voice(sess.audio_bytes, sess.audio_mime_type)
                sess.voice_intake = intake
                chunks.clear()
                await websocket.send_json({"status": "completed", "voiceIntake": intake})
    except WebSocketDisconnect:
        return


@app.post("/api/agent/approve")
def approve_proposal(req: ApproveProposalRequest) -> dict[str, Any]:
    if not req.attested or not req.clinician_name.strip():
        raise HTTPException(
            status_code=400,
            detail="Please enter the reviewing doctor's name and tick the confirmation box.",
        )

    sess = SESSIONS.get(req.session_id) or create_or_update_session(session_id=req.session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="Session not found.")

    return commit_clinician_approval(
        session=sess,
        clinician_name=req.clinician_name,
        clinician_reg_id=req.clinician_reg_id,
        approved_orders=req.approved_orders,
        soap_note=req.soap_note,
        hospital_name=req.hospital_name,
    )


@app.get("/api/agent/export-pdf/{session_id}")
def download_signed_clinical_pdf(session_id: str, download: bool = False) -> StreamingResponse:
    """Streams the clean monochrome black-and-white hospital consultation PDF."""
    sess = SESSIONS.get(session_id)
    pdf_bytes = sess.signed_pdf_bytes if sess else None
    if not pdf_bytes:
        disk_pdf = UPLOADS_DIR / Path(session_id).name / "signed_summary.pdf"
        if disk_pdf.exists():
            pdf_bytes = disk_pdf.read_bytes()
    if not pdf_bytes:
        raise HTTPException(status_code=404, detail="Signed clinical PDF not ready. Approve the note first.")
    p_name = (sess.patient_meta.get("name") if sess else None) or "Patient"
    p_slug = p_name.replace(" ", "_").replace(".", "")
    disposition = "attachment" if download else "inline"
    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="Consultation_Summary_{p_slug}.pdf"',
        },
    )


@app.get("/api/sample-packet.zip")
def download_sample_packet() -> StreamingResponse:
    """Downloads a 4-file multi-record synthetic patient packet (2 Labs + Rx + USG Scan) for judges."""
    zip_bytes = build_sample_packet_zip()
    return StreamingResponse(
        iter([zip_bytes]),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="ConsultSync_Sample_Patient_Packet.zip"'},
    )


@app.post("/api/agent/load-sample-packet")
def load_sample_packet(session_id: str = "") -> dict[str, Any]:
    """Attaches the 4 synthetic multi-record clinical PDFs directly into a live session for 1-click judging."""
    files = build_sample_patient_files()
    mimes = {fn: "application/pdf" for fn in files}
    sess = create_or_update_session(
        session_id=session_id.strip() or None,
        pdf_files=files,
        document_mimes=mimes,
    )
    session_dir = UPLOADS_DIR / sess.session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    for fname, raw in files.items():
        (session_dir / fname).write_bytes(raw)
    return _serialize_workspace(sess)


@app.post("/api/agent/patient-audio")
def create_patient_takehome_audio(req: PatientAudioRequest) -> dict[str, Any]:
    """Generates a native-language spoken take-home care summary via Gemini 3.5 Flash-Lite + 3.8 TTS."""
    sess = create_or_update_session(session_id=req.session_id)
    out = generate_patient_takehome_audio(
        soap_note=req.soap_note,
        approved_orders=req.approved_orders,
        target_language=req.target_language,
        patient_name=sess.patient_meta.get("name") or "Patient",
    )
    sess.takehome_audio_bytes = out["audioBytes"]
    sess.takehome_audio_mime = out["audioMime"]
    sess.takehome_audio_meta = {
        "language": out["language"],
        "scriptText": out["scriptText"],
        "ttsModel": out["ttsModel"],
        "latencyMs": out["latencyMs"],
        "hasAudio": out["audioBytes"] is not None,
        "audioUrl": f"/api/patient/{sess.session_id}/takehome-audio" if out["audioBytes"] else None,
    }
    return sess.takehome_audio_meta


@app.get("/api/patient/{session_id}/takehome-audio")
def serve_takehome_audio(session_id: str) -> StreamingResponse:
    sess = SESSIONS.get(session_id)
    if not sess or not sess.takehome_audio_bytes:
        raise HTTPException(status_code=404, detail="Take-home patient audio not generated yet.")
    return StreamingResponse(
        iter([sess.takehome_audio_bytes]),
        media_type=sess.takehome_audio_mime,
        headers={"Content-Disposition": 'inline; filename="patient_care_plan.wav"'},
    )


@app.get("/api/patient/{session_id}/history")
def get_patient_medical_history(session_id: str) -> dict[str, Any]:
    """Returns the compiled longitudinal patient medical history & HL7 FHIR R4 Bundle."""
    sess = create_or_update_session(session_id=session_id)
    return {
        "sessionId": sess.session_id,
        "patient": sess.patient_meta,
        "documents": sess.extracted_pdfs_meta,
        "medicalHistory": sess.compiled_history,
        "signedExport": sess.signed_export,
    }


@app.get("/api/audio/{session_id}")
def serve_session_audio(session_id: str) -> StreamingResponse:
    sess = SESSIONS.get(session_id)
    if not sess or not sess.audio_bytes:
        raise HTTPException(status_code=404, detail="No audio recorded for this session.")
    return StreamingResponse(iter([sess.audio_bytes]), media_type=sess.audio_mime_type)


@app.get("/api/pdf/{session_id}/{filename}")
def serve_pdf_inline(session_id: str, filename: str) -> FileResponse:
    safe_session = Path(session_id).name
    safe_name = Path(filename).name
    target = UPLOADS_DIR / safe_session / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Document not found: {safe_name}")

    media_type = mimetypes.guess_type(safe_name)[0] or "application/pdf"
    return FileResponse(
        target,
        media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
    )


@app.get("/")
def serve_spa_root() -> FileResponse:
    dist_index = FRONTEND_DIST / "index.html"
    if not dist_index.exists():
        raise HTTPException(status_code=503, detail="Frontend bundle not built. Run npm run build in frontend/.")
    return FileResponse(dist_index)
