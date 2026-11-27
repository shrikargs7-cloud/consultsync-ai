"""Tests for pure end-to-end AG-UI 1.0 EventEncoder serialization, session lifecycle, and sign-off gate."""

import io
import json

from ag_ui.core import (
    CustomEvent,
    EventType,
    Interrupt,
    RunFinishedEvent,
    RunFinishedInterruptOutcome,
    RunStartedEvent,
    StateSnapshotEvent,
)
from fastapi.testclient import TestClient

from app import app, coordinator


def test_agui_event_encoder_camel_case_serialization():
    e1 = coordinator.encoder.encode(
        RunStartedEvent(type=EventType.RUN_STARTED, thread_id="t-1", run_id="r-1")
    )
    assert e1.startswith("data: ")
    parsed = json.loads(e1[6:].strip())
    assert parsed["type"] == "RUN_STARTED"
    assert parsed["threadId"] == "t-1"
    assert parsed["runId"] == "r-1"

    e2 = coordinator.encoder.encode(
        CustomEvent(type=EventType.CUSTOM, name="ui_widget", value={"widgetType": "voice_card"})
    )
    p2 = json.loads(e2[6:].strip())
    assert p2["type"] == "CUSTOM"
    assert p2["value"]["widgetType"] == "voice_card"

    e3 = coordinator.encoder.encode(
        StateSnapshotEvent(type=EventType.STATE_SNAPSHOT, snapshot={"sessionId": "s-101"})
    )
    p3 = json.loads(e3[6:].strip())
    assert p3["type"] == "STATE_SNAPSHOT"
    assert p3["snapshot"]["sessionId"] == "s-101"

    e4 = coordinator.encoder.encode(
        RunFinishedEvent(
            type=EventType.RUN_FINISHED,
            thread_id="t-1",
            run_id="r-1",
            outcome=RunFinishedInterruptOutcome(
                interrupts=[
                    Interrupt(
                        id="hitl-1",
                        reason="physician_signoff_required",
                        message="Doctor sign-off required.",
                        tool_call_id="call-1",
                    )
                ]
            ),
        )
    )
    p4 = json.loads(e4[6:].strip())
    assert p4["type"] == "RUN_FINISHED"
    assert p4["outcome"]["type"] == "interrupt"
    assert len(p4["outcome"]["interrupts"]) == 1


def test_clean_session_upload_and_approval_gate():
    tc = TestClient(app)
    assert tc.get("/healthz").json()["status"] == "ok"

    # Fresh session starts completely empty with zero mock data
    ws = tc.post("/api/agent/session").json()
    sid = ws["sessionId"]
    assert ws["pdfs"] == []
    assert ws["hasAudio"] is False
    assert ws["patient"]["name"] == ""

    # Attach real PDF bytes via multipart upload
    attach_res = tc.post(
        "/api/agent/attach",
        data={"session_id": sid},
        files=[("pdfs", ("lab_visit.pdf", io.BytesIO(b"%PDF-1.4\n%%EOF\n"), "application/pdf"))],
    )
    assert attach_res.status_code == 200
    assert len(attach_res.json()["pdfs"]) == 1

    # Safety gate blocks unsigned approval
    bad = tc.post(
        "/api/agent/approve",
        json={
            "session_id": sid,
            "clinician_name": "",
            "attested": False,
            "approved_orders": [],
            "soap_note": {"subjective": "s", "objective": "o", "assessment": "a", "plan": "p"},
        },
    )
    assert bad.status_code == 400

    ok = tc.post(
        "/api/agent/approve",
        json={
            "session_id": sid,
            "hospital_name": "City General Hospital",
            "clinician_name": "Dr. K. Rao",
            "clinician_reg_id": "NMC-2048",
            "attested": True,
            "approved_orders": ["Spot Urine UACR"],
            "soap_note": {"subjective": "s", "objective": "o", "assessment": "a", "plan": "p"},
        },
    )
    assert ok.status_code == 200
    assert ok.json()["signedBy"] == "Dr. K. Rao"
    pdf_url = ok.json()["pdfExportUrl"]
    pdf_resp = tc.get(pdf_url)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.content[:5] == b"%PDF-"

    # Multi-document image upload (prescription photo) + patient history endpoint
    img_res = tc.post(
        "/api/agent/attach",
        data={"session_id": sid},
        files=[("documents", ("rx_photo.jpg", io.BytesIO(b"\xff\xd8\xff\xe0test"), "image/jpeg"))],
    )
    assert img_res.status_code == 200
    assert len(img_res.json()["pdfs"]) == 2

    hist = tc.get(f"/api/patient/{sid}/history")
    assert hist.status_code == 200
    assert hist.json()["sessionId"] == sid
    assert hist.json()["signedExport"]["signedBy"] == "Dr. K. Rao"

    # Sample patient packet download (.zip) & 1-click load into session
    z = tc.get("/api/sample-packet.zip")
    assert z.status_code == 200
    assert z.headers["content-type"] == "application/zip"
    assert len(z.content) > 500

    loaded = tc.post("/api/agent/load-sample-packet")
    assert loaded.status_code == 200
    assert len(loaded.json()["pdfs"]) == 4
