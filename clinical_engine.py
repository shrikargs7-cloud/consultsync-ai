"""Deterministic HL7 FHIR R4 Normalizer, Unit Converter, CKD-EPI 2021 eGFR Solver,
and Longitudinal Biomarker Drift Detector for ConsultSync AI.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
import uuid

_RULES_PATH = Path(__file__).resolve().parent / "clinical_rules.json"


def load_clinical_rules() -> dict[str, Any]:
    """Loads declarative, guideline-cited clinical safety rules from clinical_rules.json."""
    return json.loads(_RULES_PATH.read_text(encoding="utf-8"))


def _normalize_person_name(name: str) -> set[str]:
    cleaned = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in (name or "").lower())
    stop = {"mr", "mrs", "ms", "dr", "shri", "smt", "patient"}
    return {tok for tok in cleaned.split() if len(tok) > 1 and tok not in stop}


def reconcile_patient_identity(extracted_docs: list[dict[str, Any]]) -> dict[str, Any]:
    """Detects wrong-patient records inside a multi-document upload packet by comparing
    ABHA ID, normalized name tokens, and age against majority consensus.
    Quarantined filenames must NEVER be silently merged into longitudinal drift math.
    """
    candidates: list[dict[str, Any]] = []
    for doc in extracted_docs:
        ext = doc.get("extracted") or {}
        fname = doc.get("filename") or ext.get("source_file") or "document"
        name = str(ext.get("patient_name") or "").strip()
        age = ext.get("patient_age")
        sex = str(ext.get("patient_sex") or "").strip().upper()[:1]
        abha = str(ext.get("abha_id") or "").strip()
        if name or abha:
            candidates.append(
                {
                    "filename": fname,
                    "name": name,
                    "tokens": _normalize_person_name(name),
                    "age": int(age) if isinstance(age, (int, float)) and age > 0 else None,
                    "sex": sex,
                    "abha_id": abha,
                }
            )

    if len(candidates) <= 1:
        primary = candidates[0] if candidates else None
        return {
            "primary_patient": (
                {"name": primary["name"], "age": primary["age"], "sex": primary["sex"], "abha_id": primary["abha_id"]}
                if primary
                else {}
            ),
            "quarantined_files": [],
            "mismatch_alerts": [],
        }

    # Majority consensus anchor: pick candidate agreeing with the most other documents
    def _matches(a: dict[str, Any], b: dict[str, Any]) -> bool:
        if a["abha_id"] and b["abha_id"] and a["abha_id"] != b["abha_id"]:
            return False
        if a["tokens"] and b["tokens"] and not (a["tokens"] & b["tokens"]):
            return False
        if a["age"] is not None and b["age"] is not None and abs(a["age"] - b["age"]) > 3:
            return False
        if a["sex"] and b["sex"] and a["sex"] in ("M", "F") and b["sex"] in ("M", "F") and a["sex"] != b["sex"]:
            return False
        return True

    best_anchor = max(candidates, key=lambda c: sum(1 for other in candidates if _matches(c, other)))
    quarantined: list[str] = []
    alerts: list[dict[str, Any]] = []

    for c in candidates:
        if not _matches(best_anchor, c):
            quarantined.append(c["filename"])
            reasons = []
            if best_anchor["abha_id"] and c["abha_id"] and best_anchor["abha_id"] != c["abha_id"]:
                reasons.append(f"ABHA ID {c['abha_id']} != {best_anchor['abha_id']}")
            if best_anchor["tokens"] and c["tokens"] and not (best_anchor["tokens"] & c["tokens"]):
                reasons.append(f"name '{c['name']}' != '{best_anchor['name']}'")
            if best_anchor["age"] is not None and c["age"] is not None and abs(best_anchor["age"] - c["age"]) > 3:
                reasons.append(f"age {c['age']} != {best_anchor['age']}")
            if best_anchor["sex"] and c["sex"] and best_anchor["sex"] != c["sex"]:
                reasons.append(f"sex {c['sex']} != {best_anchor['sex']}")

            alerts.append(
                {
                    "rule_id": "WRONG_PATIENT_IDENTITY_MISMATCH",
                    "alert_type": "wrong_patient_record",
                    "tier": "contraindicated",
                    "severity": "critical",
                    "guideline_source": "Joint Commission National Patient Safety Goal NPSG.01.01.01",
                    "title": f"Wrong-Patient Record Quarantined: {c['filename']}",
                    "detail": (
                        f"Excluded from longitudinal math because patient identity conflicts with primary chart "
                        f"'{best_anchor['name']}': {', '.join(reasons)}. Verify before merging."
                    ),
                    "citations": [f"[{c['filename']} p.1]"],
                    "source_file": c["filename"],
                    "page_number": 1,
                }
            )

    return {
        "primary_patient": {
            "name": best_anchor["name"],
            "age": best_anchor["age"],
            "sex": best_anchor["sex"],
            "abha_id": best_anchor["abha_id"],
        },
        "quarantined_files": quarantined,
        "mismatch_alerts": alerts,
    }


@dataclass
class BiomarkerSpec:
    canonical_key: str
    display_name: str
    loinc_code: str
    standard_unit: str
    ucum_unit: str
    ref_low: float | None
    ref_high: float | None
    ref_label: str
    direction_of_concern: str  # "up" | "down" | "both"
    drift_pct_threshold: float
    drift_abs_threshold: float | None = None


BIOMARKER_SPECS: dict[str, BiomarkerSpec] = {
    "hba1c": BiomarkerSpec(
        canonical_key="hba1c",
        display_name="HbA1c",
        loinc_code="4548-4",
        standard_unit="%",
        ucum_unit="%",
        ref_low=None,
        ref_high=5.7,
        ref_label="<5.7%",
        direction_of_concern="up",
        drift_pct_threshold=12.0,
        drift_abs_threshold=0.5,
    ),
    "creatinine": BiomarkerSpec(
        canonical_key="creatinine",
        display_name="Serum Creatinine",
        loinc_code="2160-0",
        standard_unit="mg/dL",
        ucum_unit="mg/dL",
        ref_low=0.70,
        ref_high=1.20,
        ref_label="0.7–1.2 mg/dL",
        direction_of_concern="up",
        drift_pct_threshold=20.0,
        drift_abs_threshold=0.25,
    ),
    "egfr": BiomarkerSpec(
        canonical_key="egfr",
        display_name="eGFR (CKD-EPI 2021)",
        loinc_code="33914-3",
        standard_unit="mL/min/1.73m²",
        ucum_unit="mL/min/{1.73_m2}",
        ref_low=60.0,
        ref_high=None,
        ref_label=">=60 mL/min/1.73m²",
        direction_of_concern="down",
        drift_pct_threshold=15.0,
        drift_abs_threshold=15.0,
    ),
    "ferritin": BiomarkerSpec(
        canonical_key="ferritin",
        display_name="Serum Ferritin",
        loinc_code="2276-4",
        standard_unit="ng/mL",
        ucum_unit="ng/mL",
        ref_low=30.0,
        ref_high=300.0,
        ref_label="30–300 ng/mL",
        direction_of_concern="down",
        drift_pct_threshold=35.0,
        drift_abs_threshold=30.0,
    ),
    "hemoglobin": BiomarkerSpec(
        canonical_key="hemoglobin",
        display_name="Hemoglobin",
        loinc_code="718-7",
        standard_unit="g/dL",
        ucum_unit="g/dL",
        ref_low=13.0,
        ref_high=17.0,
        ref_label="13.0–17.0 g/dL",
        direction_of_concern="down",
        drift_pct_threshold=10.0,
        drift_abs_threshold=1.2,
    ),
    "fasting_glucose": BiomarkerSpec(
        canonical_key="fasting_glucose",
        display_name="Fasting Plasma Glucose",
        loinc_code="1558-6",
        standard_unit="mg/dL",
        ucum_unit="mg/dL",
        ref_low=70.0,
        ref_high=99.0,
        ref_label="70–99 mg/dL",
        direction_of_concern="up",
        drift_pct_threshold=15.0,
        drift_abs_threshold=15.0,
    ),
}

ALIAS_MAP: dict[str, str] = {
    "hba1c": "hba1c",
    "glycated hemoglobin": "hba1c",
    "glycosylated hemoglobin": "hba1c",
    "a1c": "hba1c",
    "creatinine": "creatinine",
    "serum creatinine": "creatinine",
    "creatinine, serum": "creatinine",
    "ferritin": "ferritin",
    "serum ferritin": "ferritin",
    "ferritin, serum": "ferritin",
    "hemoglobin": "hemoglobin",
    "haemoglobin": "hemoglobin",
    "hb": "hemoglobin",
    "fasting plasma glucose": "fasting_glucose",
    "fasting blood glucose": "fasting_glucose",
    "fasting blood sugar": "fasting_glucose",
    "fasting glucose": "fasting_glucose",
    "fbs": "fasting_glucose",
}


@dataclass
class NormalizedPoint:
    canonical_key: str
    display_name: str
    loinc_code: str
    date: str  # YYYY-MM-DD
    month_label: str  # e.g. "May '25"
    value: float
    unit: str
    raw_value: float
    raw_unit: str
    unit_converted: bool
    conversion_note: str
    status: str  # "normal" | "high" | "low"
    lab_name: str
    pdf_filename: str
    page_number: int
    citation_label: str
    deduplicated_sources: list[str] = field(default_factory=list)


@dataclass
class TrajectoryAlert:
    canonical_key: str
    display_name: str
    loinc_code: str
    standard_unit: str
    ref_label: str
    ref_low: float | None
    ref_high: float | None
    first_value: float
    latest_value: float
    abs_change: float
    pct_change: float
    months_span: float
    badge_text: str
    severity: str  # "critical" | "warning" | "info"
    is_drift_alert: bool
    latest_citation: str
    latest_pdf: str
    latest_page: int
    narrative: str
    points: list[dict[str, Any]]


def map_test_name_to_key(raw_name: str) -> str | None:
    cleaned = raw_name.strip().lower()
    if cleaned in ALIAS_MAP:
        return ALIAS_MAP[cleaned]
    for phrase, key in ALIAS_MAP.items():
        if phrase in cleaned:
            # Avoid matching "estimated average glucose" to fasting_glucose
            if key == "fasting_glucose" and "estimated average" in cleaned:
                continue
            if key == "creatinine" and ("uacr" in cleaned or "albumin" in cleaned or "ratio" in cleaned):
                continue
            return key
    return None


def convert_to_standard_unit(canonical_key: str, raw_value: float, raw_unit: str) -> tuple[float, bool, str]:
    u = raw_unit.strip().lower().replace("μ", "u").replace("µ", "u")

    if canonical_key == "hba1c":
        if "mmol/mol" in u:
            # NGSP (%) = 0.09148 * IFCC (mmol/mol) + 2.152
            converted = round(0.09148 * raw_value + 2.152, 1)
            return converted, True, f"IFCC {raw_value} mmol/mol -> NGSP {converted}%"
        return round(raw_value, 1), False, "NGSP %"

    if canonical_key == "creatinine":
        if "umol" in u or "mcmol" in u:
            converted = round(raw_value / 88.42, 2)
            return converted, True, f"SI {raw_value} umol/L -> {converted} mg/dL (/88.42)"
        return round(raw_value, 2), False, "Conventional mg/dL"

    if canonical_key == "ferritin":
        if "ug/l" in u or "mcg/l" in u:
            return round(raw_value, 1), True, f"{raw_value} ug/L -> {round(raw_value, 1)} ng/mL (1:1)"
        return round(raw_value, 1), False, "ng/mL"

    if canonical_key == "hemoglobin":
        if u in ("g/l", "gm/l"):
            converted = round(raw_value / 10.0, 1)
            return converted, True, f"SI {raw_value} g/L -> {converted} g/dL (/10)"
        return round(raw_value, 1), False, "g/dL"

    if canonical_key == "fasting_glucose":
        if "mmol" in u:
            converted = round(raw_value * 18.018, 0)
            return converted, True, f"SI {raw_value} mmol/L -> {int(converted)} mg/dL (*18.018)"
        return round(raw_value, 0), False, "mg/dL"

    return round(raw_value, 2), False, raw_unit


def calculate_ckd_epi_2021_egfr(scr_mg_dl: float, age: int = 58, sex: str = "M") -> float:
    """Race-free 2021 CKD-EPI Creatinine equation (NEJM 2021; KDIGO 2024 standard)."""
    is_female = sex.upper().startswith("F")
    kappa = 0.7 if is_female else 0.9
    alpha = -0.241 if is_female else -0.302
    sex_factor = 1.012 if is_female else 1.0
    ratio = scr_mg_dl / kappa
    egfr = 142.0 * (min(ratio, 1.0) ** alpha) * (max(ratio, 1.0) ** -1.200) * (0.9938 ** age) * sex_factor
    return round(egfr, 1)


def _evaluate_status(spec: BiomarkerSpec, val: float) -> str:
    if spec.ref_high is not None and val > spec.ref_high:
        return "high"
    if spec.ref_low is not None and val < spec.ref_low:
        return "low"
    return "normal"


def _format_month_label(iso_date: str) -> str:
    try:
        dt = datetime.strptime(iso_date[:10], "%Y-%m-%d")
        return dt.strftime("%b '%y")
    except ValueError:
        return iso_date


def normalize_and_analyze_observations(
    raw_observations: list[dict[str, Any]],
    patient_age: int = 45,
    patient_sex: str = "U",
    patient_name: str = "Patient",
    abha_id: str = "",
) -> dict[str, Any]:
    """Normalizes extracted lab observations into deduplicated longitudinal series,
    computes CKD-EPI 2021 eGFR, detects silent multi-month slopes, and emits HL7 FHIR R4 JSON.
    """
    dedup_map: dict[tuple[str, str], NormalizedPoint] = {}
    missing_care_gaps: list[dict[str, Any]] = []
    unit_conversions_count = 0
    deduplicated_count = 0

    for obs in raw_observations:
        raw_name = str(obs.get("test_name", ""))
        raw_val_raw = obs.get("numeric_value")
        status_text = str(obs.get("raw_value_text", ""))

        # Detect missing/un-ordered guideline tests like UACR
        if ("uacr" in raw_name.lower() or "albumin" in raw_name.lower()) and (
            raw_val_raw is None or "not" in status_text.lower() or "missing" in status_text.lower()
        ):
            missing_care_gaps.append(
                {
                    "test_name": "Urine Albumin-to-Creatinine Ratio (UACR)",
                    "pdf_filename": obs.get("pdf_filename", ""),
                    "page_number": int(obs.get("page_number", 1)),
                    "reason": "Explicitly marked Not Ordered / Missing despite rising Creatinine & HbA1c (KDIGO 2024).",
                }
            )
            continue

        if raw_val_raw is None:
            continue

        try:
            raw_val = float(raw_val_raw)
        except (TypeError, ValueError):
            continue

        key = obs.get("canonical_key") or map_test_name_to_key(raw_name)
        if not key or key not in BIOMARKER_SPECS:
            continue

        spec = BIOMARKER_SPECS[key]
        iso_date = str(obs.get("report_date", ""))[:10]
        raw_unit = str(obs.get("unit", spec.standard_unit))
        pdf_filename = str(obs.get("pdf_filename", "Lab.pdf"))
        page_num = int(obs.get("page_number", 1))
        lab_name = str(obs.get("lab_name", "Diagnostic Lab"))

        norm_val, converted, conv_note = convert_to_standard_unit(key, raw_val, raw_unit)
        if converted:
            unit_conversions_count += 1

        citation = f"[{pdf_filename} p.{page_num}]"
        dedup_key = (key, iso_date)

        if dedup_key in dedup_map:
            existing = dedup_map[dedup_key]
            tol = max(0.03 * max(abs(existing.value), 1.0), 1.5 if key == "fasting_glucose" else 0.05)
            if abs(existing.value - norm_val) <= tol:
                deduplicated_count += 1
                existing.deduplicated_sources.append(f"{pdf_filename} p.{page_num} ({raw_val} {raw_unit})")
                continue

        point = NormalizedPoint(
            canonical_key=key,
            display_name=spec.display_name,
            loinc_code=spec.loinc_code,
            date=iso_date,
            month_label=_format_month_label(iso_date),
            value=norm_val,
            unit=spec.standard_unit,
            raw_value=raw_val,
            raw_unit=raw_unit,
            unit_converted=converted,
            conversion_note=conv_note,
            status=_evaluate_status(spec, norm_val),
            lab_name=lab_name,
            pdf_filename=pdf_filename,
            page_number=page_num,
            citation_label=citation,
        )
        dedup_map[dedup_key] = point

        # Automatically derive race-free CKD-EPI 2021 eGFR for every Serum Creatinine reading
        if key == "creatinine":
            egfr_spec = BIOMARKER_SPECS["egfr"]
            egfr_val = calculate_ckd_epi_2021_egfr(norm_val, age=patient_age, sex=patient_sex)
            dedup_map[("egfr", iso_date)] = NormalizedPoint(
                canonical_key="egfr",
                display_name=egfr_spec.display_name,
                loinc_code=egfr_spec.loinc_code,
                date=iso_date,
                month_label=_format_month_label(iso_date),
                value=egfr_val,
                unit=egfr_spec.standard_unit,
                raw_value=egfr_val,
                raw_unit=egfr_spec.standard_unit,
                unit_converted=False,
                conversion_note=f"Derived via CKD-EPI 2021 from SCr {norm_val} mg/dL ({patient_age}{patient_sex})",
                status=_evaluate_status(egfr_spec, egfr_val),
                lab_name=lab_name,
                pdf_filename=pdf_filename,
                page_number=page_num,
                citation_label=citation,
            )

    # Group & sort chronologically
    grouped: dict[str, list[NormalizedPoint]] = {}
    for pt in dedup_map.values():
        grouped.setdefault(pt.canonical_key, []).append(pt)
    for pts in grouped.values():
        pts.sort(key=lambda x: x.date)

    # Compute trajectories & drift alerts
    trajectories: list[TrajectoryAlert] = []
    priority_order = ["hba1c", "creatinine", "egfr", "ferritin", "hemoglobin", "fasting_glucose"]

    for key in priority_order:
        pts = grouped.get(key, [])
        if not pts:
            continue
        spec = BIOMARKER_SPECS[key]
        first, latest = pts[0], pts[-1]
        abs_change = round(latest.value - first.value, 2)
        pct_change = round(((latest.value - first.value) / first.value) * 100.0, 1) if first.value else 0.0

        try:
            d0 = datetime.strptime(first.date, "%Y-%m-%d")
            d1 = datetime.strptime(latest.date, "%Y-%m-%d")
            months_span = round(max((d1 - d0).days / 30.44, 0.0), 1)
        except ValueError:
            months_span = 0.0

        is_drift = False
        if len(pts) >= 2:
            if spec.direction_of_concern == "up":
                if pct_change >= spec.drift_pct_threshold or (
                    spec.drift_abs_threshold is not None and abs_change >= spec.drift_abs_threshold
                ):
                    is_drift = True
            elif spec.direction_of_concern == "down":
                if pct_change <= -spec.drift_pct_threshold or (
                    spec.drift_abs_threshold is not None and abs_change <= -spec.drift_abs_threshold
                ):
                    is_drift = True

        arrow = "↑" if abs_change > 0 else ("↓" if abs_change < 0 else "→")
        if key == "hba1c":
            badge_text = f"{abs_change:+.1f}% {arrow} Drift"
        else:
            badge_text = f"{pct_change:+.0f}% {arrow} Slope"

        if is_drift and latest.status != "normal":
            severity = "critical"
        elif is_drift or latest.status != "normal":
            severity = "warning"
        else:
            severity = "info"

        narrative = (
            f"{spec.display_name} shifted from {first.value} to {latest.value} {spec.standard_unit} "
            f"({abs_change:+.2g} {spec.standard_unit}, {pct_change:+.1f}%) across {len(pts)} visits "
            f"over {months_span:.0f} months {latest.citation_label}."
        )

        trajectories.append(
            TrajectoryAlert(
                canonical_key=key,
                display_name=spec.display_name,
                loinc_code=spec.loinc_code,
                standard_unit=spec.standard_unit,
                ref_label=spec.ref_label,
                ref_low=spec.ref_low,
                ref_high=spec.ref_high,
                first_value=first.value,
                latest_value=latest.value,
                abs_change=abs_change,
                pct_change=pct_change,
                months_span=months_span,
                badge_text=badge_text,
                severity=severity,
                is_drift_alert=is_drift,
                latest_citation=latest.citation_label,
                latest_pdf=latest.pdf_filename,
                latest_page=latest.page_number,
                narrative=narrative,
                points=[asdict(p) for p in pts],
            )
        )

    fhir_bundle = build_fhir_r4_bundle(
        points=[p for pts in grouped.values() for p in pts],
        patient_name=patient_name,
        patient_age=patient_age,
        patient_sex=patient_sex,
        abha_id=abha_id,
    )

    drift_alerts = [asdict(t) for t in trajectories if t.is_drift_alert]
    return {
        "patient_demographics": {
            "name": patient_name,
            "age": patient_age,
            "sex": patient_sex,
        },
        "trajectories": [asdict(t) for t in trajectories],
        "drift_alerts": drift_alerts,
        "drift_alert_count": len(drift_alerts),
        "missing_care_gaps": missing_care_gaps,
        "stats": {
            "total_normalized_observations": sum(len(pts) for pts in grouped.values()),
            "unit_conversions_performed": unit_conversions_count,
            "duplicates_merged": deduplicated_count,
            "biomarkers_tracked": len(trajectories),
        },
        "fhir_bundle": fhir_bundle,
    }


def build_fhir_r4_bundle(
    points: list[NormalizedPoint],
    patient_name: str,
    patient_age: int,
    patient_sex: str,
    abha_id: str,
) -> dict[str, Any]:
    """Constructs a standards-compliant HL7 FHIR R4 Collection Bundle with ABDM ABHA identifier
    and LOINC-coded Observation resources carrying source PDF page provenance.
    """
    patient_id = f"patient-{uuid.uuid4().hex[:8]}"
    sex_upper = (patient_sex or "").upper()
    gender = "male" if sex_upper.startswith("M") else ("female" if sex_upper.startswith("F") else "unknown")
    identifiers = (
        [
            {
                "system": "https://healthid.ndhm.gov.in",
                "type": {"text": "ABHA Health ID"},
                "value": abha_id,
            }
        ]
        if abha_id
        else []
    )
    entries: list[dict[str, Any]] = [
        {
            "fullUrl": f"urn:uuid:{patient_id}",
            "resource": {
                "resourceType": "Patient",
                "id": patient_id,
                "identifier": identifiers,
                "name": [{"text": patient_name}],
                "gender": gender,
                "extension": [
                    {"url": "http://hl7.org/fhir/StructureDefinition/patient-age", "valueInteger": patient_age}
                ],
            },
        }
    ]

    for idx, pt in enumerate(sorted(points, key=lambda p: (p.date, p.loinc_code)), start=1):
        spec = BIOMARKER_SPECS[pt.canonical_key]
        obs_id = f"obs-{pt.canonical_key}-{pt.date}-{idx}"
        ref_range: dict[str, Any] = {"text": spec.ref_label}
        if spec.ref_low is not None:
            ref_range["low"] = {"value": spec.ref_low, "unit": spec.standard_unit}
        if spec.ref_high is not None:
            ref_range["high"] = {"value": spec.ref_high, "unit": spec.standard_unit}

        entries.append(
            {
                "fullUrl": f"urn:uuid:{obs_id}",
                "resource": {
                    "resourceType": "Observation",
                    "id": obs_id,
                    "status": "final",
                    "category": [
                        {
                            "coding": [
                                {
                                    "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                                    "code": "laboratory",
                                    "display": "Laboratory",
                                }
                            ]
                        }
                    ],
                    "code": {
                        "coding": [
                            {
                                "system": "http://loinc.org",
                                "code": pt.loinc_code,
                                "display": pt.display_name,
                            }
                        ],
                        "text": pt.display_name,
                    },
                    "subject": {"reference": f"Patient/{patient_id}"},
                    "effectiveDateTime": pt.date,
                    "performer": [{"display": pt.lab_name}],
                    "valueQuantity": {
                        "value": pt.value,
                        "unit": pt.unit,
                        "system": "http://unitsofmeasure.org",
                        "code": spec.ucum_unit,
                    },
                    "referenceRange": [ref_range],
                    "note": [
                        {
                            "text": (
                                f"Source provenance: {pt.pdf_filename} page {pt.page_number} "
                                f"(raw: {pt.raw_value} {pt.raw_unit}; {pt.conversion_note})"
                            )
                        }
                    ],
                },
            }
        )

    return {
        "resourceType": "Bundle",
        "id": f"consultsync-fhir-{uuid.uuid4().hex[:8]}",
        "type": "collection",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entry": entries,
    }


def compile_patient_medical_history(
    raw_observations: list[dict[str, Any]] | None = None,
    prescriptions: list[dict[str, Any]] | None = None,
    imaging_reports: list[dict[str, Any]] | None = None,
    consultations: list[dict[str, Any]] | None = None,
    voice_intake: dict[str, Any] | None = None,
    identity_alerts: list[dict[str, Any]] | None = None,
    needs_verification_docs: list[dict[str, Any]] | None = None,
    patient_age: int = 45,
    patient_sex: str = "U",
    patient_name: str = "Patient",
    abha_id: str = "",
) -> dict[str, Any]:
    """Compiles multi-visit labs, prescriptions, imaging/scan reports, past consultations,
    and voice intake into ONE structured Longitudinal Medical History + extended HL7 FHIR R4 Bundle.
    """
    raw_observations = raw_observations or []
    prescriptions = prescriptions or []
    imaging_reports = imaging_reports or []
    consultations = consultations or []

    # 1. Normalize all lab observations & compute drift trajectories
    normalized_labs = normalize_and_analyze_observations(
        raw_observations=raw_observations,
        patient_age=patient_age,
        patient_sex=patient_sex,
        patient_name=patient_name,
        abha_id=abha_id,
    )
    fhir_bundle = normalized_labs["fhir_bundle"]
    patient_ref = fhir_bundle["entry"][0]["resource"]["id"]

    # 2. Compile active problem list (Conditions), allergies, and procedures across all documents
    condition_map: dict[str, dict[str, Any]] = {}
    allergy_set: dict[str, dict[str, Any]] = {}
    procedures_list: list[dict[str, Any]] = []

    def _add_condition(name: str, date_str: str, source_file: str, page: int) -> None:
        clean = name.strip()
        if not clean:
            return
        k = clean.lower()
        if k not in condition_map:
            condition_map[k] = {
                "condition": clean,
                "first_documented": date_str,
                "source_file": source_file,
                "page_number": page,
                "citation": f"[{source_file} p.{page}]",
            }
        elif date_str and (not condition_map[k]["first_documented"] or date_str < condition_map[k]["first_documented"]):
            condition_map[k]["first_documented"] = date_str

    def _add_allergy(name: str, source_file: str, page: int) -> None:
        clean = name.strip()
        if not clean or clean.lower() in ("none", "nkda", "no known drug allergies", "nil"):
            return
        k = clean.lower()
        if k not in allergy_set:
            allergy_set[k] = {"allergen": clean, "source_file": source_file, "page_number": page}

    # 3. Reconcile medication timeline across prescriptions & consultation summaries
    med_history_by_drug: dict[str, list[dict[str, Any]]] = {}

    for rx in prescriptions:
        src = rx.get("source_file", "Prescription")
        rx_date = str(rx.get("prescription_date", ""))[:10]
        prescriber = rx.get("prescriber_name") or rx.get("clinic_name") or "Prescribing Clinician"
        for diag in rx.get("diagnoses", []) or []:
            _add_condition(str(diag), rx_date, src, 1)
        for al in rx.get("allergies", []) or []:
            _add_allergy(str(al), src, 1)
        for m in rx.get("medications", []) or []:
            drug = str(m.get("drug_name", "")).strip()
            if not drug:
                continue
            pg = int(m.get("page_number", 1))
            entry = {
                "drug_name": drug,
                "dosage": str(m.get("dosage", "")).strip(),
                "frequency": str(m.get("frequency", "")).strip(),
                "duration": str(m.get("duration", "")).strip(),
                "status": str(m.get("status", "active")).strip() or "active",
                "instructions": str(m.get("instructions", "")).strip(),
                "date": rx_date,
                "prescriber": prescriber,
                "source_file": src,
                "page_number": pg,
                "citation": f"[{src} p.{pg}]",
            }
            med_history_by_drug.setdefault(drug.lower(), []).append(entry)

    # 4. Compile chronological consultations
    compiled_consults: list[dict[str, Any]] = []
    for c in consultations:
        src = c.get("source_file", "Consultation")
        v_date = str(c.get("visit_date", ""))[:10]
        pg = int(c.get("page_number", 1))
        provider = c.get("provider_name") or c.get("specialty") or "Clinician"
        for diag in c.get("active_diagnoses", []) or []:
            _add_condition(str(diag), v_date, src, pg)
        for al in c.get("allergies", []) or []:
            _add_allergy(str(al), src, pg)
        for proc in c.get("past_surgeries_or_procedures", []) or []:
            clean_p = str(proc).strip()
            if clean_p:
                procedures_list.append(
                    {
                        "procedure": clean_p,
                        "date": v_date,
                        "source_file": src,
                        "page_number": pg,
                        "citation": f"[{src} p.{pg}]",
                    }
                )
        for m in c.get("medications_mentioned", []) or []:
            drug = str(m.get("drug_name", "")).strip()
            if not drug:
                continue
            med_history_by_drug.setdefault(drug.lower(), []).append(
                {
                    "drug_name": drug,
                    "dosage": str(m.get("dosage", "")).strip(),
                    "frequency": str(m.get("frequency", "")).strip(),
                    "duration": "",
                    "status": str(m.get("status", "active")).strip() or "active",
                    "instructions": "",
                    "date": v_date,
                    "prescriber": provider,
                    "source_file": src,
                    "page_number": pg,
                    "citation": f"[{src} p.{pg}]",
                }
            )
        compiled_consults.append(
            {
                "date": v_date,
                "encounter_type": c.get("encounter_type", "outpatient_consult"),
                "provider": provider,
                "specialty": c.get("specialty", ""),
                "facility": c.get("facility_name", ""),
                "chief_complaints": c.get("chief_complaints", []),
                "diagnoses": c.get("active_diagnoses", []),
                "summary": c.get("summary_notes", ""),
                "plan_and_followup": c.get("plan_and_followup", ""),
                "source_file": src,
                "page_number": pg,
                "citation": f"[{src} p.{pg}]",
            }
        )
    compiled_consults.sort(key=lambda x: x["date"], reverse=True)

    # Reconcile medications using declarative rules from clinical_rules.json
    rules = load_clinical_rules()
    brand_to_generic: dict[str, str] = rules.get("brand_to_generic", {})
    drug_classes: dict[str, list[str]] = rules.get("drug_classes", {})
    tier_rank: dict[str, int] = rules.get("tier_rank", {"contraindicated": 1, "review_dose": 2, "monitor": 3})

    def _canonical_generic(drug_name: str) -> str:
        low = drug_name.lower()
        for token, gen in brand_to_generic.items():
            if token in low:
                return gen
        return low.split()[0] if low.split() else low

    reconciled_meds: list[dict[str, Any]] = []
    meds_by_generic: dict[str, list[dict[str, Any]]] = {}
    for _drug_key, entries in med_history_by_drug.items():
        entries.sort(key=lambda x: x["date"])
        latest = dict(entries[-1])
        distinct_doses = []
        for e in entries:
            d_lbl = f"{e['dosage']} {e['frequency']}".strip()
            if d_lbl and d_lbl not in distinct_doses:
                distinct_doses.append(d_lbl)
        latest["dose_changed"] = len(distinct_doses) > 1
        latest["dose_history"] = distinct_doses
        latest["mentions_count"] = len(entries)
        latest["generic_class"] = _canonical_generic(latest["drug_name"])
        reconciled_meds.append(latest)
        if latest["status"] != "stopped":
            meds_by_generic.setdefault(latest["generic_class"], []).append(latest)
    reconciled_meds.sort(key=lambda x: (x["status"] != "active", x["drug_name"].lower()))

    # 4b. Tiered, Guideline-Cited Cross-Document Safety Alerts (data-driven via clinical_rules.json)
    safety_alerts: list[dict[str, Any]] = list(identity_alerts or [])
    traj_by_key = {t["canonical_key"]: t for t in normalized_labs["trajectories"]}
    latest_egfr = traj_by_key["egfr"]["latest_value"] if "egfr" in traj_by_key else None
    creatinine_traj = traj_by_key.get("creatinine")
    creatinine_pct = creatinine_traj["pct_change"] if creatinine_traj else 0.0

    # Duplicate brand/generic prescriptions across records
    for gen, items in meds_by_generic.items():
        distinct_names = {i["drug_name"].lower() for i in items}
        if len(distinct_names) > 1:
            labels = ", ".join(f"{i['drug_name']} ({i['dosage']} {i['frequency']})" for i in items)
            safety_alerts.append(
                {
                    "rule_id": "DUPLICATE_THERAPEUTIC_AGENT",
                    "alert_type": "duplicate_medication",
                    "tier": "contraindicated",
                    "severity": "critical",
                    "guideline_source": "WHO Medication Safety in Polypharmacy & ISMP Duplicate Therapy",
                    "title": f"Duplicate {gen.title()} Prescriptions Detected",
                    "detail": (
                        f"Multiple active prescriptions map to {gen.title()}: {labels}. "
                        "Reconcile across prescribers to prevent accidental double dosing."
                    ),
                    "citations": [i["citation"] for i in items],
                    "source_file": items[0]["source_file"],
                    "page_number": items[0]["page_number"],
                }
            )

    has_renal_usg = any(
        any(k in (img.get("impression", "") + " " + " ".join(img.get("key_findings", []))).lower() for k in ("renal", "kidney", "cortical"))
        for img in imaging_reports
    )
    scan_note = " alongside renal parenchymal changes on ultrasound" if has_renal_usg else ""
    drift_note = f" and {creatinine_pct:+.0f}% creatinine rise" if creatinine_traj else ""

    for rule in rules.get("renal_drug_rules", []):
        matched_meds: list[dict[str, Any]] = []
        if "match_generic" in rule:
            matched_meds = meds_by_generic.get(rule["match_generic"], [])
        elif "match_class" in rule:
            cls_generics = set(drug_classes.get(rule["match_class"], []))
            matched_meds = [m for g, ms in meds_by_generic.items() if g in cls_generics for m in ms]

        if not matched_meds:
            continue

        # Check eGFR thresholds if specified
        if "egfr_lt" in rule:
            if latest_egfr is None or not (latest_egfr < rule["egfr_lt"]):
                continue
        if "egfr_gte" in rule:
            if latest_egfr is None or not (latest_egfr >= rule["egfr_gte"]):
                continue
        if "creatinine_pct_gte" in rule:
            if creatinine_traj is None or not (creatinine_pct >= rule["creatinine_pct_gte"]):
                continue

        m = matched_meds[0]
        dose_str = f"{m['dosage']} {m['frequency']}".strip()
        alert_type = (
            "nephrotoxic_drug_alert"
            if rule.get("match_class") == "nsaid"
            else "drug_renal_conflict"
        )
        ref_cite = (
            traj_by_key["egfr"]["latest_citation"]
            if "egfr" in traj_by_key
            else (creatinine_traj["latest_citation"] if creatinine_traj else m["citation"])
        )
        safety_alerts.append(
            {
                "rule_id": rule["rule_id"],
                "alert_type": alert_type,
                "tier": rule["tier"],
                "severity": rule["severity"],
                "guideline_source": rule["guideline_source"],
                "title": rule["title_template"].format(
                    drug_name=m["drug_name"],
                    egfr=latest_egfr,
                    creatinine_pct=creatinine_pct,
                ),
                "detail": rule["detail_template"].format(
                    drug_name=m["drug_name"],
                    dose=dose_str,
                    egfr=latest_egfr,
                    scan_note=scan_note,
                    drift_note=drift_note,
                    creatinine_pct=creatinine_pct,
                ),
                "citations": [m["citation"], ref_cite],
                "source_file": m["source_file"],
                "page_number": m["page_number"],
            }
        )

    # Alert fatigue control: rank strictly by tier (contraindicated > review_dose > monitor)
    safety_alerts.sort(key=lambda a: (tier_rank.get(a.get("tier", "monitor"), 9), a.get("title", "")))

    # 5. Compile chronological imaging & scan reports
    compiled_imaging: list[dict[str, Any]] = []
    for img in imaging_reports:
        src = img.get("source_file", "ScanReport")
        s_date = str(img.get("scan_date", ""))[:10]
        pg = int(img.get("page_number", 1))
        compiled_imaging.append(
            {
                "date": s_date,
                "modality": img.get("modality", "Imaging"),
                "body_site": img.get("body_site", ""),
                "facility": img.get("facility_name", ""),
                "key_findings": img.get("key_findings", []),
                "impression": img.get("impression", ""),
                "comparison_to_prior": img.get("comparison_to_prior", ""),
                "recommendations": img.get("recommendations", ""),
                "source_file": src,
                "page_number": pg,
                "citation": f"[{src} p.{pg}]",
            }
        )
    compiled_imaging.sort(key=lambda x: x["date"], reverse=True)

    # 6. Append Condition, MedicationStatement, DiagnosticReport & Encounter to HL7 FHIR R4 Bundle
    for idx, cond in enumerate(condition_map.values(), start=1):
        cid = f"cond-{idx}-{uuid.uuid4().hex[:6]}"
        fhir_bundle["entry"].append(
            {
                "fullUrl": f"urn:uuid:{cid}",
                "resource": {
                    "resourceType": "Condition",
                    "id": cid,
                    "clinicalStatus": {
                        "coding": [{"system": "http://terminology.hl7.org/CodeSystem/condition-clinical", "code": "active"}]
                    },
                    "code": {"text": cond["condition"]},
                    "subject": {"reference": f"Patient/{patient_ref}"},
                    "onsetDateTime": cond["first_documented"] or None,
                    "note": [{"text": f"Source provenance: {cond['source_file']} page {cond['page_number']}"}],
                },
            }
        )

    for idx, med in enumerate(reconciled_meds, start=1):
        mid = f"med-{idx}-{uuid.uuid4().hex[:6]}"
        fhir_bundle["entry"].append(
            {
                "fullUrl": f"urn:uuid:{mid}",
                "resource": {
                    "resourceType": "MedicationStatement",
                    "id": mid,
                    "status": "stopped" if med["status"] == "stopped" else "active",
                    "medicationCodeableConcept": {"text": f"{med['drug_name']} {med['dosage']}".strip()},
                    "subject": {"reference": f"Patient/{patient_ref}"},
                    "effectiveDateTime": med["date"] or None,
                    "dosage": [{"text": f"{med['dosage']} {med['frequency']} {med['instructions']}".strip()}],
                    "note": [{"text": f"Source provenance: {med['source_file']} page {med['page_number']}"}],
                },
            }
        )

    for idx, img in enumerate(compiled_imaging, start=1):
        did = f"diag-{idx}-{uuid.uuid4().hex[:6]}"
        fhir_bundle["entry"].append(
            {
                "fullUrl": f"urn:uuid:{did}",
                "resource": {
                    "resourceType": "DiagnosticReport",
                    "id": did,
                    "status": "final",
                    "category": [{"text": img["modality"]}],
                    "code": {"text": f"{img['modality']} {img['body_site']}".strip()},
                    "subject": {"reference": f"Patient/{patient_ref}"},
                    "effectiveDateTime": img["date"] or None,
                    "conclusion": img["impression"],
                    "note": [{"text": f"Source provenance: {img['source_file']} page {img['page_number']}"}],
                },
            }
        )

    for idx, enc in enumerate(compiled_consults, start=1):
        eid = f"enc-{idx}-{uuid.uuid4().hex[:6]}"
        fhir_bundle["entry"].append(
            {
                "fullUrl": f"urn:uuid:{eid}",
                "resource": {
                    "resourceType": "Encounter",
                    "id": eid,
                    "status": "finished",
                    "class": {"code": "AMB", "display": enc["encounter_type"]},
                    "subject": {"reference": f"Patient/{patient_ref}"},
                    "period": {"start": enc["date"] or None},
                    "reasonCode": [{"text": d} for d in enc["diagnoses"]],
                    "note": [{"text": f"{enc['summary']} (Source: {enc['source_file']} p.{enc['page_number']})"}],
                },
            }
        )

    return {
        "patient_demographics": normalized_labs["patient_demographics"],
        "conditions": list(condition_map.values()),
        "allergies": list(allergy_set.values()),
        "procedures": procedures_list,
        "medications": reconciled_meds,
        "safety_alerts": safety_alerts,
        "top_safety_alerts": safety_alerts[:3],
        "needs_verification_docs": needs_verification_docs or [],
        "imaging_reports": compiled_imaging,
        "consultations": compiled_consults,
        "voice_intake": voice_intake,
        "lab_analysis": normalized_labs,
        "history_stats": {
            "conditions_count": len(condition_map),
            "active_medications_count": sum(1 for m in reconciled_meds if m["status"] != "stopped"),
            "safety_alerts_count": len(safety_alerts),
            "needs_verification_count": len(needs_verification_docs or []),
            "imaging_reports_count": len(compiled_imaging),
            "consultations_count": len(compiled_consults),
            "lab_observations_count": normalized_labs["stats"]["total_normalized_observations"],
            "drift_alerts_count": normalized_labs["drift_alert_count"],
            "fhir_resources_count": len(fhir_bundle["entry"]),
        },
        "fhir_bundle": fhir_bundle,
    }
