"""Generates a realistic 4-file Multi-Record Sample Patient Packet (Labs + Rx + USG Scan)
using ReportLab so judges testing the live Cloud Run URL can try ConsultSync AI in 1 click.
"""

from __future__ import annotations

import io
import zipfile

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def _build_pdf(title: str, subtitle: str, lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 56

    c.setFont("Helvetica-Bold", 15)
    c.drawString(48, y, title)
    y -= 20
    c.setFont("Helvetica", 10)
    c.drawString(48, y, subtitle)
    y -= 14
    c.line(48, y, width - 48, y)
    y -= 22

    c.setFont("Helvetica", 10.5)
    for line in lines:
        if line.startswith("## "):
            y -= 6
            c.setFont("Helvetica-Bold", 11.5)
            c.drawString(48, y, line[3:])
            c.setFont("Helvetica", 10.5)
            y -= 18
        else:
            c.drawString(48, y, line)
            y -= 16
        if y < 64:
            c.showPage()
            y = height - 56
            c.setFont("Helvetica", 10.5)

    c.save()
    return buf.getvalue()


def build_sample_patient_files() -> dict[str, bytes]:
    """Returns 4 realistic synthetic clinical PDFs covering Labs (SI + conventional units),
    a multi-drug Prescription (triggering duplicate & renal alerts), and a USG Abdomen Scan.
    """
    lab_2025 = _build_pdf(
        "Namma Diagnostics, Jayanagar (Bengaluru) — Comprehensive Metabolic Panel",
        "Patient: R. Kulkarni | Age/Sex: 58M | ABHA ID: 91-4821-7734-1092 | Ward 160 (RR Nagar) | Date: 2025-05-14",
        [
            "## Glycemic Profile",
            "HbA1c (HPLC, NGSP): 5.6 %    (Reference: <5.7%)",
            "Fasting Plasma Glucose: 5.77 mmol/L    (Reference: 3.9 - 5.5 mmol/L)",
            "## Renal & Iron Studies",
            "Serum Creatinine (SI): 79.6 umol/L    (Reference: 62 - 106 umol/L)",
            "Serum Ferritin: 92 ug/L    (Reference: 30 - 300 ug/L)",
            "Hemoglobin (SI): 138 g/L    (Reference: 130 - 170 g/L)",
            "Lab Note: Baseline preventive screening in Bengaluru. Values within or near borderline limits.",
        ],
    )

    lab_2026 = _build_pdf(
        "BBMP Namma Clinic Lab — Rajarajeshwari Nagar (Ward 160, Bengaluru)",
        "Patient: R. Kulkarni | Age/Sex: 58M | ABHA ID: 91-4821-7734-1092 | Referral: Victoria Hospital | Date: 2026-10-24",
        [
            "## Glycemic Profile",
            "HbA1c (IFCC): 52 mmol/mol    [Equivalent NGSP: 6.9 %]    (Reference: <5.7%)",
            "Fasting Blood Glucose: 125 mg/dL    (Reference: 70 - 99 mg/dL)",
            "## Renal Profile",
            "Serum Creatinine: 1.38 mg/dL    (Reference: 0.70 - 1.20 mg/dL)  [HIGH]",
            "Urine Albumin-to-Creatinine Ratio (UACR): Not Ordered / Missing",
            "## Hematology",
            "Serum Ferritin: 41 ng/mL    (Reference: 30 - 300 ng/mL)",
            "Hemoglobin: 12.1 g/dL    (Reference: 13.0 - 17.0 g/dL)  [LOW]",
        ],
    )

    prescription = _build_pdf(
        "Mysore Road Internal Medicine & Ortho Clinic, Bengaluru — Outpatient Rx",
        "Patient: R. Kulkarni (58M, RR Nagar) | Prescriber: Dr. A. Rao, MD (KMC-48291) | Date: 2026-10-18",
        [
            "## Clinical Diagnoses & Allergies",
            "Diagnoses: Type 2 Diabetes Mellitus, Essential Hypertension, Knee Osteoarthritis",
            "Known Drug Allergies: Penicillin (rash)",
            "## Prescribed Medications",
            "1. Metformin 500mg — Twice Daily (BD) after meals — Continuous (Status: Active)",
            "2. Glycomet 500mg — Once Daily (OD) after breakfast (from outside private clinic Rx) — Status: Active",
            "3. Telmisartan 40mg — Once Daily (OD) morning — Status: Active",
            "4. Diclofenac 50mg (Voveran) — Twice Daily PRN for knee pain — Status: Active",
            "## Follow-Up",
            "Review at BBMP Namma Clinic / Victoria Hospital OPD with repeat renal and HbA1c reports.",
        ],
    )

    usg_scan = _build_pdf(
        "RR Nagar Imaging & Diagnostics, Bengaluru — Ultrasound (USG) Whole Abdomen",
        "Patient: R. Kulkarni (58M) | Modality: USG Abdomen | Scan Date: 2026-10-22",
        [
            "## Findings",
            "Liver: Normal size with mildly increased parenchymal echogenicity (Grade I fatty infiltration).",
            "Gallbladder, Pancreas & Spleen: Unremarkable. No calculus or biliary dilatation.",
            "Kidneys: Right kidney 10.1 cm, Left kidney 10.3 cm. Mildly raised bilateral renal cortical",
            "echogenicity with preserved corticomedullary differentiation. No hydronephrosis or calculus.",
            "## Impression",
            "1. Grade I Hepatic Steatosis (Fatty Liver).",
            "2. Early bilateral renal parenchymal changes — correlate clinically with Serum Creatinine, eGFR & UACR.",
        ],
    )

    return {
        "01_May2025_NammaDiagnostics_BLR_Labs.pdf": lab_2025,
        "02_Oct2026_BBMP_NammaClinic_RRNagar_Labs.pdf": lab_2026,
        "03_Oct2026_MysoreRoad_Outpatient_Rx.pdf": prescription,
        "04_Oct2026_RRNagar_USG_Abdomen_Scan.pdf": usg_scan,
    }


def build_sample_packet_zip() -> bytes:
    """Packages the 4 synthetic clinical PDFs into an in-memory .zip archive for judges."""
    files = build_sample_patient_files()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, raw in files.items():
            zf.writestr(fname, raw)
    return buf.getvalue()
