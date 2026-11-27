"""DecisionTriageAgent — Sub-second calibrated clinical routing & rubric scoring on Gemini Decision 1."""

from __future__ import annotations

from typing import Any

from config import MODEL_IDS
from pipeline import run_decisions_gate


class DecisionTriageAgent:
    """ADK-style calibrated gating agent backed by gemini-decision-1 (v1beta Decisions API)."""

    name = "decision_triage_agent"
    model = MODEL_IDS["decisions"]

    def evaluate(
        self,
        normalized_summary: dict[str, Any],
        voice_intake: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return run_decisions_gate(
            normalized_summary=normalized_summary,
            voice_intake=voice_intake or {},
        )
