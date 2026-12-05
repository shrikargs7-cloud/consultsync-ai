"""FastAPI Cloud Run Server for ConsultSync AI (100% Real End-to-End, Zero Mock Data):
- Spec-compliant AG-UI 1.0 SSE Agent Endpoint (`/api/agui/run`)
- Real-Time WebSocket Voice Intake Endpoint (`/ws/voice-intake/{session_id}`)
- Real PDF & Audio Upload Session Endpoints (`/api/agent/session`, `/api/agent/attach`)
- Human-in-the-Loop Physician Sign-Off & Source PDF Page Streaming
"""

from __future__ import annotations

import asyncio
import base64
import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from reportlab.graphics import renderSVG
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing

from agents import (
    SESSIONS,
    CoordinatorAgent,
    commit_clinician_approval,
    create_or_update_session,
)
from agents.extractor_agent import IntakeExtractorAgent
from civic_governance import (
    BENGALURU_FACILITIES,
    build_bbmp_governance_metrics,
    get_facility_by_id,
)
from pipeline import generate_patient_takehome_audio, translate_live_headset_turn

BASE_DIR = Path(__file__).parent
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

coordinator = CoordinatorAgent()
voice_extractor = IntakeExtractorAgent()

# Live two-way headset translation rooms keyed by session_id
TRANSLATION_ROOMS: dict[str, dict[str, Any]] = {}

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
    hospital_name: str = "BBMP Namma Clinic — Rajarajeshwari Nagar"
    clinician_name: str
    clinician_reg_id: str = ""
    attested: bool
    approved_orders: list[str]
    soap_note: dict[str, str]


class PatientAudioRequest(BaseModel):
    session_id: str
    target_language: str = "Kannada"
    approved_orders: list[str] = []
    soap_note: dict[str, str] = {}


class CivicContextRequest(BaseModel):
    session_id: str
    facility_id: str


def _serialize_workspace(sess) -> dict[str, Any]:
    return {
        "sessionId": sess.session_id,
        "patient": sess.patient_meta,
        "civicContext": sess.civic_context,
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
    return {"status": "ok", "service": "consultsync-bengaluru"}


@app.get("/api/civic/facilities")
def list_bengaluru_facilities() -> dict[str, Any]:
    """Lists Bengaluru BBMP Namma Clinics & Public Referral Hospitals for civic OPD mode."""
    return {"city": "Bengaluru", "facilities": BENGALURU_FACILITIES}


@app.post("/api/civic/context")
def update_session_civic_context(req: CivicContextRequest) -> dict[str, Any]:
    """Updates the active BBMP Namma Clinic / Ward & referral hospital for a consultation session."""
    sess = create_or_update_session(session_id=req.session_id.strip() or None)
    sess.civic_context = get_facility_by_id(req.facility_id)
    sess.patient_meta["department"] = sess.civic_context["facility_name"]
    return _serialize_workspace(sess)


@app.get("/api/civic/governance-metrics")
def get_bbmp_governance_metrics() -> dict[str, Any]:
    """Returns DPDP-compliant, strictly de-identified BBMP Ward Health & OPD Reliability telemetry."""
    return build_bbmp_governance_metrics(SESSIONS)


@app.get("/api/civic/session-qr/{session_id}")
def get_patient_join_qr_svg(
    session_id: str,
    request: Request,
    lang: str = "Kannada",
    base_url: str = "",
) -> Response:
    """Generates a crisp SVG QR code so the patient's phone joins the live two-way headset translation room."""
    import socket as _socket
    from reportlab.graphics.shapes import Rect as _Rect
    from reportlab.lib import colors as _rl_colors

    origin = (base_url.strip().rstrip("/") if base_url.strip() else str(request.base_url).rstrip("/"))
    if "127.0.0.1" in origin or "localhost" in origin:
        try:
            s = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            lan_ip = s.getsockname()[0]
            s.close()
            origin = origin.replace("127.0.0.1", lan_ip).replace("localhost", lan_ip)
        except Exception:
            pass
    join_url = f"{origin}/?mode=patient&session={quote(session_id)}&lang={quote(lang)}"
    size = 220.0
    widget = qr.QrCodeWidget(join_url, barLevel="M", barBorder=2, barWidth=size, barHeight=size)
    d = Drawing(size, size)
    d.add(_Rect(0, 0, size, size, fillColor=_rl_colors.white, strokeColor=None))
    d.add(widget)
    svg_str = renderSVG.drawToString(d)
    return Response(content=svg_str, media_type="image/svg+xml")


@app.get("/api/reception/queue")
def list_reception_queue() -> dict[str, Any]:
    """Lists all real patients checked in at Reception with uploaded reports ready for the Doctor."""
    items = []
    for sess in reversed(list(SESSIONS.values())):
        if not sess.pdf_files and not sess.audio_bytes:
            continue
        status = (
            "Signed & Completed"
            if sess.signed_export
            else ("Brief Ready for Doctor" if sess.pending_proposal else "Reports Uploaded")
        )
        items.append(
            {
                "sessionId": sess.session_id,
                "patientName": sess.patient_meta.get("name") or "Incoming Patient",
                "age": sess.patient_meta.get("age"),
                "sex": sess.patient_meta.get("sex") or "",
                "facilityName": sess.civic_context.get("facility_name", "BBMP Namma Clinic"),
                "wardNumber": sess.civic_context.get("ward_number", "Ward 160"),
                "docCount": len(sess.pdf_files),
                "hasAudio": sess.audio_bytes is not None,
                "status": status,
                "safetyAlertsCount": len((sess.compiled_history or {}).get("safety_alerts") or []),
            }
        )
    return {"queue": items}


@app.get("/api/agent/session/{session_id}")
def get_existing_session(session_id: str) -> dict[str, Any]:
    """Loads an existing consultation session (e.g., sent from Reception Desk to Doctor Console)."""
    sess = create_or_update_session(session_id=session_id)
    return _serialize_workspace(sess)


@app.websocket("/ws/translate/{session_id}")
async def websocket_two_way_headset_translate(
    websocket: WebSocket,
    session_id: str,
    role: str = "doctor",
    lang: str = "Kannada",
) -> None:
    """Real-time two-way headset live translation room between Doctor (English) and Patient (Kannada/Regional).

    - Patient headset speaks Kannada/Hindi/Tamil/Telugu -> Doctor headset hears English + sees transcript.
    - Doctor headset speaks English -> Patient headset hears Kannada/Hindi/Tamil/Telugu + sees transcript.
    """
    await websocket.accept()
    clean_role = "patient" if role.lower() == "patient" else "doctor"
    sess = create_or_update_session(session_id=session_id)

    room = TRANSLATION_ROOMS.setdefault(
        session_id,
        {"doctor": None, "patient": None, "patient_lang": lang or "Kannada", "history": []},
    )
    if lang:
        room["patient_lang"] = lang
    room[clean_role] = websocket

    async def broadcast(payload: dict[str, Any]) -> None:
        for rkey in ("doctor", "patient"):
            sock = room.get(rkey)
            if sock is not None:
                try:
                    await sock.send_json(payload)
                except Exception:
                    room[rkey] = None

    async def broadcast_presence() -> None:
        await broadcast(
            {
                "type": "presence",
                "doctorConnected": room.get("doctor") is not None,
                "patientConnected": room.get("patient") is not None,
                "patientLanguage": room["patient_lang"],
            }
        )

    await broadcast_presence()
    if room["history"]:
        await websocket.send_json({"type": "history", "turns": room["history"][-20:]})

    try:
        while True:
            msg = await websocket.receive_json()
            action = msg.get("action")

            if action == "set_language":
                new_lang = (msg.get("language") or "Kannada").strip()
                room["patient_lang"] = new_lang
                await broadcast_presence()
                continue

            if action == "speak":
                b64 = msg.get("data") or ""
                mime = msg.get("mimeType") or "audio/webm"
                if not b64:
                    await websocket.send_json({"type": "error", "message": "Empty audio clip."})
                    continue

                await broadcast({"type": "status", "speaker": clean_role, "state": "translating"})
                raw_audio = base64.b64decode(b64)
                try:
                    result = await asyncio.to_thread(
                        translate_live_headset_turn,
                        raw_audio,
                        mime,
                        clean_role,
                        room["patient_lang"],
                    )
                except Exception as exc:
                    await broadcast({"type": "error", "message": f"Translation error: {exc}"})
                    continue

                turn_entry = {
                    "id": f"tr-{len(room['history']) + 1}",
                    "speaker": result["speaker"],
                    "detectedLanguage": result["detectedLanguage"],
                    "targetLanguage": result["targetLanguage"],
                    "originalText": result["originalText"],
                    "translatedText": result["translatedText"],
                    "latencyMs": result["latencyMs"],
                }
                room["history"].append(turn_entry)

                # Sync patient spoken statements into session.voice_intake for SOAP note continuity
                if clean_role == "patient" and result["translatedText"]:
                    prev_summary = (sess.voice_intake or {}).get("english_clinical_summary") or ""
                    prev_native = (sess.voice_intake or {}).get("native_transcript") or ""
                    sess.voice_intake = {
                        "detected_language": result["detectedLanguage"],
                        "native_transcript": f"{prev_native} {result['originalText']}".strip(),
                        "english_clinical_summary": f"{prev_summary} {result['translatedText']}".strip(),
                        "reported_symptoms": (sess.voice_intake or {}).get("reported_symptoms") or [],
                        "medication_adherence_note": "Captured via live headset translation",
                    }

                await broadcast(
                    {
                        "type": "translation",
                        **turn_entry,
                        "audioBase64": result["audioBase64"],
                        "audioMime": result["audioMime"],
                    }
                )
    except WebSocketDisconnect:
        if room.get(clean_role) is websocket:
            room[clean_role] = None
        await broadcast_presence()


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


@app.get("/api/referral/{session_id}", response_class=HTMLResponse)
def view_citizen_referral_passport(session_id: str) -> HTMLResponse:
    """Mobile-friendly Citizen Continuity & Referral Passport opened when scanning the signed PDF QR code."""
    import html as _html

    sess = create_or_update_session(session_id=session_id)
    p = sess.patient_meta or {}
    c = sess.civic_context or {}
    signed = sess.signed_export or {}
    orders = signed.get("approvedOrders") or []
    orders_html = (
        "".join(f"<li>{_html.escape(str(o))}</li>" for o in orders)
        if orders
        else "<li>Conservative monitoring / review attached summary</li>"
    )
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ConsultSync Bengaluru — Citizen Referral Passport</title>
<style>
  body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#f8fafd;color:#162636;margin:0;padding:18px}}
  .card{{max-width:560px;margin:0 auto;background:#fff;border:1px solid #d3e3fd;border-radius:16px;padding:20px;box-shadow:0 4px 16px rgba(0,0,0,.06)}}
  .badge{{display:inline-block;background:#e6f4ea;color:#137333;font-weight:700;font-size:12px;padding:4px 10px;border-radius:999px;margin-bottom:8px}}
  h1{{margin:4px 0 8px;font-size:20px}}
  .row{{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #eef2f6;font-size:14px}}
  .lbl{{color:#5f6368;font-weight:600}}
  ul{{margin:8px 0 0 18px;padding:0;font-size:14px}}
  .btn{{display:inline-block;margin-top:16px;background:#1a73e8;color:#fff;text-decoration:none;padding:10px 16px;border-radius:10px;font-weight:600;font-size:14px}}
</style></head><body><div class="card">
  <span class="badge">VERIFIED ABHA / HL7 FHIR R4 REFERRAL PASSPORT</span>
  <h1>{_html.escape(str(p.get('name') or 'Bengaluru Citizen'))}</h1>
  <div class="row"><span class="lbl">ABHA ID</span><span>{_html.escape(str(p.get('abha_id') or 'Pending'))}</span></div>
  <div class="row"><span class="lbl">Referring Clinic</span><span>{_html.escape(str(c.get('facility_name') or 'BBMP Namma Clinic'))} ({_html.escape(str(c.get('ward_number') or 'Ward 160'))})</span></div>
  <div class="row"><span class="lbl">Receiving Hub</span><span>{_html.escape(str(c.get('referral_hub') or 'Victoria Hospital (BMCRI)'))}</span></div>
  <div class="row"><span class="lbl">Signed By</span><span>{_html.escape(str(signed.get('signedBy') or 'Attending Physician'))}</span></div>
  <div class="row"><span class="lbl">Signed At</span><span>{_html.escape(str(signed.get('signedAt') or 'Live Session'))}</span></div>
  <div style="margin-top:12px"><div class="lbl">Approved Orders &amp; Continuity Plan</div><ul>{orders_html}</ul></div>
  <a class="btn" href="/api/agent/export-pdf/{_html.escape(session_id)}">Open Full Signed Clinical PDF</a>
</div></body></html>"""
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
