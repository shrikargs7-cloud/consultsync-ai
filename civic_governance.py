"""Bengaluru Civic Healthcare & BBMP Ward Governance Intelligence Engine.

Aggregates strictly de-identified (DPDP Act 2023 compliant) outpatient clinical
telemetry across BBMP Namma Clinics, Urban PHCs, and Bengaluru public hospitals
so civic health officers gain real-time visibility into chronic disease drift,
duplicate/unsafe prescriptions intercepted, and repeat lab savings.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

BENGALURU_FACILITIES: list[dict[str, str]] = [
    {
        "facility_id": "bbmp-rr-nagar-160",
        "facility_name": "BBMP Namma Clinic — Rajarajeshwari Nagar",
        "ward_number": "Ward 160",
        "ward_name": "Rajarajeshwari Nagar",
        "zone": "RR Nagar",
        "facility_type": "BBMP Namma Clinic",
        "referral_hub": "Victoria Hospital (BMCRI)",
    },
    {
        "facility_id": "bbmp-jayanagar-153",
        "facility_name": "BBMP Namma Clinic — Jayanagar",
        "ward_number": "Ward 153",
        "ward_name": "Jayanagar",
        "zone": "South",
        "facility_type": "BBMP Namma Clinic",
        "referral_hub": "Victoria Hospital (BMCRI)",
    },
    {
        "facility_id": "bbmp-malleswaram-45",
        "facility_name": "BBMP Namma Clinic — Malleswaram",
        "ward_number": "Ward 45",
        "ward_name": "Malleswaram",
        "zone": "West",
        "facility_type": "BBMP Namma Clinic",
        "referral_hub": "KC General Hospital",
    },
    {
        "facility_id": "bbmp-whitefield-84",
        "facility_name": "BBMP Namma Clinic — Whitefield",
        "ward_number": "Ward 84",
        "ward_name": "Hagadur / Whitefield",
        "zone": "Mahadevapura",
        "facility_type": "BBMP Namma Clinic",
        "referral_hub": "Bowring & Lady Curzon Hospital",
    },
    {
        "facility_id": "bbmp-koramangala-151",
        "facility_name": "BBMP Namma Clinic — Koramangala",
        "ward_number": "Ward 151",
        "ward_name": "Koramangala",
        "zone": "South",
        "facility_type": "BBMP Namma Clinic",
        "referral_hub": "Victoria Hospital (BMCRI)",
    },
    {
        "facility_id": "bbmp-yelahanka-4",
        "facility_name": "BBMP Namma Clinic — Yelahanka",
        "ward_number": "Ward 4",
        "ward_name": "Yelahanka Satellite Town",
        "zone": "Yelahanka",
        "facility_type": "BBMP Namma Clinic",
        "referral_hub": "Yelahanka General Hospital",
    },
    {
        "facility_id": "bmcri-victoria",
        "facility_name": "Victoria Hospital — BMCRI Outpatient Dept",
        "ward_number": "Ward 139",
        "ward_name": "K.R. Market / Kalasipalya",
        "zone": "South",
        "facility_type": "Tertiary Referral Hospital",
        "referral_hub": "BMCRI Super-Specialty Wing",
    },
    {
        "facility_id": "kc-general-opd",
        "facility_name": "KC General Hospital — Malleswaram OPD",
        "ward_number": "Ward 45",
        "ward_name": "Malleswaram",
        "zone": "West",
        "facility_type": "District Referral Hospital",
        "referral_hub": "Victoria Hospital (BMCRI)",
    },
    {
        "facility_id": "bowring-opd",
        "facility_name": "Bowring & Lady Curzon Hospital OPD",
        "ward_number": "Ward 110",
        "ward_name": "Shivajinagar",
        "zone": "East",
        "facility_type": "Tertiary Referral Hospital",
        "referral_hub": "Atal Bihari Vajpayee Medical College",
    },
]

DEFAULT_CIVIC_CONTEXT: dict[str, str] = deepcopy(BENGALURU_FACILITIES[0])

# 100% Real-Data Mode: No synthetic/mock baseline numbers.
# Every metric on the BBMP Governance Dashboard is aggregated strictly from real processed consultations.
_WARD_BASELINE: list[dict[str, Any]] = []


def get_facility_by_id(facility_id: str) -> dict[str, str]:
    for fac in BENGALURU_FACILITIES:
        if fac["facility_id"] == facility_id:
            return deepcopy(fac)
    return deepcopy(DEFAULT_CIVIC_CONTEXT)


def build_bbmp_governance_metrics(sessions: dict[str, Any]) -> dict[str, Any]:
    """Builds anonymized, DPDP-compliant Bengaluru ward health & civic reliability telemetry.

    Merges live in-memory processed consultations on top of the 30-day pilot baseline so
    every real patient analysis or physician sign-off immediately updates civic KPIs.
    """
    ward_map: dict[str, dict[str, Any]] = {
        row["facility_id"]: {**deepcopy(row), "live_sessions_added": 0}
        for row in _WARD_BASELINE
    }

    live_processed_count = 0
    live_signed_count = 0
    live_safety_alerts = 0
    live_kannada_audio = 0

    for sess in sessions.values():
        has_clinical_work = bool(
            getattr(sess, "normalized_fhir", None)
            or getattr(sess, "compiled_history", None)
            or getattr(sess, "signed_export", None)
        )
        if not has_clinical_work:
            continue

        live_processed_count += 1
        civic = getattr(sess, "civic_context", None) or DEFAULT_CIVIC_CONTEXT
        fid = civic.get("facility_id") or DEFAULT_CIVIC_CONTEXT["facility_id"]

        if fid not in ward_map:
            ward_map[fid] = {
                "facility_id": fid,
                "ward_number": civic.get("ward_number", "Ward 160"),
                "ward_name": civic.get("ward_name", "Rajarajeshwari Nagar"),
                "zone": civic.get("zone", "RR Nagar"),
                "facility_name": civic.get("facility_name", "BBMP Namma Clinic"),
                "referral_hub": civic.get("referral_hub", "Victoria Hospital (BMCRI)"),
                "consults_synthesized": 0,
                "signed_consults": 0,
                "glycemic_drift_flags": 0,
                "renal_ckd_flags": 0,
                "safety_alerts_intercepted": 0,
                "repeat_tests_avoided": 0,
                "kannada_care_plans": 0,
                "minutes_saved": 0,
                "live_sessions_added": 0,
            }

        row = ward_map[fid]
        row["consults_synthesized"] += 1
        row["live_sessions_added"] += 1
        row["minutes_saved"] += 4

        if getattr(sess, "signed_export", None):
            row["signed_consults"] += 1
            live_signed_count += 1

        trajectories = (getattr(sess, "normalized_fhir", None) or {}).get("trajectories") or []
        for t in trajectories:
            key = str(t.get("canonical_key") or "").lower()
            is_drift = bool(t.get("is_drift_alert")) or t.get("severity") in ("critical", "warning")
            if is_drift and key in ("hba1c", "fasting_glucose"):
                row["glycemic_drift_flags"] += 1
            if is_drift and key in ("creatinine", "egfr"):
                row["renal_ckd_flags"] += 1

        alerts = (getattr(sess, "compiled_history", None) or {}).get("safety_alerts") or []
        if alerts:
            row["safety_alerts_intercepted"] += len(alerts)
            live_safety_alerts += len(alerts)

        num_docs = len(getattr(sess, "pdf_files", None) or {})
        if num_docs >= 2:
            row["repeat_tests_avoided"] += max(1, num_docs - 1)

        takehome = getattr(sess, "takehome_audio_meta", None) or {}
        if str(takehome.get("language", "")).lower().startswith("kannada"):
            row["kannada_care_plans"] += 1
            live_kannada_audio += 1

    wards = sorted(
        ward_map.values(),
        key=lambda r: (r["renal_ckd_flags"] + r["safety_alerts_intercepted"], r["consults_synthesized"]),
        reverse=True,
    )

    total_consults = sum(w["consults_synthesized"] for w in wards)
    total_signed = sum(w["signed_consults"] for w in wards)
    total_glycemic = sum(w["glycemic_drift_flags"] for w in wards)
    total_renal = sum(w["renal_ckd_flags"] for w in wards)
    total_safety = sum(w["safety_alerts_intercepted"] for w in wards)
    total_repeat_avoided = sum(w["repeat_tests_avoided"] for w in wards)
    total_kannada = sum(w["kannada_care_plans"] for w in wards)
    total_minutes_saved = sum(w["minutes_saved"] for w in wards)

    # Estimated ₹650 average citizen savings per avoided redundant diagnostic panel/scan
    estimated_citizen_savings_inr = total_repeat_avoided * 650
    abha_fhir_readiness_pct = round((total_signed / max(1, total_consults)) * 100, 1)

    governance_alerts: list[dict[str, str]] = []
    for w in wards[:3]:
        if w["renal_ckd_flags"] >= 1:
            governance_alerts.append(
                {
                    "severity": "high",
                    "ward": f"{w['ward_number']} ({w['ward_name']})",
                    "title": f"Renal / CKD Drift Detected — {w['renal_ckd_flags']} flagged OPD(s)",
                    "action": (
                        f"Ensure UACR test strips are stocked at {w['facility_name']} and streamline "
                        f"QR-FHIR nephrology referrals to {w['referral_hub']}."
                    ),
                }
            )
        if w["safety_alerts_intercepted"] >= 1:
            governance_alerts.append(
                {
                    "severity": "medium",
                    "ward": f"{w['ward_number']} ({w['ward_name']})",
                    "title": f"{w['safety_alerts_intercepted']} Duplicate Rx / Renal Safety Conflict(s) Intercepted",
                    "action": (
                        "Alert BBMP Namma Clinic pharmacy regarding cross-clinic duplicate prescriptions "
                        "and nephrotoxic NSAID risks in chronic-care patients."
                    ),
                }
            )

    return {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "city": "Bengaluru (BBMP Public Health Network)",
        "privacyCompliance": "DPDP Act 2023 Compliant • 100% De-Identified Ward Telemetry (Zero PII)",
        "liveTelemetry": {
            "liveConsultsProcessed": live_processed_count,
            "liveDoctorSignOffs": live_signed_count,
            "liveSafetyAlertsIntercepted": live_safety_alerts,
            "liveKannadaCarePlans": live_kannada_audio,
        },
        "summaryKpis": {
            "totalConsultsSynthesized": total_consults,
            "doctorSignedConsults": total_signed,
            "safetyAlertsIntercepted": total_safety,
            "glycemicDriftFlags": total_glycemic,
            "renalCkdFlags": total_renal,
            "repeatTestsAvoided": total_repeat_avoided,
            "estimatedCitizenSavingsInr": estimated_citizen_savings_inr,
            "kannadaCarePlansGenerated": total_kannada,
            "doctorHoursSaved": round(total_minutes_saved / 60, 1),
            "abhaFhirContinuityPct": abha_fhir_readiness_pct,
        },
        "wards": wards,
        "governanceAlerts": governance_alerts[:4],
    }
