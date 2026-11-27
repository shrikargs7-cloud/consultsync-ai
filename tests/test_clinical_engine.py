"""Deterministic unit tests for ConsultSync AI FHIR R4 normalization, unit math, eGFR, and drift slopes."""

from clinical_engine import (
    calculate_ckd_epi_2021_egfr,
    compile_patient_medical_history,
    convert_to_standard_unit,
    normalize_and_analyze_observations,
)


def test_unit_conversions_si_and_ifcc():
    # IFCC mmol/mol -> NGSP %
    hba1c_val, converted, _ = convert_to_standard_unit("hba1c", 42.0, "mmol/mol")
    assert converted is True
    assert hba1c_val == 6.0

    # SI umol/L -> mg/dL for Serum Creatinine
    scr_1, conv1, _ = convert_to_standard_unit("creatinine", 79.6, "umol/L")
    scr_3, conv3, _ = convert_to_standard_unit("creatinine", 109.6, "µmol/L")
    assert conv1 is True and scr_1 == 0.90
    assert conv3 is True and scr_3 == 1.24

    # SI g/L -> g/dL for Hemoglobin
    hb_val, conv_hb, _ = convert_to_standard_unit("hemoglobin", 121.0, "g/L")
    assert conv_hb is True and hb_val == 12.1

    # SI mmol/L -> mg/dL for Fasting Glucose
    fpg_val, conv_fpg, _ = convert_to_standard_unit("fasting_glucose", 6.94, "mmol/L")
    assert conv_fpg is True and fpg_val == 125.0


def test_ckd_epi_2021_egfr_crosses_g3a_threshold():
    egfr_baseline = calculate_ckd_epi_2021_egfr(0.90, age=58, sex="M")
    egfr_oct2026 = calculate_ckd_epi_2021_egfr(1.38, age=58, sex="M")
    assert egfr_baseline > 90.0
    assert 50.0 < egfr_oct2026 < 60.0  # Crosses CKD G3a (<60) threshold!


def test_longitudinal_drift_and_deduplication_and_fhir():
    sample_obs = [
        {"test_name": "HbA1c", "numeric_value": 5.6, "unit": "%", "report_date": "2025-05-14", "pdf_filename": "01.pdf", "page_number": 2, "lab_name": "MetroLab"},
        {"test_name": "HbA1c (IFCC)", "numeric_value": 42.0, "unit": "mmol/mol", "report_date": "2025-10-19", "pdf_filename": "02.pdf", "page_number": 2, "lab_name": "PathCare"},
        {"test_name": "HbA1c", "numeric_value": 6.4, "unit": "%", "report_date": "2026-04-11", "pdf_filename": "03.pdf", "page_number": 2, "lab_name": "Agilus"},
        {"test_name": "HbA1c", "numeric_value": 6.9, "unit": "%", "report_date": "2026-10-24", "pdf_filename": "04.pdf", "page_number": 2, "lab_name": "Apex"},
        {"test_name": "Serum Creatinine", "numeric_value": 79.6, "unit": "umol/L", "report_date": "2025-05-14", "pdf_filename": "01.pdf", "page_number": 2, "lab_name": "MetroLab"},
        {"test_name": "Creatinine, Serum", "numeric_value": 1.08, "unit": "mg/dL", "report_date": "2025-10-19", "pdf_filename": "02.pdf", "page_number": 2, "lab_name": "PathCare"},
        {"test_name": "Serum Creatinine", "numeric_value": 109.6, "unit": "umol/L", "report_date": "2026-04-11", "pdf_filename": "03.pdf", "page_number": 2, "lab_name": "Agilus"},
        {"test_name": "Serum Creatinine", "numeric_value": 1.38, "unit": "mg/dL", "report_date": "2026-10-24", "pdf_filename": "04.pdf", "page_number": 5, "lab_name": "Apex"},
        # Duplicate same-day glucose in different units
        {"test_name": "Fasting Blood Glucose", "numeric_value": 125, "unit": "mg/dL", "report_date": "2026-10-24", "pdf_filename": "04.pdf", "page_number": 2, "lab_name": "Apex"},
        {"test_name": "Fasting Plasma Glucose", "numeric_value": 6.94, "unit": "mmol/L", "report_date": "2026-10-24", "pdf_filename": "04.pdf", "page_number": 4, "lab_name": "Apex"},
        {"test_name": "Urine Albumin-Creatinine Ratio (UACR)", "numeric_value": None, "raw_value_text": "Not Ordered", "report_date": "2026-10-24", "pdf_filename": "04.pdf", "page_number": 5, "lab_name": "Apex"},
    ]
    result = normalize_and_analyze_observations(sample_obs)
    assert result["stats"]["duplicates_merged"] == 1
    assert len(result["missing_care_gaps"]) == 1

    by_key = {t["canonical_key"]: t for t in result["trajectories"]}
    assert by_key["hba1c"]["abs_change"] == 1.3
    assert by_key["hba1c"]["badge_text"] == "+1.3% ↑ Drift"
    assert by_key["creatinine"]["pct_change"] == 53.3
    assert by_key["creatinine"]["badge_text"] == "+53% ↑ Slope"
    assert by_key["creatinine"]["latest_page"] == 5

    bundle = result["fhir_bundle"]
    assert bundle["resourceType"] == "Bundle"
    assert bundle["entry"][0]["resource"]["resourceType"] == "Patient"
    loinc_codes = {
        e["resource"]["code"]["coding"][0]["code"]
        for e in bundle["entry"][1:]
    }
    assert {"4548-4", "2160-0", "33914-3", "1558-6"}.issubset(loinc_codes)


def test_compile_patient_medical_history_multi_document_fhir():
    labs = [
        {"test_name": "HbA1c", "numeric_value": 6.9, "unit": "%", "report_date": "2026-10-24", "pdf_filename": "lab.pdf", "page_number": 2, "lab_name": "Apex"},
        {"test_name": "Serum Creatinine", "numeric_value": 1.38, "unit": "mg/dL", "report_date": "2026-10-24", "pdf_filename": "lab.pdf", "page_number": 5, "lab_name": "Apex"},
    ]
    prescriptions = [
        {
            "source_file": "rx_may2025.jpg",
            "prescription_date": "2025-05-15",
            "prescriber_name": "Dr. A. Mehta",
            "diagnoses": ["Type 2 Diabetes Mellitus"],
            "allergies": ["Penicillin"],
            "medications": [
                {"drug_name": "Metformin", "dosage": "500mg", "frequency": "OD", "status": "active", "page_number": 1}
            ],
        },
        {
            "source_file": "rx_oct2026.pdf",
            "prescription_date": "2026-10-20",
            "prescriber_name": "Dr. S. Kulkarni",
            "diagnoses": ["Type 2 Diabetes Mellitus", "Hypertension"],
            "medications": [
                {"drug_name": "Metformin", "dosage": "500mg", "frequency": "BD", "status": "active", "page_number": 1}
            ],
        },
    ]
    imaging = [
        {
            "source_file": "usg_abdomen_2026.pdf",
            "scan_date": "2026-10-22",
            "modality": "USG",
            "body_site": "Abdomen & Pelvis",
            "key_findings": ["Grade I fatty liver", "Mildly increased bilateral renal cortical echogenicity"],
            "impression": "Grade I hepatic steatosis; early renal parenchymal changes — correlate with eGFR.",
            "page_number": 1,
        }
    ]
    consults = [
        {
            "source_file": "cardio_consult_2026.pdf",
            "visit_date": "2026-08-12",
            "encounter_type": "outpatient_consult",
            "provider_name": "Dr. R. Nair",
            "specialty": "Cardiology",
            "active_diagnoses": ["Hypertension"],
            "past_surgeries_or_procedures": ["Appendectomy (2014)"],
            "summary_notes": "BP 138/86, advised home BP log and annual UACR.",
            "page_number": 1,
        }
    ]

    compiled = compile_patient_medical_history(
        raw_observations=labs,
        prescriptions=prescriptions,
        imaging_reports=imaging,
        consultations=consults,
        patient_age=58,
        patient_sex="M",
        patient_name="R. Sharma",
    )

    stats = compiled["history_stats"]
    assert stats["conditions_count"] == 2
    assert stats["active_medications_count"] == 1
    assert stats["imaging_reports_count"] == 1
    assert stats["consultations_count"] == 1

    # Medication reconciliation tracks dose escalation from OD -> BD
    met = compiled["medications"][0]
    assert met["drug_name"] == "Metformin"
    assert met["dose_changed"] is True
    assert met["frequency"] == "BD"
    assert len(compiled["allergies"]) == 1
    assert len(compiled["procedures"]) == 1

    resource_types = {e["resource"]["resourceType"] for e in compiled["fhir_bundle"]["entry"]}
    assert {
        "Patient",
        "Observation",
        "Condition",
        "MedicationStatement",
        "DiagnosticReport",
        "Encounter",
    }.issubset(resource_types)


def test_cross_document_safety_alerts_duplicate_and_nephrotoxic():
    labs = [
        {"test_name": "Serum Creatinine", "numeric_value": 0.90, "unit": "mg/dL", "report_date": "2025-05-14", "pdf_filename": "lab1.pdf", "page_number": 1, "lab_name": "Metro"},
        {"test_name": "Serum Creatinine", "numeric_value": 1.38, "unit": "mg/dL", "report_date": "2026-10-24", "pdf_filename": "lab2.pdf", "page_number": 5, "lab_name": "Apex"},
    ]
    prescriptions = [
        {
            "source_file": "rx.pdf",
            "prescription_date": "2026-10-18",
            "medications": [
                {"drug_name": "Metformin", "dosage": "500mg", "frequency": "BD", "status": "active", "page_number": 1},
                {"drug_name": "Glycomet", "dosage": "500mg", "frequency": "OD", "status": "active", "page_number": 1},
                {"drug_name": "Diclofenac", "dosage": "50mg", "frequency": "BD PRN", "status": "active", "page_number": 1},
            ],
        }
    ]
    compiled = compile_patient_medical_history(
        raw_observations=labs,
        prescriptions=prescriptions,
        patient_age=58,
        patient_sex="M",
    )
    alert_types = {a["alert_type"] for a in compiled["safety_alerts"]}
    assert "duplicate_medication" in alert_types
    assert "drug_renal_conflict" in alert_types
    assert "nephrotoxic_drug_alert" in alert_types
