"""5-second smoke test for Gemini 4 Interactions API (v1) and Decisions API (v1beta)."""

from config import MODEL_IDS, beta_client, client


def main() -> None:
    print("1) Testing Decisions API (v1beta) with gemini-decision-1...")
    decision = beta_client.decisions.create(
        model=MODEL_IDS["decisions"],
        input=[{"type": "text", "text": "Server CPU is at 22%, all health checks green."}],
        questions={
            "has_incident": {
                "type": "noul",
                "instructions": "Is there an active production incident?",
            },
            "route_to": {
                "type": "choice",
                "instructions": "Which workflow should handle this alert?",
                "criteria": {
                    "normal_ops": "System is healthy; no intervention required.",
                    "page_oncall": "Active outage or degraded service requiring engineer.",
                    "other": "Unrelated or insufficient telemetry.",
                },
            },
        },
    )
    incident = decision.answers["has_incident"]
    route = decision.answers["route_to"]
    print(
        f"   -> route={route.choice} (confidence={route.confidence:.2f}), "
        f"incident_prob={incident.noul:.2f}"
    )

    print("\n2) Testing Interactions API (v1) with gemini-4-hydrogen...")
    reply = client.interactions.create(
        model=MODEL_IDS["fast_workhorse"],
        input="Reply in one short sentence confirming Gemini 4 Hydrogen is live.",
        generation_config={"thinking_level": "low"},
    )
    print(f"   -> {reply.output_text.strip()}")
    print("\nAll checks passed! Your Gemini 4 hackathon environment is ready.")


if __name__ == "__main__":
    main()
