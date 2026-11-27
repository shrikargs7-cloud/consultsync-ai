"""IntakeExtractorAgent — Parallel multimodal PDF & native voice subagents on Gemini 4 Hydrogen."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from config import MODEL_IDS
from pipeline import extract_clinical_document, extract_single_pdf, transcribe_patient_voice


class IntakeExtractorAgent:
    """ADK-style worker subagent running parallel Gemini 4 Hydrogen multimodal extractions
    across lab PDFs, prescriptions, imaging/scan reports, past consultations, and voice audio.
    """

    name = "intake_extractor_agent"
    model = MODEL_IDS["fast_workhorse"]

    def extract_documents(
        self,
        pdf_files: dict[str, bytes],
        document_mimes: dict[str, str] | None = None,
        requested_filenames: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        mimes = document_mimes or {}
        names = requested_filenames or list(pdf_files.keys())
        targets = [(fn, pdf_files[fn], mimes.get(fn, "application/pdf")) for fn in names if fn in pdf_files]
        if not targets:
            targets = [(fn, raw, mimes.get(fn, "application/pdf")) for fn, raw in pdf_files.items()]

        with ThreadPoolExecutor(max_workers=min(max(len(targets), 1), 6)) as pool:
            futures = [pool.submit(extract_clinical_document, fn, raw, mime) for fn, raw, mime in targets]
            return [f.result() for f in futures]

    def extract_pdfs(
        self,
        pdf_files: dict[str, bytes],
        requested_filenames: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        names = requested_filenames or list(pdf_files.keys())
        targets = [(fn, pdf_files[fn]) for fn in names if fn in pdf_files]
        if not targets:
            targets = list(pdf_files.items())

        with ThreadPoolExecutor(max_workers=min(max(len(targets), 1), 6)) as pool:
            futures = [pool.submit(extract_single_pdf, fn, raw) for fn, raw in targets]
            return [f.result() for f in futures]

    def transcribe_voice(
        self,
        audio_bytes: bytes | None,
        audio_mime_type: str = "audio/wav",
        fallback_note: str = "",
    ) -> dict[str, Any]:
        return transcribe_patient_voice(
            audio_bytes=audio_bytes,
            audio_mime_type=audio_mime_type,
            fallback_text_note=fallback_note,
        )
