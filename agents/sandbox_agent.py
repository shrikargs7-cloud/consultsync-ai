"""SandboxAuditAgent — Autonomous Linux sandbox verification via Antigravity Managed Agent."""

from __future__ import annotations

from typing import Any

from config import MODEL_IDS
from pipeline import run_managed_sandbox_audit


class SandboxAuditAgent:
    """ADK-style verifier subagent executing Python checks inside Google's remote Linux sandbox."""

    name = "sandbox_audit_agent"
    agent_id = MODEL_IDS["antigravity_agent"]

    def verify_math_and_fhir(self, normalized_summary: dict[str, Any]) -> dict[str, Any]:
        return run_managed_sandbox_audit(normalized_summary)
