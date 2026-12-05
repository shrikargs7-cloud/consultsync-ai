"""Tests for Citizen-First Bengaluru Civic Governance, Ward Mode, QR Referral Passport & Sample Packet."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agents import SESSIONS, create_or_update_session
from app import app
from civic_governance import get_facility_by_id
from pdf_exporter import build_monochrome_clinical_pdf
from sample_packet import build_sample_patient_files

client = TestClient(app)


def test_list_bengaluru_facilities_and_switch_context():
    res = client.get("/api/civic/facilities")
    assert res.status_code == 200
    data = res.json()
    assert data["city"] == "Bengaluru"
    assert len(data["facilities"]) >= 6
    assert any("Rajarajeshwari Nagar" in f["facility_name"] for f in data["facilities"])

    sess_res = client.post("/api/agent/session")
    assert sess_res.status_code == 200
    sid = sess_res.json()["sessionId"]

    ctx_res = client.post(
        "/api/civic/context",
        json={"session_id": sid, "facility_id": "bbmp-jayanagar-153"},
    )
    assert ctx_res.status_code == 200
    ws = ctx_res.json()
    assert ws["civicContext"]["ward_number"] == "Ward 153"
    assert ws["civicContext"]["referral_hub"] == "Victoria Hospital (BMCRI)"


def test_bbmp_governance_metrics_live_increment_and_zero_pii():
    before = client.get("/api/civic/governance-metrics").json()
    before_total = before["summaryKpis"]["totalConsultsSynthesized"]

    sess = create_or_update_session(session_id="test_civic_blr_live")
    sess.civic_context = get_facility_by_id("bbmp-rr-nagar-160")
    sess.patient_meta = {
        "name": "Secret Patient Name",
        "age": 58,
        "sex": "M",
        "abha_id": "91-9999-8888-7777",
    }
    sess.normalized_fhir = {
        "trajectories": [
            {"canonical_key": "creatinine", "is_drift_alert": True, "severity": "critical"},
            {"canonical_key": "hba1c", "is_drift_alert": True, "severity": "warning"},
        ]
    }
    sess.compiled_history = {
        "safety_alerts": [{"title": "Duplicate Metformin", "severity": "critical"}]
    }
    sess.pdf_files = {"lab1.pdf": b"%PDF", "lab2.pdf": b"%PDF"}

    try:
        res = client.get("/api/civic/governance-metrics")
        assert res.status_code == 200
        after = res.json()
        assert after["summaryKpis"]["totalConsultsSynthesized"] == before_total + 1
        assert after["liveTelemetry"]["liveConsultsProcessed"] >= 1
        # DPDP Act 2023 check: zero PII leaked into governance telemetry
        raw_text = str(after)
        assert "Secret Patient Name" not in raw_text
        assert "91-9999-8888-7777" not in raw_text
    finally:
        SESSIONS.pop("test_civic_blr_live", None)


def test_qr_referral_passport_pdf_and_bengaluru_sample_packet():
    files = build_sample_patient_files()
    assert len(files) == 4
    assert any("BBMP_NammaClinic" in fn for fn in files)

    pdf_bytes = build_monochrome_clinical_pdf(
        hospital_name="BBMP Namma Clinic — Rajarajeshwari Nagar",
        clinician_name="Dr. S. Rao",
        clinician_reg_id="KMC-55120",
        signed_at="2026-12-01 17:00 UTC",
        patient={"name": "R. Kulkarni", "age": 58, "sex": "M", "abha_id": "91-4821-7734-1092"},
        chronological_history=[],
        trajectories=[],
        final_verdict="Early CKD drift with duplicate Metformin and NSAID risk.",
        possible_suggestions=["Stop Diclofenac", "Order UACR"],
        approved_orders=["Urine Albumin-to-Creatinine Ratio (UACR)", "Discontinue Glycomet duplicate"],
        soap_note={
            "subjective": "Fatigue and knee pain",
            "objective": "Creatinine 1.38 mg/dL, HbA1c 6.9%",
            "assessment": "T2DM with early renal drift",
            "plan": "Refer to Victoria Hospital Nephrology with QR passport",
        },
        civic_context=get_facility_by_id("bbmp-rr-nagar-160"),
        session_id="blr-qr-test",
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 2500
