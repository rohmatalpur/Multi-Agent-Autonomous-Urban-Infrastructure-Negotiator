"""
out_of_domain_node — Short-circuits the graph when all parsed events are out_of_domain.

Reads the raw_description from the out_of_domain event (set by the LLM in event_ingestion)
and formats a clear rejection message. Sets resolution_status to 'out_of_domain' so
main.py can display the message and skip the full negotiation summary.
"""
from state.orchestrator_state import OrchestratorState


def out_of_domain_node(state: OrchestratorState) -> dict:
    """Return a rejection message; no agents are invoked."""
    events = state.get("parsed_events", [])
    reason = next((e.get("raw_description", "") for e in events), "")
    msg = (
        "This request is outside AUIN's domain.\n"
        f"Reason: {reason}\n\n"
        "AUIN handles: weather events, accidents, public gatherings, "
        "power outages, and infrastructure maintenance for city zones."
    )
    return {
        "out_of_domain_response": msg,
        "resolution_status": "out_of_domain",
    }
