"""Persistent Semantic Vector Database (ChromaDB + Gemini Embeddings) for ConsultSync AI.

Matches clinical meaning across differing symptom descriptions (e.g. 'evening ankle swelling
and tiredness' <-> 'bilateral pedal edema / fluid retention / Stage G3a CKD / iron depletion')
across both the patient's multi-year records and curated KDIGO / ADA / ICMR clinical guidelines.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb

from config import client

BASE_DIR = Path(__file__).parent
VECTOR_DB_DIR = BASE_DIR / "vector_db"
EMBEDDING_MODEL = "gemini-embedding-001"

CLINICAL_GUIDELINE_DOCS: list[dict[str, str]] = [
    {
        "id": "kdigo_ckd_edema",
        "guideline_body": "KDIGO 2024 CKD",
        "title": "Silent Renal Drift, Ankle Swelling & Mandatory UACR Staging",
        "text": (
            "Symptoms: evening ankle swelling, bilateral pedal edema, puffy feet, mild fatigue, "
            "fluid retention, nocturia, reduced urine output. "
            "Findings: rising serum creatinine, falling eGFR below 60 mL/min/1.73m2 (Stage G3a CKD), "
            "mild increased renal cortical echogenicity on ultrasound. "
            "Guidance: KDIGO 2024 recommends ordering spot urine Albumin-to-Creatinine Ratio (UACR) "
            "and repeating serum creatinine/eGFR before escalating diabetes or nephro-sensitive medications."
        ),
    },
    {
        "id": "ada_metformin_adherence",
        "guideline_body": "ADA 2026 Glycemic Care",
        "title": "Rising HbA1c, Irregular Metformin Adherence & Vitamin B12 Monitoring",
        "text": (
            "Symptoms: tiredness, afternoon fatigue, weight gain, frequent urination, increased thirst, "
            "missed doses, skipping night tablets, irregular medication adherence. "
            "Findings: rising HbA1c (NGSP % or IFCC mmol/mol), elevated fasting plasma glucose, "
            "borderline low Vitamin B12 on long-term Metformin. "
            "Guidance: ADA 2026 advises reviewing medication adherence first before dose titration, "
            "confirming eGFR safety for Metformin (review closely if eGFR < 60, reduce if < 45, stop if < 30), "
            "and periodically checking Vitamin B12."
        ),
    },
    {
        "id": "icmr_iron_anemia",
        "guideline_body": "ICMR Anemia & Iron Guidance",
        "title": "Progressive Ferritin Depletion & Microcytic Anemia",
        "text": (
            "Symptoms: weakness, chronic fatigue, low energy, dizziness, pale skin, shortness of breath "
            "on exertion, palpitations, hair fall. "
            "Findings: falling serum ferritin, dropping hemoglobin, low MCV microcytic anemia. "
            "Guidance: Evaluate source of iron depletion (dietary, menstrual/gynecologic, or occult GI blood loss), "
            "consider targeted oral iron supplementation and repeat CBC/ferritin rather than broad unfocused testing."
        ),
    },
    {
        "id": "cardiorenal_fluid_overload",
        "guideline_body": "Cardiorenal Outpatient Review",
        "title": "Peripheral Edema vs Diastolic Dysfunction & Volume Status",
        "text": (
            "Symptoms: swollen ankles by evening, leg heaviness, dependent edema, mild breathlessness, "
            "fatigue. "
            "Findings: Grade 1 LV diastolic dysfunction with preserved ejection fraction (LVEF >= 50%), "
            "declining renal filtration. "
            "Guidance: Correlate physical exam (JVP, lung bases, blood pressure) with renal proteinuria "
            "(UACR) and sodium intake before ordering repeat echocardiography if recent 2D Echo showed preserved LVEF."
        ),
    },
    {
        "id": "conservative_lumbar_spine",
        "guideline_body": "Choosing Wisely — Spine Imaging",
        "title": "Benign L4-L5 Disc Bulge Without Nerve Compression",
        "text": (
            "Symptoms: mechanical lower back pain, back stiffness, intermittent lumbar ache without "
            "leg weakness, numbness, or bowel/bladder red flags. "
            "Findings: mild posterior disc bulge at L4-L5 on lumbar MRI without spinal canal stenosis "
            "or cauda equina / nerve root compression. "
            "Guidance: Benign age-appropriate degenerative finding; treat conservatively with physiotherapy "
            "and avoid unnecessary repeat MRI scans or surgical bills unless neurological red flags arise."
        ),
    },
    {
        "id": "avoid_unnecessary_repeat_cxr_lft_tsh",
        "guideline_body": "High-Value Cost-Conscious Care",
        "title": "Avoiding Redundant Repeat X-Ray, Thyroid & Liver Panels",
        "text": (
            "Symptoms: past resolved cough, mild fatty liver on prior ultrasound, stable wellness markers. "
            "Findings: resolved post-viral bronchitis on prior Chest X-Ray, Grade 1 hepatic steatosis with "
            "completely normal ALT/AST/Bilirubin, and normal TSH (euthyroid). "
            "Guidance: Avoid unnecessary repeat Chest X-Ray, repeat thyroid panels, or repeat liver function "
            "tests when recent values are normal and no new focal symptoms exist—saving the patient avoidable bills."
        ),
    },
]


class ClinicalVectorStore:
    """ChromaDB + Gemini Embeddings semantic store for patient records and clinical guidelines."""

    def __init__(self, persist_dir: Path = VECTOR_DB_DIR) -> None:
        persist_dir.mkdir(parents=True, exist_ok=True)
        self._chroma = chromadb.PersistentClient(path=str(persist_dir))
        self._guidelines = self._chroma.get_or_create_collection(
            name="clinical_guidelines",
            metadata={"hnsw:space": "cosine"},
        )
        self._patient_records = self._chroma.get_or_create_collection(
            name="patient_records",
            metadata={"hnsw:space": "cosine"},
        )
        self._guidelines_seeded = False

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        res = client.models.embed_content(model=EMBEDDING_MODEL, contents=texts)
        return [list(e.values) for e in res.embeddings]

    def ensure_guidelines_indexed(self) -> None:
        if self._guidelines_seeded and self._guidelines.count() >= len(CLINICAL_GUIDELINE_DOCS):
            return
        existing = set(self._guidelines.get(include=[])["ids"])
        missing = [d for d in CLINICAL_GUIDELINE_DOCS if d["id"] not in existing]
        if missing:
            embeddings = self._embed([f"{d['title']}. {d['text']}" for d in missing])
            self._guidelines.upsert(
                ids=[d["id"] for d in missing],
                embeddings=embeddings,
                documents=[d["text"] for d in missing],
                metadatas=[
                    {"guideline_body": d["guideline_body"], "title": d["title"]}
                    for d in missing
                ],
            )
        self._guidelines_seeded = True

    def index_patient_session(
        self,
        session_id: str,
        observations: list[dict[str, Any]] | None = None,
        clinical_events: list[dict[str, Any]] | None = None,
        voice_intake: dict[str, Any] | None = None,
    ) -> int:
        """Embeds and upserts all extracted labs, scans, consultations, and voice symptoms for a session."""
        ids: list[str] = []
        docs: list[str] = []
        metas: list[dict[str, Any]] = []

        for idx, obs in enumerate(observations or []):
            t_name = obs.get("test_name", "Lab Test")
            val = obs.get("raw_value_text") or str(obs.get("numeric_value", ""))
            unit = obs.get("unit", "")
            dt = obs.get("report_date", "")
            fname = obs.get("pdf_filename", "")
            pg = int(obs.get("page_number", 1))
            doc_txt = (
                f"Blood/Lab test on {dt}: {t_name} = {val} {unit} "
                f"(ref: {obs.get('reference_range', '')}) from {fname} page {pg}."
            )
            ids.append(f"{session_id}:obs:{idx}:{fname}:p{pg}")
            docs.append(doc_txt)
            metas.append(
                {
                    "session_id": session_id,
                    "kind": "lab",
                    "date": str(dt),
                    "pdf_filename": str(fname),
                    "page_number": pg,
                }
            )

        for idx, ev in enumerate(clinical_events or []):
            dt = ev.get("event_date", "")
            mod = ev.get("modality", "Record")
            title = ev.get("title", "")
            summary = ev.get("finding_summary", "")
            fname = ev.get("pdf_filename", "")
            pg = int(ev.get("page_number", 1))
            doc_txt = f"{mod} on {dt} — {title}: {summary} ({fname} page {pg})."
            ids.append(f"{session_id}:ev:{idx}:{fname}:p{pg}")
            docs.append(doc_txt)
            metas.append(
                {
                    "session_id": session_id,
                    "kind": str(mod),
                    "date": str(dt),
                    "pdf_filename": str(fname),
                    "page_number": pg,
                }
            )

        if voice_intake and voice_intake.get("english_clinical_summary"):
            doc_txt = (
                f"Patient spoken symptoms ({voice_intake.get('detected_language', 'Voice')}): "
                f"{voice_intake.get('english_clinical_summary', '')} "
                f"Adherence: {voice_intake.get('medication_adherence_note', '')}"
            )
            ids.append(f"{session_id}:voice:0")
            docs.append(doc_txt)
            metas.append(
                {
                    "session_id": session_id,
                    "kind": "patient_voice",
                    "date": "current",
                    "pdf_filename": "",
                    "page_number": 0,
                }
            )

        if not docs:
            return 0

        embeddings = self._embed(docs)
        self._patient_records.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=docs,
            metadatas=metas,
        )
        return len(docs)

    def semantic_search(
        self,
        session_id: str,
        query: str,
        top_k_records: int = 5,
        top_k_guidelines: int = 3,
    ) -> dict[str, Any]:
        """Retrieves semantically related patient records AND clinical guidelines by meaning."""
        self.ensure_guidelines_indexed()
        q_vec = self._embed([query])[0]

        # 1) Search clinical guidelines by meaning
        g_res = self._guidelines.query(
            query_embeddings=[q_vec],
            n_results=min(top_k_guidelines, max(self._guidelines.count(), 1)),
            include=["documents", "metadatas", "distances"],
        )
        matched_guidelines = []
        for doc, meta, dist in zip(
            g_res["documents"][0], g_res["metadatas"][0], g_res["distances"][0]
        ):
            matched_guidelines.append(
                {
                    "guideline_body": meta.get("guideline_body", ""),
                    "title": meta.get("title", ""),
                    "similarity": round(max(0.0, 1.0 - float(dist)), 3),
                    "guidance": doc,
                }
            )

        # 2) Search this patient's longitudinal records by meaning
        matched_records = []
        sess_existing = self._patient_records.get(where={"session_id": session_id}, include=[])
        sess_count = len(sess_existing["ids"])
        if sess_count > 0:
            p_res = self._patient_records.query(
                query_embeddings=[q_vec],
                n_results=min(top_k_records, sess_count),
                where={"session_id": session_id},
                include=["documents", "metadatas", "distances"],
            )
            for doc, meta, dist in zip(
                p_res["documents"][0], p_res["metadatas"][0], p_res["distances"][0]
            ):
                matched_records.append(
                    {
                        "date": meta.get("date", ""),
                        "kind": meta.get("kind", ""),
                        "pdf_filename": meta.get("pdf_filename", ""),
                        "page_number": meta.get("page_number", 1),
                        "similarity": round(max(0.0, 1.0 - float(dist)), 3),
                        "text": doc,
                    }
                )

        return {
            "query": query,
            "matched_patient_records": matched_records,
            "matched_clinical_guidelines": matched_guidelines,
        }


# Singleton persistent store shared by backend agents
clinical_vector_store = ClinicalVectorStore()
