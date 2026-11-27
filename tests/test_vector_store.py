"""Tests for persistent ChromaDB + Gemini Embeddings semantic symptom-to-condition matching."""

import os
from pathlib import Path

import pytest

from vector_store import ClinicalVectorStore

_HAS_LIVE_KEY = bool(os.environ.get("GEMINI_API_KEY")) and not os.environ.get("GEMINI_API_KEY", "").startswith("ci-dummy")


@pytest.mark.skipif(not _HAS_LIVE_KEY, reason="Requires live GEMINI_API_KEY for Gemini Embeddings API")
def test_semantic_symptom_matching_different_wording(tmp_path: Path):
    store = ClinicalVectorStore(persist_dir=tmp_path / "chroma_test")
    indexed = store.index_patient_session(
        session_id="test-sess-vec",
        observations=[
            {
                "test_name": "Serum Creatinine",
                "numeric_value": 1.29,
                "unit": "mg/dL",
                "report_date": "2026-11-20",
                "pdf_filename": "sample_lab_report.pdf",
                "page_number": 6,
            },
            {
                "test_name": "Serum Ferritin",
                "numeric_value": 16.0,
                "unit": "ng/mL",
                "report_date": "2026-11-20",
                "pdf_filename": "sample_lab_report.pdf",
                "page_number": 4,
            },
        ],
        clinical_events=[
            {
                "event_date": "2024-11-08",
                "modality": "MRI Lumbar Spine",
                "title": "Lumbar Spine MRI",
                "finding_summary": "Mild L4-L5 posterior disc bulge without nerve compression.",
                "pdf_filename": "sample_lab_report.pdf",
                "page_number": 1,
            }
        ],
    )
    assert indexed == 3

    # Query using completely different everyday phrasing ("feet puffing up at night and tired")
    res = store.semantic_search(
        session_id="test-sess-vec",
        query="my feet puff up every night and I feel exhausted all day",
        top_k_records=3,
        top_k_guidelines=3,
    )
    guideline_titles = [g["title"] for g in res["matched_clinical_guidelines"]]
    assert any("Ankle Swelling" in t or "Edema" in t or "Iron" in t for t in guideline_titles)
    assert len(res["matched_patient_records"]) == 3
    assert res["matched_patient_records"][0]["similarity"] > 0.4
