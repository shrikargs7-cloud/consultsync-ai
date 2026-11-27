"""Golden reference & Red-Team safety test suite for ConsultSync AI:
- Published CKD-EPI 2021 eGFR reference values (NEJM 2021)
- Wrong-patient identity reconciliation & quarantine
- Tiered declarative safety rules (monitor / review_dose / contraindicated)
- HL7 FHIR R4 Observation provenance invariants
- Corrupt/empty upload resilience & AI-vs-Doctor sign-off audit trail
"""

from __future__ import annotations

import io

from fastapi.testclient import TestClient

from app import app
from clinical_engine import (
    calculate_ckd_epi_2021_egfr,
    compile_patient_medical_history,
    reconcile_patient_identity,
)


def test_golden_ckd_epi_2021_published_reference_values():
    """Verify race-free CKD-EPI 2021 equation against published NEJM 2021 reference outputs (±0.5)."""
    # 58M, SCr 0.90 mg/dL -> ~98.6 mL/min/1.73m²
    assert abs(calculate_ckd_epi_2021_egfr(0.90, age=58, sex="M") - 98.6) <= 0.5
    # 58M, SCr 1.38 mg/dL -> ~59.1 mL/min/1.73m² (CKD G3a)
    assert abs(calculate_ckd_epi_2021_egfr(1.38, age=58, sex="M") - 59.1) <= 0.5
    # 65F, SCr 1.20 mg/dL -> ~50.8 mL/min/1.73m²
    assert abs(calculate_ckd_epi_2021_egfr(1.20, age=65, sex="F") - 50.8) <= 0.6
    # 70M, SCr 2.40 mg/dL -> ~28.3 mL/min/1.73m² (CKD G4 < 30)
    assert abs(calculate_ckd_epi_2021_egfr(2.40, age=70, sex="M") - 28.3) <= 0.6


def test_red_team_wrong_patient_record_is_quarantined():
    """Mixing a different patient's PDF into the packet must quarantine it and raise a critical alert."""
    docs = [
        {"filename": "01_lab.pdf", "extracted": {"patient_name": "R. Sharma", "patient_age": 58, "patient_sex": "M", "abha_id": "91-1111"}},
        {"filename": "02_lab.pdf", "extracted": {"patient_name": "Rajesh Sharma", "patient_age": 58, "patient_sex": "M", "abha_id": "91-1111"}},
        {"filename": "03_rx.pdf", "extracted": {"patient_name": "R. Sharma", "patient_age": 59, "patient_sex": "M", "abha_id": "91-1111"}},
        # Red-team wrong-patient document!
        {"filename": "04_wrong_patient.pdf", "extracted": {"patient_name": "Priya Verma", "patient_age": 34, "patient_sex": "F", "abha_id": "91-9999"}},
    ]
    res = reconcile_patient_identity(docs)
    assert res["quarantined_files"] == ["04_wrong_patient.pdf"]
    assert len(res["mismatch_alerts"]) == 1
    assert res["mismatch_alerts"][0]["alert_type"] == "wrong_patient_record"
    assert res["mismatch_alerts"][0]["tier"] == "contraindicated"


def test_tiered_metformin_rules_across_kdigo_egfr_bands():
    """Metformin must escalate cleanly across monitor (45-59) -> review_dose (30-44) -> contraindicated (<30)."""
    rx = [
        {
            "source_file": "rx.pdf",
            "prescription_date": "2026-10-18",
            "medications": [
                {"drug_name": "Metformin", "dosage": "500mg", "frequency": "BD", "status": "active", "page_number": 1}
            ],
        }
    ]

    # Band 1: eGFR ~59 (SCr 1.38, 58M) -> monitor
    c_mon = compile_patient_medical_history(
        raw_observations=[{"test_name": "Creatinine", "numeric_value": 1.38, "unit": "mg/dL", "report_date": "2026-10-24", "pdf_filename": "lab.pdf", "page_number": 2}],
        prescriptions=rx,
        patient_age=58,
        patient_sex="M",
    )
    met_mon = [a for a in c_mon["safety_alerts"] if a["rule_id"].startswith("METFORMIN_")]
    assert len(met_mon) == 1 and met_mon[0]["tier"] == "monitor"
    assert "KDIGO" in met_mon[0]["guideline_source"]

    # Band 2: eGFR ~39 (SCr 1.95, 58M) -> review_dose
    c_rev = compile_patient_medical_history(
        raw_observations=[{"test_name": "Creatinine", "numeric_value": 1.95, "unit": "mg/dL", "report_date": "2026-10-24", "pdf_filename": "lab.pdf", "page_number": 2}],
        prescriptions=rx,
        patient_age=58,
        patient_sex="M",
    )
    met_rev = [a for a in c_rev["safety_alerts"] if a["rule_id"].startswith("METFORMIN_")]
    assert len(met_rev) == 1 and met_rev[0]["tier"] == "review_dose"

    # Band 3: eGFR ~26 (SCr 2.70, 58M) -> contraindicated
    c_con = compile_patient_medical_history(
        raw_observations=[{"test_name": "Creatinine", "numeric_value": 2.70, "unit": "mg/dL", "report_date": "2026-10-24", "pdf_filename": "lab.pdf", "page_number": 2}],
        prescriptions=rx,
        patient_age=58,
        patient_sex="M",
    )
    met_con = [a for a in c_con["safety_alerts"] if a["rule_id"].startswith("METFORMIN_")]
    assert len(met_con) == 1 and met_con[0]["tier"] == "contraindicated"


def test_fhir_bundle_observation_provenance_and_top3_alert_ranking():
    """Every FHIR Observation must carry LOINC coding and explicit source provenance; alerts rank by tier."""
    compiled = compile_patient_medical_history(
        raw_observations=[
            {"test_name": "Serum Creatinine", "numeric_value": 0.90, "unit": "mg/dL", "report_date": "2025-05-14", "pdf_filename": "l1.pdf", "page_number": 1},
            {"test_name": "Serum Creatinine", "numeric_value": 1.38, "unit": "mg/dL", "report_date": "2026-10-24", "pdf_filename": "l2.pdf", "page_number": 5},
        ],
        prescriptions=[
            {
                "source_file": "rx.pdf",
                "prescription_date": "2026-10-18",
                "medications": [
                    {"drug_name": "Metformin", "dosage": "500mg", "frequency": "BD", "status": "active", "page_number": 1},
                    {"drug_name": "Glycomet", "dosage": "500mg", "frequency": "OD", "status": "active", "page_number": 1},
                    {"drug_name": "Diclofenac", "dosage": "50mg", "frequency": "BD", "status": "active", "page_number": 1},
                    {"drug_name": "Telmisartan", "dosage": "40mg", "frequency": "OD", "status": "active", "page_number": 1},
                ],
            }
        ],
        patient_age=58,
        patient_sex="M",
    )
    assert len(compiled["safety_alerts"]) >= 4
    assert len(compiled["top_safety_alerts"]) == 3
    assert compiled["top_safety_alerts"][0]["tier"] == "contraindicated"

    observations = [
        e["resource"]
        for e in compiled["fhir_bundle"]["entry"]
        if e["resource"]["resourceType"] == "Observation"
    ]
    assert len(observations) >= 4
    for obs in observations:
        assert obs["code"]["coding"][0]["system"] == "http://loinc.org"
        assert "Source provenance:" in obs["note"][0]["text"]


def test_red_team_empty_upload_and_signoff_audit_trail():
    """Empty/zero-byte upload returns 400 cleanly; approval records AI-vs-Doctor SOAP diff audit trail."""
    tc = TestClient(app)
    sid = tc.post("/api/agent/session").json()["sessionId"]

    bad_upload = tc.post(
        "/api/agent/attach",
        data={"session_id": sid},
        files=[("pdfs", ("corrupt_empty.pdf", io.BytesIO(b""), "application/pdf"))],
    )
    assert bad_upload.status_code == 400

    res = tc.post(
        "/api/agent/approve",
        json={
            "session_id": sid,
            "clinician_name": "Dr. A. Mehta",
            "clinician_reg_id": "MCI-9910",
            "attested": True,
            "approved_orders": ["Spot Urine UACR"],
            "soap_note": {
                "subjective": "Edited subjective by doctor",
                "objective": "SCr 1.38 mg/dL",
                "assessment": "Early CKD G3a drift",
                "plan": "Order UACR and review Metformin",
            },
        },
    )
    assert res.status_code == 200
    audit = res.json()["auditTrail"]
    assert audit["signedBy"] == "Dr. A. Mehta"
    assert audit["clinicianRegId"] == "MCI-9910"
    assert "subjective" in audit["editedSoapFields"]
    assert audit["clinicianApprovedOrders"] == ["Spot Urine UACR"]
