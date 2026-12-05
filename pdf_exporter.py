"""Clean, Compact Black-and-White Hospital Clinical Summary PDF Generator.

Strictly monochrome (black & grayscale), zero wasted whitespace, crisp vector hospital
emblem, reviewing doctor credentials, chronological medical history, final clinical verdict,
possible suggestions, and the attending physician's primary decisions & signature block.
"""

from __future__ import annotations

from io import BytesIO
import json
from typing import Any

from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

BLACK = colors.HexColor("#000000")
DARK = colors.HexColor("#1F2937")
GRAY = colors.HexColor("#4B5563")
LIGHT_RULE = colors.HexColor("#9CA3AF")
ROW_TINT = colors.HexColor("#F3F4F6")


def _monochrome_hospital_logo(size: float = 28) -> Drawing:
    """Minimalist black-and-white geometric medical cross emblem."""
    d = Drawing(size, size)
    # Outer thin square frame
    d.add(Rect(0.5, 0.5, size - 1, size - 1, strokeColor=BLACK, fillColor=colors.white, strokeWidth=1.2))
    # Solid black medical cross
    bar_w = size * 0.24
    bar_l = size * 0.62
    cx = (size - bar_w) / 2
    cy = (size - bar_l) / 2
    d.add(Rect(cx, cy, bar_w, bar_l, strokeColor=BLACK, fillColor=BLACK, strokeWidth=0))
    d.add(Rect(cy, cx, bar_l, bar_w, strokeColor=BLACK, fillColor=BLACK, strokeWidth=0))
    return d


def _esc(text: Any) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


def _qr_referral_drawing(qr_value: str, size_mm: float = 28.0) -> Drawing:
    """Renders a crisp, standards-compliant monochrome QR code with white quiet zone."""
    size_pt = size_mm * mm
    widget = qr.QrCodeWidget(
        qr_value,
        barLevel="M",
        barBorder=2,
        barWidth=size_pt,
        barHeight=size_pt,
    )
    d = Drawing(size_pt, size_pt)
    d.add(Rect(0, 0, size_pt, size_pt, strokeColor=LIGHT_RULE, fillColor=colors.white, strokeWidth=0.5))
    d.add(widget)
    return d


def build_monochrome_clinical_pdf(
    *,
    hospital_name: str,
    clinician_name: str,
    clinician_reg_id: str,
    signed_at: str,
    patient: dict[str, Any],
    chronological_history: list[dict[str, Any]],
    trajectories: list[dict[str, Any]],
    final_verdict: str,
    possible_suggestions: list[str],
    approved_orders: list[str],
    soap_note: dict[str, str],
    civic_context: dict[str, Any] | None = None,
    session_id: str = "",
) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title="Clinical Pre-Visit Summary & Consultation Note",
    )

    base = getSampleStyleSheet()
    s_hosp = ParagraphStyle("Hosp", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=11.5, leading=13.5, textColor=BLACK)
    s_sub = ParagraphStyle("Sub", parent=base["Normal"], fontName="Helvetica", fontSize=7.8, leading=10, textColor=GRAY)
    s_doc = ParagraphStyle("Doc", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.5, leading=10.8, alignment=2, textColor=BLACK)
    s_doc_sub = ParagraphStyle("DocSub", parent=base["Normal"], fontName="Helvetica", fontSize=7.6, leading=9.8, alignment=2, textColor=GRAY)
    s_sec = ParagraphStyle("Sec", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9.2, leading=11.5, textColor=BLACK, spaceBefore=6, spaceAfter=3)
    s_body = ParagraphStyle("Body", parent=base["Normal"], fontName="Helvetica", fontSize=8.4, leading=11.2, textColor=DARK)
    s_cell = ParagraphStyle("Cell", parent=base["Normal"], fontName="Helvetica", fontSize=7.9, leading=10.2, textColor=DARK)
    s_cell_b = ParagraphStyle("CellB", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.9, leading=10.2, textColor=BLACK)
    s_foot = ParagraphStyle("Foot", parent=base["Normal"], fontName="Helvetica-Oblique", fontSize=7.4, leading=9.5, textColor=GRAY)

    story: list[Any] = []

    # 1. Compact Monochrome Hospital Header + Logo + Reviewing Doctor
    civic = civic_context or {}
    hosp_title = hospital_name.strip() or civic.get("facility_name") or "BBMP Namma Clinic — Bengaluru"
    civic_subline = (
        f"Citizen-First Bengaluru OPD Referral Passport • {civic.get('ward_number', 'Ward 160')} "
        f"({civic.get('ward_name', 'Rajarajeshwari Nagar')}) • Referral Hub: {civic.get('referral_hub', 'Victoria Hospital (BMCRI)')}"
        if civic
        else "Outpatient Pre-Visit Medical History & Physician Consultation Record"
    )
    doc_reg_line = f"Reg. No: {clinician_reg_id.strip()}" if clinician_reg_id.strip() else "Attending Physician"
    header_tbl = Table(
        [
            [
                _monochrome_hospital_logo(28),
                [
                    Paragraph(_esc(hosp_title.upper()), s_hosp),
                    Paragraph(_esc(civic_subline), s_sub),
                ],
                [
                    Paragraph(f"Reviewed By: {_esc(clinician_name)}", s_doc),
                    Paragraph(f"{_esc(doc_reg_line)}<br/>{_esc(signed_at)}", s_doc_sub),
                ],
            ]
        ],
        colWidths=[12 * mm, 106 * mm, 64 * mm],
    )
    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (1, 0), (1, 0), 6),
                ("LEFTPADDING", (2, 0), (2, 0), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(header_tbl)
    story.append(HRFlowable(width="100%", thickness=1.0, color=BLACK, spaceBefore=1, spaceAfter=4))

    # 2. Compact Patient Strip (Zero wasted space)
    p_name = patient.get("name") or "Patient"
    p_age = f"{patient.get('age')} yrs" if patient.get("age") else "-"
    p_sex = patient.get("sex") or "-"
    p_abha = patient.get("abha_id") or "-"
    p_dept = patient.get("department") or "Outpatient Clinic"

    patient_tbl = Table(
        [
            [
                Paragraph("<b>Patient:</b> " + _esc(p_name), s_cell),
                Paragraph(f"<b>Age / Sex:</b> {_esc(p_age)} / {_esc(p_sex)}", s_cell),
                Paragraph("<b>ABHA / ID:</b> " + _esc(p_abha), s_cell),
                Paragraph("<b>Dept:</b> " + _esc(p_dept), s_cell),
            ]
        ],
        colWidths=[54 * mm, 38 * mm, 46 * mm, 44 * mm],
    )
    patient_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ROW_TINT),
                ("BOX", (0, 0), (-1, -1), 0.5, BLACK),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(patient_tbl)

    # 3. Chronological Medical History (Oldest -> Newest)
    if chronological_history:
        story.append(Paragraph("1. CHRONOLOGICAL MEDICAL HISTORY &amp; DIAGNOSTIC TIMELINE", s_sec))
        sorted_hist = sorted(chronological_history, key=lambda x: str(x.get("date", "")))
        hist_rows = [
            [
                Paragraph("Date", s_cell_b),
                Paragraph("Modality / Visit", s_cell_b),
                Paragraph("Condition Onset, Findings &amp; Clinical Course", s_cell_b),
                Paragraph("Ref.", s_cell_b),
            ]
        ]
        for item in sorted_hist:
            pg = item.get("page_number")
            ref_str = f"p.{pg}" if pg else "-"
            hist_rows.append(
                [
                    Paragraph(_esc(item.get("date", "-")), s_cell),
                    Paragraph(_esc(item.get("category", "Record")), s_cell_b),
                    Paragraph(_esc(item.get("event", "")), s_cell),
                    Paragraph(_esc(ref_str), s_cell),
                ]
            )
        hist_tbl = Table(hist_rows, colWidths=[23 * mm, 33 * mm, 114 * mm, 12 * mm], repeatRows=1)
        hist_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), ROW_TINT),
                    ("LINEABOVE", (0, 0), (-1, 0), 0.8, BLACK),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.8, BLACK),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.35, LIGHT_RULE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(hist_tbl)

    # 4. Longitudinal Key Lab Trends (Compact B&W Table)
    if trajectories:
        story.append(Paragraph("2. STANDARDIZED BIOMARKER TRAJECTORY SUMMARY", s_sec))
        lab_rows = [
            [
                Paragraph("Biomarker", s_cell_b),
                Paragraph("Baseline", s_cell_b),
                Paragraph("Latest", s_cell_b),
                Paragraph("Change", s_cell_b),
                Paragraph("Normal Ref.", s_cell_b),
                Paragraph("Page", s_cell_b),
            ]
        ]
        for t in trajectories:
            pts = t.get("points") or []
            first_date = pts[0].get("month_label", "") if pts else ""
            last_date = pts[-1].get("month_label", "") if pts else ""
            unit = t.get("standard_unit", "")
            lab_rows.append(
                [
                    Paragraph(_esc(t.get("display_name", "")), s_cell_b),
                    Paragraph(_esc(f"{t.get('first_value')} {unit} ({first_date})"), s_cell),
                    Paragraph(_esc(f"{t.get('latest_value')} {unit} ({last_date})"), s_cell_b),
                    Paragraph(_esc(t.get("badge_text", "")), s_cell),
                    Paragraph(_esc(t.get("ref_label", "")), s_cell),
                    Paragraph(_esc(f"p.{t.get('latest_page', '-')}"), s_cell),
                ]
            )
        lab_tbl = Table(lab_rows, colWidths=[40 * mm, 36 * mm, 38 * mm, 26 * mm, 30 * mm, 12 * mm], repeatRows=1)
        lab_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), ROW_TINT),
                    ("LINEABOVE", (0, 0), (-1, 0), 0.8, BLACK),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.8, BLACK),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.35, LIGHT_RULE),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 2.8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(lab_tbl)

    # 5. Final Pre-Visit Verdict & Possible Suggestions (Supportive Only)
    if final_verdict:
        story.append(Paragraph("3. FINAL CLINICAL SUMMARY &amp; VERDICT (PRE-VISIT SYNTHESIS)", s_sec))
        verdict_tbl = Table([[Paragraph(_esc(final_verdict), s_body)]], colWidths=[182 * mm])
        verdict_tbl.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.6, BLACK),
                    ("BACKGROUND", (0, 0), (-1, -1), ROW_TINT),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(verdict_tbl)

    if possible_suggestions:
        story.append(
            Paragraph(
                "4. POSSIBLE SUGGESTIONS FOR CONSIDERATION (PRIMARY DECISION REMAINS WITH ATTENDING DOCTOR)",
                s_sec,
            )
        )
        for s in possible_suggestions:
            story.append(Paragraph(f"• {_esc(s)}", s_body))

    # 6. Attending Physician's Approved Consultation Note & Primary Plan
    story.append(Paragraph("5. ATTENDING PHYSICIAN'S CONSULTATION NOTE &amp; PRIMARY PLAN", s_sec))
    soap_rows = [
        [Paragraph("<b>History / Symptoms (S)</b>", s_cell_b), Paragraph(_esc(soap_note.get("subjective", "-")), s_cell)],
        [Paragraph("<b>Objective Findings (O)</b>", s_cell_b), Paragraph(_esc(soap_note.get("objective", "-")), s_cell)],
        [Paragraph("<b>Doctor's Assessment (A)</b>", s_cell_b), Paragraph(_esc(soap_note.get("assessment", "-")), s_cell)],
        [Paragraph("<b>Doctor's Primary Plan (P)</b>", s_cell_b), Paragraph(_esc(soap_note.get("plan", "-")), s_cell)],
        [
            Paragraph("<b>Approved Orders Only</b>", s_cell_b),
            Paragraph(_esc("; ".join(approved_orders) if approved_orders else "None ordered — conservative monitoring"), s_cell),
        ],
    ]
    soap_tbl = Table(soap_rows, colWidths=[38 * mm, 144 * mm])
    soap_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, BLACK),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, LIGHT_RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(soap_tbl)

    # 7. Citizen Continuity QR Referral Passport + Physician Signature Block
    story.append(Spacer(1, 5 * mm))
    ref_sid = (session_id or "opd").strip()
    qr_url = f"https://consultsync-ai-348502552067.asia-south1.run.app/api/referral/{ref_sid}"
    qr_drawing = _qr_referral_drawing(qr_url, size_mm=28.0)

    sig_tbl = Table(
        [
            [
                qr_drawing,
                Paragraph(
                    "<b>ABHA / HL7 FHIR R4 Citizen Referral QR Passport</b><br/>"
                    f"<b>Ward:</b> {_esc(civic.get('ward_number', 'Ward 160'))} ({_esc(civic.get('ward_name', 'Rajarajeshwari Nagar'))}) → "
                    f"<b>Referral Hub:</b> {_esc(civic.get('referral_hub', 'Victoria Hospital (BMCRI)'))}<br/>"
                    "Scan at receiving Bengaluru public hospital to open verified longitudinal labs &amp; approved orders "
                    "without repeating tests.<br/>"
                    "<i>Notice: Pre-visit synthesis assists the attending physician; all clinical diagnoses and treatment "
                    "decisions are made exclusively by the signing doctor.</i>",
                    s_foot,
                ),
                Paragraph(
                    f"<b>Electronically Signed By:</b><br/>{_esc(clinician_name)}<br/>"
                    f"{_esc(doc_reg_line)}<br/>Date: {_esc(signed_at)}",
                    s_doc,
                ),
            ]
        ],
        colWidths=[31 * mm, 93 * mm, 58 * mm],
    )
    sig_tbl.setStyle(
        TableStyle(
            [
                ("LINEABOVE", (0, 0), (-1, 0), 0.6, BLACK),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("LEFTPADDING", (1, 0), (1, 0), 4),
                ("RIGHTPADDING", (1, 0), (1, 0), 6),
            ]
        )
    )
    story.append(KeepTogether([sig_tbl]))

    doc.build(story)
    return buf.getvalue()
